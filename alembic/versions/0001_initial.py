"""初始化事件、持久任务、证据、生产与反馈数据。"""

from alembic import op
from pathlib import Path

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    # 初始 SQL 由建表模型生成后冻结，未来模型变更不能改写历史迁移。
    sql = (Path(__file__).parents[1] / "initial.sql").read_text()
    for statement in sql.split(";"):
        if statement.strip():
            op.execute(statement)


def downgrade():
    raise RuntimeError("为防止误删生产数据，不提供自动删除全部业务表的 downgrade；请从备份恢复")
