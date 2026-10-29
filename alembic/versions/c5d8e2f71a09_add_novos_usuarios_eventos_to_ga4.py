"""add novos_usuarios e eventos em ga4_metrica_diaria

Revision ID: c5d8e2f71a09
Revises: b7e3d91a4c52
Create Date: 2026-10-29

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c5d8e2f71a09"
down_revision: Union[str, Sequence[str], None] = "b7e3d91a4c52"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("ga4_metrica_diaria", sa.Column("novos_usuarios", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("ga4_metrica_diaria", sa.Column("eventos", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("ga4_metrica_diaria", "eventos")
    op.drop_column("ga4_metrica_diaria", "novos_usuarios")
