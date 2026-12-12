"""Persist live camera queue readings per station, camera, and category."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0003_ai_camera_queue'
down_revision: Union[str, Sequence[str], None] = '0002_telegram_fields'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'station_queues',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('station_id', sa.Integer(), nullable=False),
        sa.Column('camera_id', sa.String(length=64), nullable=False),
        sa.Column('category', sa.String(length=12), nullable=False),
        sa.Column('cars', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('captured_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('cars >= 0 AND cars <= 500'),
        sa.ForeignKeyConstraint(['station_id'], ['stations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('station_id', 'camera_id', 'category', name='uq_station_queue_source'),
    )
    op.create_index('ix_station_queues_station_id', 'station_queues', ['station_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_station_queues_station_id', table_name='station_queues')
    op.drop_table('station_queues')
