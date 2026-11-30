"""固定流水线快照与模型路由记录；保留原内容版本/用户数据。"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_pipeline_routes"
down_revision = "0004_tag_preferences"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("content_projects", sa.Column("run_spec", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.add_column("model_calls", sa.Column("route_profile", sa.String(80), nullable=True))
    op.add_column("model_calls", sa.Column("route_revision", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("model_calls", "route_revision")
    op.drop_column("model_calls", "route_profile")
    op.drop_column("content_projects", "run_spec")
