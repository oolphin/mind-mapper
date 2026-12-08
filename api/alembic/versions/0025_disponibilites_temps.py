"""Disponibilités (congés, absences, astreintes, temps partiel), temps passé par tâche et
plannings de référence.

Revision ID: 0025_disponibilites_temps
Revises: 0024_modeles_powerpoint
Create Date: 2026-12-08
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0025_disponibilites_temps"
down_revision = "0024_modeles_powerpoint"
branch_labels = None
depends_on = None

Json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "person_availability" not in tables:
        op.create_table(
            "person_availability",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("user_id", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="CASCADE"), nullable=False),
            sa.Column("kind", sa.String(32), nullable=False),
            sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("label", sa.String(160), nullable=True),
            sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_person_availability_user_id", "person_availability", ["user_id"])
    if "work_pattern" not in tables:
        op.create_table(
            "work_pattern",
            sa.Column("user_id", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("hours_per_day", sa.Float(), nullable=True),
            sa.Column("work_days", sa.JSON(), nullable=True),
            sa.Column("note", sa.String(200), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
    if "time_entry" not in tables:
        op.create_table(
            "time_entry",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
            sa.Column("node_id", sa.Uuid(), sa.ForeignKey("plan_node.id", ondelete="SET NULL"), nullable=True),
            sa.Column("node_title", sa.String(200), nullable=False),
            sa.Column("user_id", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="CASCADE"), nullable=False),
            sa.Column("day", sa.Date(), nullable=False),
            sa.Column("minutes", sa.Integer(), nullable=False),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("node_id", "user_id", "day", name="time_entry_node_user_day_key"),
            sa.CheckConstraint("minutes > 0 AND minutes <= 1440", name="time_entry_minutes_range"),
        )
        op.create_index("ix_time_entry_project_id", "time_entry", ["project_id"])
        op.create_index("ix_time_entry_node_id", "time_entry", ["node_id"])
        op.create_index("ix_time_entry_user_id", "time_entry", ["user_id"])
    if "baseline" not in tables:
        op.create_table(
            "baseline",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("project_id", sa.Uuid(), sa.ForeignKey("project.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("start_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("end_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("window_start", sa.DateTime(timezone=True), nullable=True),
            sa.Column("window_end", sa.DateTime(timezone=True), nullable=True),
            sa.Column("items", Json, nullable=True),
            sa.Column("created_by", sa.Uuid(), sa.ForeignKey("user_account.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_baseline_project_id", "baseline", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_baseline_project_id", table_name="baseline")
    op.drop_table("baseline")
    op.drop_index("ix_time_entry_user_id", table_name="time_entry")
    op.drop_index("ix_time_entry_node_id", table_name="time_entry")
    op.drop_index("ix_time_entry_project_id", table_name="time_entry")
    op.drop_table("time_entry")
    op.drop_table("work_pattern")
    op.drop_index("ix_person_availability_user_id", table_name="person_availability")
    op.drop_table("person_availability")
