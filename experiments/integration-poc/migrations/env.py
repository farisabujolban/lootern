from alembic import context
from app.settings import Settings
from sqlalchemy import URL, create_engine
from sqlalchemy.pool import NullPool


def run_migrations() -> None:
    if context.is_offline_mode():
        raise RuntimeError("Fixture migrations require an explicit live database.")
    settings = context.config.attributes.get("poc_settings") or Settings.load()
    settings.connection_options(maintenance=True)
    url = URL.create(
        "postgresql+psycopg",
        username="lootern_poc_owner",
        password=settings.owner_password.get_secret_value(),
        host="127.0.0.1",
        port=settings.port,
        database=settings.database,
    )
    engine = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as connection, connection.begin():
            actual = connection.exec_driver_sql(
                "SELECT current_database()"
            ).scalar_one()
            if actual != settings.database:
                raise RuntimeError("Unexpected fixture database identity.")
            connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
            connection.exec_driver_sql("SET LOCAL statement_timeout = '10s'")
            # One migrator per fixture database, held until transaction completion.
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(412009)")
            connection.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS poc")
            context.configure(
                connection=connection,
                target_metadata=None,
                version_table_schema="poc",
                transactional_ddl=True,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
