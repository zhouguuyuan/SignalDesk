"""Run incremental migrations in an isolated PostgreSQL schema without touching business tables in public."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import inspect, text


def test_gateway_usage_upgrade_preserves_legacy_row(postgres):
    path = Path(__file__).resolve().parents[2] / "alembic/versions/0002_gateway_usage.py"
    spec = spec_from_file_location("gateway_usage_migration", path)
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    with postgres.begin() as connection:
        schema = connection.execute(text("SELECT current_schema()")).scalar_one()
        assert schema.startswith("sdtest_")
        resolved = connection.execute(text(
            "SELECT n.nspname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE c.oid='model_calls'::regclass"
        )).scalar_one()
        assert resolved == schema
        with Operations.context(MigrationContext.configure(connection)):
            # The fixture uses current models; restore the pre-migration shape only in its own schema.
            migration.downgrade()
            before = {column["name"] for column in inspect(connection).get_columns("model_calls", schema=schema)}
            assert "billing_mode" not in before and "requested_model" not in before
            connection.execute(text(
                "INSERT INTO model_calls (id,created_at,provider,model,task,reserved_cost,status) "
                "VALUES ('legacy-row',now(),'legacy','old-model','research',0,'succeeded')"
            ))
            migration.upgrade()
            row = connection.execute(text(
                "SELECT billing_mode,requested_model,status FROM model_calls WHERE id='legacy-row'"
            )).one()
            assert tuple(row) == ("metered", None, "succeeded")
            connection.execute(text(
                "UPDATE model_calls SET billing_mode='gateway_plan',requested_model='gpt6' "
                "WHERE id='legacy-row'"
            ))
            migration.downgrade()
            assert connection.execute(text("SELECT status FROM model_calls WHERE id='legacy-row'")).scalar_one() == "succeeded"
            # Restore the fixture's current model shape, then let it clean up only its own schema.
            migration.upgrade()
