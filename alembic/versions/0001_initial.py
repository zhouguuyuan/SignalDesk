"""Initialize events, persistent tasks, evidence, production, and feedback data."""

from alembic import op
from pathlib import Path

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    # Initial SQL was generated from table models and frozen; future model changes must not rewrite historical migrations.
    sql = (Path(__file__).parents[1] / "initial.sql").read_text()
    for statement in sql.split(";"):
        if statement.strip():
            op.execute(statement)


def downgrade():
    raise RuntimeError("To prevent accidental production-data deletion, automatic downgrade does not drop all business tables; restore from a backup")
