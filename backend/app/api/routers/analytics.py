"""
Analytics endpoints — aggregations, heatmap, forecast, and reports.

Requirements: 13.1 – 13.7, 17.x
"""

from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from pydantic import BaseModel

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User


class AggregationResult(BaseModel):
    label: str
    count: int
    avg_confidence: float


class HeatmapPoint(BaseModel):
    lat: float
    lng: float
    count: int


class ForecastPoint(BaseModel):
    forecast_hour: str
    predicted_count: float
    is_hotspot: bool

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/aggregations", response_model=list[AggregationResult])
async def get_aggregations(
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    camera_id: Optional[str] = Query(None),
    group_by: str = Query("violation_type", regex="^(violation_type|hour|day_of_week|camera)$"),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Aggregate violation counts. Requirements: 13.1"""
    where_clauses = []
    params: dict = {}
    if date_from:
        where_clauses.append("captured_at >= :date_from")
        params["date_from"] = date_from
    if date_to:
        where_clauses.append("captured_at <= :date_to")
        params["date_to"] = date_to
    if camera_id:
        where_clauses.append("camera_id = :camera_id::uuid")
        params["camera_id"] = camera_id

    where = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    if group_by == "violation_type":
        sql = f"SELECT violation_type AS label, COUNT(*) AS count, AVG(confidence_score) AS avg_confidence FROM violation_records {where} GROUP BY violation_type ORDER BY count DESC"
    elif group_by == "hour":
        sql = f"SELECT EXTRACT(HOUR FROM captured_at)::int AS label, COUNT(*) AS count, AVG(confidence_score) AS avg_confidence FROM violation_records {where} GROUP BY 1 ORDER BY 1"
    elif group_by == "day_of_week":
        sql = f"SELECT TO_CHAR(captured_at, 'Day') AS label, COUNT(*) AS count, AVG(confidence_score) AS avg_confidence FROM violation_records {where} GROUP BY 1 ORDER BY 1"
    else:
        sql = f"SELECT camera_id::text AS label, COUNT(*) AS count, AVG(confidence_score) AS avg_confidence FROM violation_records {where} GROUP BY camera_id ORDER BY count DESC"

    rows = (await db.execute(text(sql), params)).fetchall()
    return [
        AggregationResult(label=str(r[0]), count=int(r[1]), avg_confidence=float(r[2] or 0))
        for r in rows
    ]


@router.get("/heatmap", response_model=list[HeatmapPoint])
async def get_heatmap(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """GeoJSON-style heatmap data. Requirements: 13.4"""
    sql = text("""
        SELECT c.latitude, c.longitude, COUNT(vr.id) AS count
        FROM cameras c
        LEFT JOIN violation_records vr ON vr.camera_id = c.id
        WHERE c.latitude IS NOT NULL AND c.longitude IS NOT NULL
        GROUP BY c.id, c.latitude, c.longitude
    """)
    rows = (await db.execute(sql)).fetchall()
    return [HeatmapPoint(lat=float(r[0]), lng=float(r[1]), count=int(r[2])) for r in rows]


@router.get("/forecast", response_model=list[ForecastPoint])
async def get_forecast(
    camera_id: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """24-hour violation forecast. Requirements: 17.1, 17.2"""
    from app.models.violation_forecast import ViolationForecast
    from sqlalchemy import select
    q = select(ViolationForecast).order_by(ViolationForecast.forecast_hour)
    if camera_id:
        import uuid as _uuid
        q = q.where(ViolationForecast.camera_id == _uuid.UUID(camera_id))
    rows = (await db.execute(q)).scalars().all()
    return [
        ForecastPoint(
            forecast_hour=r.forecast_hour,
            predicted_count=r.predicted_count,
            is_hotspot=r.is_hotspot or False,
        )
        for r in rows
    ]


@router.get("/report")
async def get_report(
    format: str = Query("csv", regex="^(csv|pdf)$"),
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Export violations as CSV or PDF. Requirements: 13.2, 13.5"""
    where_clauses = []
    params: dict = {}
    if date_from:
        where_clauses.append("captured_at >= :date_from")
        params["date_from"] = date_from
    if date_to:
        where_clauses.append("captured_at <= :date_to")
        params["date_to"] = date_to
    where = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    sql = text(f"""
        SELECT id, camera_id, captured_at, violation_type, confidence_score,
               severity_score, license_plate_text, plate_status, operator_status
        FROM violation_records {where}
        ORDER BY captured_at DESC
        LIMIT 100000
    """)
    rows = (await db.execute(sql, params)).fetchall()

    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "camera_id", "captured_at", "violation_type",
                         "confidence_score", "severity_score", "license_plate_text",
                         "plate_status", "operator_status"])
        for row in rows:
            writer.writerow(list(row))
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=violations.csv"},
        )

    # PDF
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
        from reportlab.lib import colors

        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4)
        data = [["ID", "Type", "Confidence", "Severity", "Plate", "Status"]]
        for r in rows[:5000]:  # cap PDF at 5 k rows
            data.append([str(r[0])[:8], r[3], f"{r[4]:.2f}", str(r[5] or ""), r[6] or "", r[8] or ""])
        table = Table(data)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e40af")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, 0), 8),
            ("FONTSIZE", (0, 1), (-1, -1), 7),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ]))
        doc.build([table])
        buf.seek(0)
        return Response(
            content=buf.read(),
            media_type="application/pdf",
            headers={"Content-Disposition": "attachment; filename=violations.pdf"},
        )
    except ImportError:
        return Response(content="PDF export requires reportlab", status_code=500)
