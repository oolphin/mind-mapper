"""Disponibilités (congés, absences, astreintes, temps partiel), temps passé par tâche et
plannings de référence.

Le temps passé n'a qu'une source : la table time_entry. Le champ plan_node.spent_min, posé par le
module Coûts (0025), est repris en saisies puis supprimé : pour chaque tâche, chaque personne
affectée reçoit ce temps (c'était la règle du calcul des coûts), daté du jour de l'échéance ou du
début de la tâche, découpé en journées de 24 h au plus. Une tâche sans personne affectée est mise
au nom du premier chef de projet de l'intervention.

Revision ID: 0027_disponibilites_temps
Revises: 0026_securite_comptes
Create Date: 2026-12-08
"""

import uuid
from datetime import UTC, date, datetime, timedelta

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0027_disponibilites_temps"
down_revision = "0026_securite_comptes"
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
    _spent_to_entries()


def _day(value) -> date:
    if value is None:
        return datetime.now(UTC).date()
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return value.date()


def _spent_to_entries() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "spent_min" not in {c["name"] for c in insp.get_columns("plan_node")}:
        return
    rows = bind.execute(
        sa.text(
            "SELECT id, project_id, title, spent_min, due_at, start_at FROM plan_node "
            "WHERE spent_min IS NOT NULL AND spent_min > 0"
        )
    ).all()
    entries = sa.table(
        "time_entry",
        sa.column("id", sa.Uuid()),
        sa.column("project_id", sa.Uuid()),
        sa.column("node_id", sa.Uuid()),
        sa.column("node_title", sa.String()),
        sa.column("user_id", sa.Uuid()),
        sa.column("day", sa.Date()),
        sa.column("minutes", sa.Integer()),
        sa.column("note", sa.Text()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    stamp = datetime.now(UTC)
    out = []
    for node_id, project_id, title, spent, due_at, start_at in rows:
        q = sa.text("SELECT user_id FROM node_assignee WHERE node_id = :n ORDER BY is_lead DESC")
        people = [r[0] for r in bind.execute(q, {"n": node_id})]
        if not people:
            q = sa.text("SELECT user_id FROM project_member WHERE project_id = :p AND role = 'chef_projet' LIMIT 1")
            people = [r[0] for r in bind.execute(q, {"p": project_id})]
        last = _day(due_at or start_at)
        for uid in people:
            left, day = int(spent), last
            while left > 0:
                chunk = min(left, 1440)
                out.append(
                    {
                        "id": uuid.uuid4(),
                        "project_id": project_id,
                        "node_id": node_id,
                        "node_title": (title or "")[:200],
                        "user_id": uid,
                        "day": day,
                        "minutes": chunk,
                        "note": "Repris du champ « temps passé » des coûts",
                        "created_at": stamp,
                        "updated_at": stamp,
                    }
                )
                left -= chunk
                day -= timedelta(days=1)
    if out:
        op.bulk_insert(entries, out)
    with op.batch_alter_table("plan_node") as batch:
        batch.drop_column("spent_min")


def downgrade() -> None:
    # Le champ revient avec, pour chaque tâche, le temps de la personne qui en a saisi le plus.
    with op.batch_alter_table("plan_node") as batch:
        batch.add_column(sa.Column("spent_min", sa.Integer(), nullable=True))
    op.execute(
        "UPDATE plan_node SET spent_min = (SELECT MAX(t.total) FROM (SELECT SUM(minutes) AS total "
        "FROM time_entry WHERE time_entry.node_id = plan_node.id GROUP BY user_id) AS t)"
    )
    op.drop_index("ix_baseline_project_id", table_name="baseline")
    op.drop_table("baseline")
    op.drop_index("ix_time_entry_user_id", table_name="time_entry")
    op.drop_index("ix_time_entry_node_id", table_name="time_entry")
    op.drop_index("ix_time_entry_project_id", table_name="time_entry")
    op.drop_table("time_entry")
    op.drop_table("work_pattern")
    op.drop_index("ix_person_availability_user_id", table_name="person_availability")
    op.drop_table("person_availability")
