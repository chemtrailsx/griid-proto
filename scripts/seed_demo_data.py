#!/usr/bin/env python3
"""
Seed demo data — creates an admin user, 3 cameras, and 50 sample violations.

Run inside the Docker API container:
    docker compose exec api python scripts/seed_demo_data.py

Or locally (with DATABASE_URL set):
    python scripts/seed_demo_data.py
"""

from __future__ import annotations

import asyncio
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Allow running from project root
sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from app.auth.security import hash_password
from app.db.session import AsyncSessionLocal
from app.models.camera import Camera
from app.models.threshold_config import ThresholdConfig
from app.models.user import User
from app.models.violation_record import ViolationRecord

VIOLATION_TYPES = [
    "HELMET_NON_COMPLIANCE",
    "SEATBELT_NON_COMPLIANCE",
    "TRIPLE_RIDING",
    "RED_LIGHT_VIOLATION",
    "STOP_LINE_VIOLATION",
    "WRONG_SIDE_DRIVING",
    "ILLEGAL_PARKING",
]

SEVERITY_MAP = {
    "HELMET_NON_COMPLIANCE": 4,
    "SEATBELT_NON_COMPLIANCE": 3,
    "TRIPLE_RIDING": 4,
    "RED_LIGHT_VIOLATION": 5,
    "STOP_LINE_VIOLATION": 3,
    "WRONG_SIDE_DRIVING": 5,
    "ILLEGAL_PARKING": 2,
}

CAMERAS = [
    {"name": "MG Road Junction", "latitude": 12.9716, "longitude": 77.5946, "stream_url": "rtsp://cam1.example.com/live"},
    {"name": "Connaught Place", "latitude": 28.6329, "longitude": 77.2195, "stream_url": "rtsp://cam2.example.com/live"},
    {"name": "Marine Drive", "latitude": 18.9440, "longitude": 72.8237, "stream_url": "rtsp://cam3.example.com/live"},
]

SAMPLE_PLATES = [
    "MH12AB1234", "DL01XY5678", "KA03MN9012",
    "TN09PQ3456", "GJ05RS7890", None, None,  # some without plates
]

XAI_TEMPLATES = {
    "HELMET_NON_COMPLIANCE": "Rider detected without helmet — head region shows no helmet structure with confidence {conf:.2f}.",
    "SEATBELT_NON_COMPLIANCE": "Vehicle occupant detected without seatbelt — torso region shows no belt diagonal with confidence {conf:.2f}.",
    "TRIPLE_RIDING": "Motorcycle detected with 3 riders — exceeds legal limit of 2 with confidence {conf:.2f}.",
    "RED_LIGHT_VIOLATION": "Vehicle front edge crossed stop-line during RED signal with confidence {conf:.2f}.",
    "STOP_LINE_VIOLATION": "Vehicle front edge crossed stop-line (signal unknown) with confidence {conf:.2f}.",
    "WRONG_SIDE_DRIVING": "Vehicle motion vector deviates 145.2° from legal direction, confirmed over 4 frames with confidence {conf:.2f}.",
    "ILLEGAL_PARKING": "Vehicle stationary for 32 frames (displacement <5px) inside a no-parking zone with confidence {conf:.2f}.",
}


async def seed():
    async with AsyncSessionLocal() as db:
        # ── Users ──────────────────────────────────────────────────────────
        from sqlalchemy import select
        existing_admin = (await db.execute(select(User).where(User.username == "admin"))).scalar_one_or_none()
        if not existing_admin:
            users = [
                User(username="admin",    password_hash=hash_password("admin123"),    role="administrator"),
                User(username="operator", password_hash=hash_password("operator123"), role="operator"),
                User(username="viewer",   password_hash=hash_password("viewer123"),   role="viewer"),
            ]
            for u in users:
                db.add(u)
            print("✓ Created users: admin/admin123, operator/operator123, viewer/viewer123")
        else:
            print("  Users already exist, skipping")

        await db.flush()

        # ── Cameras ────────────────────────────────────────────────────────
        cams = []
        for c in CAMERAS:
            cam = Camera(**c, active=True)
            db.add(cam)
            cams.append(cam)
        await db.flush()
        print(f"✓ Created {len(cams)} cameras")

        # ── Thresholds ─────────────────────────────────────────────────────
        defaults = {
            "HELMET_NON_COMPLIANCE": 0.70, "SEATBELT_NON_COMPLIANCE": 0.70,
            "TRIPLE_RIDING": 0.60, "RED_LIGHT_VIOLATION": 0.75,
            "STOP_LINE_VIOLATION": 0.65, "WRONG_SIDE_DRIVING": 0.70,
            "ILLEGAL_PARKING": 0.65,
        }
        for vtype, thr in defaults.items():
            db.add(ThresholdConfig(violation_type=vtype, threshold=thr))
        await db.flush()
        print("✓ Created default thresholds")

        # ── Violations ─────────────────────────────────────────────────────
        rng = random.Random(42)
        now = datetime.now(timezone.utc)
        for i in range(50):
            vtype = rng.choice(VIOLATION_TYPES)
            conf = round(rng.uniform(0.65, 0.99), 3)
            cam = rng.choice(cams)
            plate = rng.choice(SAMPLE_PLATES)
            captured = now - timedelta(hours=rng.randint(0, 168))  # last 7 days
            sev = SEVERITY_MAP[vtype]
            if conf >= 0.95:
                sev = min(5, sev + 1)
            elif conf < 0.70:
                sev = max(1, sev - 1)

            v = ViolationRecord(
                frame_id=uuid.uuid4(),
                camera_id=cam.id,
                captured_at=captured,
                violation_type=vtype,
                confidence_score=conf,
                severity_score=sev,
                license_plate_text=plate,
                plate_status="VERIFIED" if plate else None,
                annotated_image_path=f"annotated-images/{cam.id}_{captured.strftime('%Y-%m-%dT%H:%M:%SZ')}_{vtype}.png",
                annotated_image_hash="a" * 64,
                xai_justification=XAI_TEMPLATES[vtype].format(conf=conf),
                confidence_lower=round(max(0, conf - 0.08), 3),
                confidence_upper=round(min(1, conf + 0.05), 3),
                threshold_at_detection=defaults[vtype],
                operator_status=rng.choice(["PENDING", "PENDING", "CONFIRMED", "DISMISSED"]),
                is_gdpr_blurred=False,
            )
            db.add(v)

        await db.commit()
        print("✓ Created 50 sample violations")
        print("\n🎉 Seed complete! Open http://localhost:3000 and log in as admin/admin123")


if __name__ == "__main__":
    asyncio.run(seed())
