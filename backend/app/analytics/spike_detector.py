"""Spike detection — flags violation counts > 2 SD above rolling 7-day mean. Req 13.6"""

from __future__ import annotations

import statistics
from datetime import datetime, timedelta, timezone


def detect_spikes() -> list[dict]:
    """
    Query violation_hourly, compute per-camera per-type rolling mean ± 2 SD,
    flag spikes, push WebSocket alerts.

    Returns list of spike dicts for testing/logging.
    """
    import asyncio
    from sqlalchemy import text
    from app.db.session import AsyncSessionLocal

    spikes: list[dict] = []

    async def _run():
        async with AsyncSessionLocal() as db:
            now = datetime.now(timezone.utc)
            week_ago = now - timedelta(days=7)
            sql = text("""
                SELECT camera_id, violation_type, bucket, count
                FROM violation_hourly
                WHERE bucket >= :week_ago
                ORDER BY camera_id, violation_type, bucket
            """)
            rows = (await db.execute(sql, {"week_ago": week_ago})).fetchall()

            # Group by camera × violation_type
            groups: dict[tuple, list[int]] = {}
            for r in rows:
                key = (str(r[0]), str(r[1]))
                groups.setdefault(key, []).append(int(r[3]))

            for (cam, vtype), counts in groups.items():
                if len(counts) < 2:
                    continue
                mean = statistics.mean(counts)
                sd = statistics.stdev(counts) if len(counts) > 1 else 0
                current = counts[-1]
                if sd > 0 and current > mean + 2 * sd:
                    spikes.append({"camera_id": cam, "violation_type": vtype,
                                   "current": current, "mean": mean, "sd": sd})

            # Push WS alert
            if spikes:
                import json
                from app.api.ws_manager import violation_manager
                payload = json.dumps({"type": "spike_alert", "data": spikes})
                await violation_manager.broadcast(payload)

    asyncio.run(_run())
    return spikes
