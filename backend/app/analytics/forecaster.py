"""Prophet-based 24-hour violation count forecasting. Req 17.1–17.4"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone


def retrain_forecasts() -> None:
    """Load 30 days of hourly data, fit Prophet, write predictions."""
    try:
        import pandas as pd
        from prophet import Prophet  # type: ignore
        from sqlalchemy import text
        from app.db.session import AsyncSessionLocal
        from app.models.violation_forecast import ViolationForecast

        async def _run():
            async with AsyncSessionLocal() as db:
                cutoff = datetime.now(timezone.utc) - timedelta(days=30)
                sql = text("""
                    SELECT camera_id, bucket, SUM(count) AS total
                    FROM violation_hourly
                    WHERE bucket >= :cutoff
                    GROUP BY camera_id, bucket
                    ORDER BY camera_id, bucket
                """)
                rows = (await db.execute(sql, {"cutoff": cutoff})).fetchall()

                if not rows:
                    return

                import pandas as pd
                df = pd.DataFrame(rows, columns=["camera_id", "ds", "y"])
                camera_ids = df["camera_id"].unique()

                for cam in camera_ids:
                    cam_df = df[df["camera_id"] == cam][["ds", "y"]].copy()
                    cam_df["ds"] = pd.to_datetime(cam_df["ds"], utc=True).dt.tz_localize(None)
                    if len(cam_df) < 2:
                        continue

                    try:
                        model = Prophet(interval_width=0.95, daily_seasonality=True)
                        model.fit(cam_df)
                        future = model.make_future_dataframe(periods=24, freq="h")
                        forecast = model.predict(future)
                        last_24 = forecast.tail(24)

                        hist_mean = float(cam_df["y"].mean()) or 1.0

                        for _, row in last_24.iterrows():
                            predicted = max(0.0, float(row["yhat"]))
                            is_hot = predicted > 1.5 * hist_mean
                            fobj = ViolationForecast(
                                camera_id=cam,
                                forecast_hour=row["ds"].to_pydatetime().replace(tzinfo=timezone.utc),
                                predicted_count=predicted,
                                is_hotspot=is_hot,
                            )
                            db.add(fobj)

                        await db.commit()
                    except Exception:
                        continue

        asyncio.run(_run())
    except ImportError:
        pass  # Prophet not installed in lean environments
