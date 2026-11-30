"""priority matching integrity

Revision ID: a1b2c3d4e5f6
Revises: 5dbac35ad4cd
Create Date: 2026-11-29 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = '5dbac35ad4cd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    with op.batch_alter_table('providers', schema=None) as batch_op:
        batch_op.add_column(sa.Column('service_zones', sa.String(length=500), nullable=True))

    # Backfill service_zones from service_area for existing rows.
    op.execute("UPDATE providers SET service_zones = service_area WHERE service_zones IS NULL")

    op.create_table(
        'complaint_reference_counters',
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('value', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('year'),
    )

    if dialect == 'postgresql':
        op.execute("CREATE SEQUENCE IF NOT EXISTS complaint_reference_seq START WITH 1 INCREMENT BY 1")

    # Partial unique index: one active (non-completed) complaint per customer.
    with op.batch_alter_table('complaints', schema=None) as batch_op:
        batch_op.create_index(
            'uq_active_complaint_per_customer',
            ['customer_id'],
            unique=True,
            sqlite_where=sa.text("status != 'COMPLETED'"),
            postgresql_where=sa.text("status != 'COMPLETED'"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    with op.batch_alter_table('complaints', schema=None) as batch_op:
        batch_op.drop_index('uq_active_complaint_per_customer')

    if dialect == 'postgresql':
        op.execute("DROP SEQUENCE IF EXISTS complaint_reference_seq")

    op.drop_table('complaint_reference_counters')

    with op.batch_alter_table('providers', schema=None) as batch_op:
        batch_op.drop_column('service_zones')
