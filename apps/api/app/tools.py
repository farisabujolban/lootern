from .contracts import AppError, Column, Constraint, ConstraintKind, SchemaResult, Table
from .database import read_session
from .schema import (
    APPLICATION_TABLES,
    EXPECTED_COLUMNS,
    EXPECTED_CONSTRAINTS,
    TABLE_MEANINGS,
)
from .settings import Settings

COLUMNS_SQL = """
SELECT c.relname AS table_name, a.attname AS column_name,
       pg_catalog.format_type(a.atttypid, a.atttypmod) AS data_type,
       NOT a.attnotnull AS nullable
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid
WHERE n.nspname = %s AND c.relname = ANY(%s)
  AND c.relkind IN ('r', 'v') AND a.attnum > 0 AND NOT a.attisdropped
  AND pg_catalog.has_table_privilege(c.oid, 'SELECT')
ORDER BY c.relname, a.attnum
"""
CONSTRAINTS_SQL = """
SELECT c.relname AS table_name, k.conname AS name, k.contype AS kind,
       pg_catalog.pg_get_constraintdef(k.oid) AS definition
FROM pg_catalog.pg_constraint k
JOIN pg_catalog.pg_class c ON c.oid = k.conrelid
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %s AND c.relname = ANY(%s)
  AND k.contype IN ('p', 'f', 'u', 'c')
  AND pg_catalog.has_table_privilege(c.oid, 'SELECT')
ORDER BY c.relname, k.conname
"""


async def get_database_schema(settings: Settings) -> SchemaResult:
    parameters = ("public", list(APPLICATION_TABLES))
    async with read_session(settings) as connection:
        async with connection.cursor() as cursor:
            await cursor.execute(COLUMNS_SQL, parameters)
            columns = await cursor.fetchall()
            await cursor.execute(CONSTRAINTS_SQL, parameters)
            constraints = await cursor.fetchall()
    tables: dict[str, Table] = {}
    for row in columns:
        name = row["table_name"]
        table = tables.setdefault(
            name,
            Table(name=name, columns=[], constraints=[], meaning=TABLE_MEANINGS[name]),
        )
        table.columns.append(
            Column(
                name=row["column_name"],
                data_type=row["data_type"],
                nullable=row["nullable"],
            )
        )
    if set(tables) != set(APPLICATION_TABLES):
        raise AppError("schema_unavailable", "Run pnpm db:migrate first.")
    kinds: dict[str, ConstraintKind] = {
        "p": "primary_key",
        "f": "foreign_key",
        "u": "unique",
        "c": "check",
    }
    for row in constraints:
        tables[row["table_name"]].constraints.append(
            Constraint(
                name=row["name"],
                kind=kinds[row["kind"]],
                definition=row["definition"],
            )
        )
    for table in tables.values():
        actual_columns = {
            column.name: (column.data_type, column.nullable) for column in table.columns
        }
        actual_keys = {key.name: key.kind for key in table.constraints}
        if (
            actual_columns != EXPECTED_COLUMNS[table.name]
            or actual_keys != EXPECTED_CONSTRAINTS[table.name]
        ):
            raise AppError(
                "schema_unavailable",
                "Schema metadata is inconsistent. Run pnpm db:migrate and review schema changes.",
                503,
                False,
            )
    return SchemaResult(tables=list(tables.values()))
