"""Rolling 24h model performance metrics computation. Req 20.1–20.3"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone


def compute_metrics() -> None:
    """Compute precision/recall/F1 per violation type using reviewed records."""
    from app.db.session import AsyncSessionLocal
    from app.models.model_metric import ModelMetric
    from app.models.violation_record import ViolationRecord
    from sqlalchemy import select, and_

    async def _run():
        async with AsyncSessionLocal() as db:
            cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
            q = select(ViolationRecord).where(
                and_(
                    ViolationRecord.captured_at >= cutoff,
                    ViolationRecord.operator_status.in_(["CONFIRMED", "DISMISSED"]),
                )
            )
            rows = (await db.execute(q)).scalars().all()

            # Group by violation type
            groups: dict[str, dict[str, int]] = {}
            for r in rows:
                vtype = r.violation_type
                if vtype not in groups:
                    groups[vtype] = {"tp": 0, "fp": 0, "fn": 0}
                if r.operator_status == "CONFIRMED":
                    groups[vtype]["tp"] += 1
                else:
                    groups[vtype]["fp"] += 1

            for vtype, counts in groups.items():
                tp = counts["tp"]
                fp = counts["fp"]
                fn = counts.get("fn", 0)
                total = tp + fp
                if total < 1:
                    continue

                precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
                recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
                f1 = (2 * precision * recall / (precision + recall)
                      if (precision + recall) > 0 else 0.0)

                metric = ModelMetric(
                    violation_type=vtype,
                    precision_score=precision,
                    recall_score=recall,
                    f1_score=f1,
                    sample_count=total,
                )
                db.add(metric)

            await db.commit()

    asyncio.run(_run())
