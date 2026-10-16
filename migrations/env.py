from alembic import context
from app.settings import Settings
from sqlalchemy import URL, create_engine
from sqlalchemy.pool import NullPool


def run_migrations() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Migrations require an explicit live database.")
    settings = context.config.attributes.get("settings") or Settings.load()
    options = settings.connection_options(maintenance=True)
    url = URL.create(
        "postgresql+psycopg",
        username=options["user"],
        password=options["password"],
        host=options["host"],
        port=options["port"],
        database=options["dbname"],
    )
    engine = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as connection, connection.begin():
            actual = connection.exec_driver_sql(
                "SELECT current_database()"
            ).scalar_one()
            if actual != settings.database:
                raise RuntimeError("Unexpected database identity.")
            connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
            connection.exec_driver_sql("SET LOCAL statement_timeout = '10s'")
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(412009)")
            legacy = connection.exec_driver_sql(
                "SELECT to_regclass('poc.alembic_version')"
            ).scalar_one()
            current = connection.exec_driver_sql(
                "SELECT to_regclass('public.alembic_version')"
            ).scalar_one()
            if legacy and current:
                raise RuntimeError(
                    "Conflicting migration histories; inspect before proceeding."
                )
            if legacy:
                connection.exec_driver_sql(
                    "ALTER TABLE poc.alembic_version SET SCHEMA public"
                )
            # Immutable 0001/0002 revisions need this namespace on fresh databases.
            connection.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS poc")
            context.configure(
                connection=connection,
                target_metadata=None,
                version_table_schema="public",
                transactional_ddl=True,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
