"""Add independent story-selection results without rewriting existing scores or manually maintained business data."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003_ai_selection"
down_revision = "0002_gateway_usage"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("events", sa.Column("selection", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))


def downgrade():
    op.drop_column("events", "selection")
