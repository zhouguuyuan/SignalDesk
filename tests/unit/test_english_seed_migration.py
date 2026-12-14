"""English seed upgrades preserve custom copy, identities, aliases, and feedback weights."""
import importlib.util
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

from alembic.migration import MigrationContext
from alembic.operations import Operations
import pytest
import sqlalchemy as sa

from backend.preferences.service import SEED_TAGS


@pytest.fixture
def migration():
    path = Path(__file__).resolve().parents[2] / "alembic/versions/0006_english_seed_copy.py"
    spec = importlib.util.spec_from_file_location("english_seed_copy_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def database(migration, monkeypatch):
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    tags = sa.Table("tags", metadata,
                    sa.Column("id", sa.String(), primary_key=True),
                    sa.Column("slug", sa.String(), unique=True),
                    sa.Column("name", sa.String()), sa.Column("description", sa.Text()),
                    sa.Column("aliases", sa.Text()), sa.Column("base_weight", sa.Float()),
                    sa.Column("blocked", sa.Boolean()))
    metadata.create_all(engine)
    try:
        with engine.begin() as connection:
            for tag_id, slug, old_name, _, old_description, _ in migration._COPY:
                connection.execute(tags.insert().values(id=tag_id, slug=slug, name=old_name,
                    description=old_description, aliases="retained-" + slug,
                    base_weight=1.7, blocked=True))
            monkeypatch.setattr(migration, "op", SimpleNamespace(
                execute=connection.execute, inline_literal=sa.literal))
            yield connection, tags
    finally:
        engine.dispose()


def test_migration_targets_current_english_defaults(migration):
    current = {tag["slug"]: tag for tag in SEED_TAGS}
    assert {row[1] for row in migration._COPY} == set(current)
    for _, slug, _, name, _, description in migration._COPY:
        assert (name, description) == (current[slug]["name"], current[slug]["description"])


def test_upgrade_changes_only_default_copy(migration, database):
    connection, tags = database
    before = {row.slug: dict(row._mapping) for row in connection.execute(sa.select(tags))}
    migration.upgrade()
    for row in connection.execute(sa.select(tags)):
        expected = before[row.slug]
        copy = next(item for item in migration._COPY if item[1] == row.slug)
        expected.update(name=copy[3], description=copy[5])
        assert dict(row._mapping) == expected


def test_edits_are_preserved_per_field_and_custom_ids_are_untouched(migration, database):
    connection, tags = database
    connection.execute(tags.update().where(tags.c.slug == "model-release").values(name="Editorial name"))
    connection.execute(tags.update().where(tags.c.slug == "reasoning-models").values(description="Editorial description"))
    connection.execute(tags.update().where(tags.c.slug == "ai-agents").values(id="custom-tag"))
    migration.upgrade()
    rows = {row.slug: row for row in connection.execute(sa.select(tags))}
    expected = {tag["slug"]: tag for tag in SEED_TAGS}
    assert rows["model-release"].name == "Editorial name"
    assert rows["model-release"].description == expected["model-release"]["description"]
    assert rows["reasoning-models"].name == expected["reasoning-models"]["name"]
    assert rows["reasoning-models"].description == "Editorial description"
    legacy = next(row for row in migration._COPY if row[1] == "ai-agents")
    assert rows["ai-agents"].description == legacy[4]


def test_downgrade_reverts_only_unchanged_default_copy(migration, database):
    connection, tags = database
    migration.upgrade()
    connection.execute(tags.update().where(tags.c.slug == "model-release").values(name="Keep my edit"))
    migration.downgrade()
    rows = {row.slug: row for row in connection.execute(sa.select(tags))}
    assert len(rows) == len(migration._COPY)
    for _, slug, old_name, _, old_description, _ in migration._COPY:
        assert rows[slug].name == ("Keep my edit" if slug == "model-release" else old_name)
        assert rows[slug].description == old_description
        assert rows[slug].base_weight == 1.7 and rows[slug].blocked
        assert rows[slug].aliases == "retained-" + slug


def test_offline_postgresql_sql_retains_identity_and_value_conditions(migration, monkeypatch):
    output = StringIO()
    context = MigrationContext.configure(dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output})
    monkeypatch.setattr(migration, "op", Operations(context))
    migration.upgrade()
    statements = [part.strip() for part in output.getvalue().split(";") if part.strip()]
    assert statements
    assert all(statement.startswith("UPDATE tags SET ") for statement in statements)
    assert all("WHERE tags.id = " in statement and "AND tags.slug = " in statement for statement in statements)
    assert all("AND tags.name = " in statement or "AND tags.description = " in statement for statement in statements)
