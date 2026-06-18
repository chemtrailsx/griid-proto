"""Initial schema — full ATVDS PostgreSQL + TimescaleDB schema.

Creates all tables, indexes, hypertables, and the violation_hourly
continuous aggregate materialized view with a refresh policy.

Revision ID: 0001
Revises: (none — first migration)
Create Date: 2024-07-15 00:00:00.000000

Requirements: 10.3, 13.1, 20.1, 21.3
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# ---------------------------------------------------------------------------
# Revision identifiers
# ---------------------------------------------------------------------------
revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _execute(sql: str) -> None:
    """Execute raw SQL via op.execute (handles both str and text)."""
    op.execute(sa.text(sql))


# ---------------------------------------------------------------------------
# Upgrade
# ---------------------------------------------------------------------------

def upgrade() -> None:
    # ------------------------------------------------------------------
    # 0. Enable required PostgreSQL extensions
    # ------------------------------------------------------------------
    _execute("CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE")
    _execute('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"')
    _execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    # ------------------------------------------------------------------
    # 1. users — authentication and access control
    # ------------------------------------------------------------------
    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("username", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column(
            "role",
            sa.Text(),
            nullable=False,
            comment="One of: viewer, operator, administrator",
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "role IN ('viewer','operator','administrator')",
            name="ck_users_role",
        ),
        sa.UniqueConstraint("username", name="uq_users_username"),
    )

    # ------------------------------------------------------------------
    # 2. api_keys — bearer token store (hashed)
    # ------------------------------------------------------------------
    op.create_table(
        "api_keys",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("key_hash", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_api_keys_user_id",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("key_hash", name="uq_api_keys_key_hash"),
    )

    # ------------------------------------------------------------------
    # 3. cameras — camera registry and calibration data
    # ------------------------------------------------------------------
    op.create_table(
        "cameras",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("stream_url", sa.Text(), nullable=True),
        sa.Column("latitude", sa.Double(), nullable=True),
        sa.Column("longitude", sa.Double(), nullable=True),
        sa.Column(
            "calibration",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Stop-line coords, lane directions",
        ),
        sa.Column(
            "no_parking_zones",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Array of polygon coordinate arrays",
        ),
        sa.Column(
            "active",
            sa.Boolean(),
            server_default=sa.text("TRUE"),
            nullable=True,
        ),
    )

    # ------------------------------------------------------------------
    # 4. violation_records — core time-series violation data
    # ------------------------------------------------------------------
    op.create_table(
        "violation_records",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("frame_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("camera_id", postgresql.UUID(as_uuid=True), nullable=True),
        # captured_at is the time dimension for the hypertable partition
        sa.Column(
            "captured_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
        ),
        sa.Column("violation_type", sa.Text(), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False),
        sa.Column(
            "severity_score",
            sa.SmallInteger(),
            nullable=True,
        ),
        sa.Column("license_plate_text", sa.Text(), nullable=True),
        sa.Column("plate_status", sa.Text(), nullable=True),
        sa.Column("annotated_image_path", sa.Text(), nullable=True),
        sa.Column("annotated_image_hash", sa.Text(), nullable=True),
        sa.Column(
            "raw_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("xai_justification", sa.Text(), nullable=True),
        sa.Column("xai_overlay_url", sa.Text(), nullable=True),
        sa.Column("confidence_lower", sa.Float(), nullable=True),
        sa.Column("confidence_upper", sa.Float(), nullable=True),
        sa.Column("threshold_at_detection", sa.Float(), nullable=True),
        sa.Column(
            "operator_status",
            sa.Text(),
            server_default=sa.text("'PENDING'"),
            nullable=True,
        ),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "is_gdpr_blurred",
            sa.Boolean(),
            server_default=sa.text("FALSE"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "severity_score BETWEEN 1 AND 5",
            name="ck_vr_severity_score",
        ),
        sa.CheckConstraint(
            "plate_status IN ('VERIFIED','UNVERIFIED','PLATE_UNREADABLE')",
            name="ck_vr_plate_status",
        ),
        sa.CheckConstraint(
            "operator_status IN ('PENDING','CONFIRMED','DISMISSED')",
            name="ck_vr_operator_status",
        ),
        sa.ForeignKeyConstraint(
            ["camera_id"],
            ["cameras.id"],
            name="fk_vr_camera_id",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name="fk_vr_reviewed_by",
        ),
    )

    # ------------------------------------------------------------------
    # 4a. Convert violation_records into a TimescaleDB hypertable
    #     partitioned by captured_at (time dimension).
    #     Requirement 10.3, 13.1
    # ------------------------------------------------------------------
    _execute(
        "SELECT create_hypertable("
        "    'violation_records',"
        "    'captured_at',"
        "    if_not_exists => TRUE,"
        "    migrate_data  => TRUE"
        ")"
    )

    # ------------------------------------------------------------------
    # 4b. Indexes on violation_records
    # ------------------------------------------------------------------
    # Composite index for camera-time queries (most frequent access pattern)
    op.create_index(
        "idx_vr_camera",
        "violation_records",
        ["camera_id", sa.text("captured_at DESC")],
    )
    # Index for license-plate lookups
    op.create_index(
        "idx_vr_plate",
        "violation_records",
        ["license_plate_text"],
    )
    # Composite index for violation-type time-range queries
    op.create_index(
        "idx_vr_type",
        "violation_records",
        ["violation_type", sa.text("captured_at DESC")],
    )
    # Descending severity index for the review queue default sort
    op.create_index(
        "idx_vr_severity",
        "violation_records",
        [sa.text("severity_score DESC"), sa.text("created_at DESC")],
    )

    # ------------------------------------------------------------------
    # 5. violation_groups — multi-violation frame grouping
    # ------------------------------------------------------------------
    op.create_table(
        "violation_groups",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("frame_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("camera_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "captured_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "violation_ids",
            postgresql.ARRAY(postgresql.UUID(as_uuid=True)),
            nullable=False,
        ),
        sa.Column(
            "summary",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(
            ["camera_id"],
            ["cameras.id"],
            name="fk_vg_camera_id",
        ),
        sa.UniqueConstraint("frame_id", name="uq_vg_frame_id"),
    )

    # ------------------------------------------------------------------
    # 6. violation_forecasts — Prophet predictive hotspot predictions
    # ------------------------------------------------------------------
    op.create_table(
        "violation_forecasts",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("camera_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "forecast_hour",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
        ),
        sa.Column("predicted_count", sa.Float(), nullable=False),
        sa.Column(
            "is_hotspot",
            sa.Boolean(),
            server_default=sa.text("FALSE"),
            nullable=True,
        ),
        sa.Column("mape_7d", sa.Float(), nullable=True),
        sa.Column(
            "generated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(
            ["camera_id"],
            ["cameras.id"],
            name="fk_vf_camera_id",
        ),
    )

    # ------------------------------------------------------------------
    # 7. threshold_config — per-violation-type confidence thresholds
    #    Requirement 21.3
    # ------------------------------------------------------------------
    op.create_table(
        "threshold_config",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("violation_type", sa.Text(), nullable=False),
        sa.Column(
            "camera_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="NULL means global threshold for this violation type",
        ),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("changed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "changed_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
        sa.Column("previous_value", sa.Float(), nullable=True),
        sa.CheckConstraint(
            "threshold BETWEEN 0.5 AND 0.99",
            name="ck_tc_threshold_range",
        ),
        sa.ForeignKeyConstraint(
            ["camera_id"],
            ["cameras.id"],
            name="fk_tc_camera_id",
        ),
        sa.ForeignKeyConstraint(
            ["changed_by"],
            ["users.id"],
            name="fk_tc_changed_by",
        ),
    )

    # ------------------------------------------------------------------
    # 8. model_metrics — rolling performance metrics per violation class
    #    Requirement 20.1
    # ------------------------------------------------------------------
    op.create_table(
        "model_metrics",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        # recorded_at is the time dimension for the hypertable partition
        sa.Column(
            "recorded_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("violation_type", sa.Text(), nullable=False),
        sa.Column("precision_score", sa.Float(), nullable=True),
        sa.Column("recall_score", sa.Float(), nullable=True),
        sa.Column("f1_score", sa.Float(), nullable=True),
        sa.Column("map_score", sa.Float(), nullable=True),
        sa.Column("sample_count", sa.Integer(), nullable=True),
    )

    # ------------------------------------------------------------------
    # 8a. Convert model_metrics into a TimescaleDB hypertable
    #     partitioned by recorded_at.
    #     Requirement 20.1
    # ------------------------------------------------------------------
    _execute(
        "SELECT create_hypertable("
        "    'model_metrics',"
        "    'recorded_at',"
        "    if_not_exists => TRUE,"
        "    migrate_data  => TRUE"
        ")"
    )

    # ------------------------------------------------------------------
    # 9. audit_log — immutable action trail for RBAC and threshold changes
    # ------------------------------------------------------------------
    op.create_table(
        "audit_log",
        sa.Column(
            "id",
            sa.BigInteger(),
            sa.Identity(always=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target_type", sa.Text(), nullable=True),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("source_ip", sa.Text(), nullable=True),
        sa.Column(
            "occurred_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
    )

    # Index for fast per-user audit queries
    op.create_index(
        "idx_audit_user",
        "audit_log",
        ["user_id", sa.text("occurred_at DESC")],
    )
    # Index for per-target queries (e.g., history of a specific violation record)
    op.create_index(
        "idx_audit_target",
        "audit_log",
        ["target_type", "target_id", sa.text("occurred_at DESC")],
    )

    # ------------------------------------------------------------------
    # 10. violation_hourly — TimescaleDB continuous aggregate
    #     Materialises hourly rollups for fast analytics queries.
    #     Requirement 13.1
    # ------------------------------------------------------------------
    _execute(
        """
        CREATE MATERIALIZED VIEW violation_hourly
        WITH (timescaledb.continuous) AS
            SELECT
                time_bucket('1 hour', captured_at) AS bucket,
                camera_id,
                violation_type,
                COUNT(*)                            AS count,
                AVG(confidence_score)               AS avg_confidence,
                AVG(severity_score)                 AS avg_severity
            FROM violation_records
            GROUP BY bucket, camera_id, violation_type
        WITH NO DATA
        """
    )

    # ------------------------------------------------------------------
    # 10a. Add automatic refresh policy for violation_hourly
    #      Keeps the view fresh within a 1-hour lag, refreshing hourly.
    # ------------------------------------------------------------------
    _execute(
        """
        SELECT add_continuous_aggregate_policy(
            'violation_hourly',
            start_offset  => INTERVAL '3 hours',
            end_offset    => INTERVAL '1 hour',
            schedule_interval => INTERVAL '1 hour'
        )
        """
    )


# ---------------------------------------------------------------------------
# Downgrade — drop everything in reverse creation order
# ---------------------------------------------------------------------------

def downgrade() -> None:
    # ------------------------------------------------------------------
    # Remove continuous aggregate refresh policy and view
    # ------------------------------------------------------------------
    _execute(
        "SELECT remove_continuous_aggregate_policy('violation_hourly', if_exists => TRUE)"
    )
    _execute("DROP MATERIALIZED VIEW IF EXISTS violation_hourly CASCADE")

    # ------------------------------------------------------------------
    # Drop indexes (Alembic doesn't auto-drop indexes that reference
    # expressions, so we handle them explicitly)
    # ------------------------------------------------------------------
    op.drop_index("idx_audit_target", table_name="audit_log")
    op.drop_index("idx_audit_user", table_name="audit_log")
    op.drop_index("idx_vr_severity", table_name="violation_records")
    op.drop_index("idx_vr_type", table_name="violation_records")
    op.drop_index("idx_vr_plate", table_name="violation_records")
    op.drop_index("idx_vr_camera", table_name="violation_records")

    # ------------------------------------------------------------------
    # Drop tables in reverse FK dependency order
    # ------------------------------------------------------------------
    op.drop_table("audit_log")
    op.drop_table("model_metrics")
    op.drop_table("threshold_config")
    op.drop_table("violation_forecasts")
    op.drop_table("violation_groups")
    op.drop_table("violation_records")
    op.drop_table("cameras")
    op.drop_table("api_keys")
    op.drop_table("users")
