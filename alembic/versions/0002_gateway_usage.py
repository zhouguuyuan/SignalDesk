"""区分既有网关额度与按量计费，保留请求别名和实际响应模型。"""
from alembic import op
import sqlalchemy as sa

revision = "0002_gateway_usage"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("model_calls", sa.Column("billing_mode", sa.String(30), nullable=False, server_default="metered"))
    op.add_column("model_calls", sa.Column("requested_model", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("model_calls", "requested_model")
    op.drop_column("model_calls", "billing_mode")
