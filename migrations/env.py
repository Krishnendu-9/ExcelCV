"""Alembic environment: runs migrations against the app's own database.

src.database.init_db() passes its engine in config.attributes; the alembic command line
builds one from DATABASE_URL the same way the app does.
"""

from logging.config import fileConfig

from alembic import context

from src.database import Base, create_engine_for_url, database_url

config = context.config
if config.config_file_name is not None and not config.attributes.get("connection_engine"):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = config.attributes.get("connection_engine") or create_engine_for_url(database_url())
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            # SQLite cannot ALTER most constraints in place; batch mode rebuilds the table.
            render_as_batch=connection.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
