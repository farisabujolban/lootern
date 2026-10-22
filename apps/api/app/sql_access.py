"""Effective-access gate for search and analytical SQL on each reader session."""

from typing import Any

import psycopg

from .contracts import AppError
from .schema import APPLICATION_TABLES, EXPECTED_COLUMNS
from .tools import COLUMNS_SQL

# Builtin types supported by policy v1. No domains, arrays, enums or extensions.
TYPE_OIDS = (16, 20, 21, 23, 25, 1043, 1082, 1114, 1184, 1700)

# All checks use effective privileges, so PUBLIC grants count too. System catalogs
# are excluded from the relation grant check, but the AST never permits reading them.
# Index/statistics expressions, predicates and CHECK constraints can execute custom code
# during SELECT planning. Inspect catalog dependencies without planning expressions.
# Partition children can fold expressions stored on an inaccessible parent too.
# Check partition membership separately from whether a table has children.
# CHECK dependencies may reference their own table/columns and builtin objects
# below OID 16384. Reject all other dependencies, including private functions,
# operators, types and collations, regardless of the constraint's name.
# PostgreSQL 17's builtin heap AM has OID 2. Names/handlers do not establish identity.
UNSAFE_ACCESS_SQL = """
SELECT
 EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = current_user
   AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls))
 OR EXISTS (SELECT 1 FROM pg_catalog.pg_auth_members WHERE member =
   (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = current_user))
 OR pg_catalog.has_database_privilege(current_database(), 'CREATE,TEMP')
 OR EXISTS (SELECT 1 FROM pg_catalog.pg_namespace
   WHERE pg_catalog.has_schema_privilege(oid, 'CREATE'))
 OR EXISTS (
   SELECT 1 FROM pg_catalog.pg_class c
   JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
     AND n.nspname NOT LIKE 'pg_toast%%'
     AND c.relkind IN ('r', 'v', 'm', 'f', 'p')
     AND (
       c.relowner = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = current_user)
       OR pg_catalog.has_table_privilege(c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
       OR pg_catalog.has_any_column_privilege(c.oid, 'INSERT,UPDATE,REFERENCES')
       OR ((n.nspname <> 'public' OR NOT c.relname = ANY(%s))
           AND (pg_catalog.has_table_privilege(c.oid, 'SELECT')
                OR pg_catalog.has_any_column_privilege(c.oid, 'SELECT')))
       OR (n.nspname = 'public' AND c.relname = ANY(%s)
           AND (c.relkind <> 'r' OR c.relam <> 2 OR c.relrowsecurity
                OR c.relhassubclass OR c.relispartition
                OR NOT pg_catalog.has_table_privilege(c.oid, 'SELECT')))
     ))
 OR (SELECT count(*) FROM pg_catalog.pg_class c
   JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'public' AND c.relname = ANY(%s)) <> 15
 OR EXISTS (SELECT 1 FROM pg_catalog.pg_proc p
   JOIN pg_catalog.pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'public')
 OR EXISTS (SELECT 1 FROM pg_catalog.pg_operator o
   JOIN pg_catalog.pg_namespace n ON n.oid = o.oprnamespace WHERE n.nspname = 'public')
 OR EXISTS (SELECT 1 FROM pg_catalog.pg_cast WHERE oid >= 16384)
 OR EXISTS (SELECT 1 FROM pg_catalog.pg_attribute a
   JOIN pg_catalog.pg_class c ON c.oid = a.attrelid
   JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'public' AND c.relname = ANY(%s)
     AND a.attnum > 0 AND NOT a.attisdropped
     AND (NOT a.atttypid = ANY(%s)
          OR a.attcollation >= 16384))
 OR EXISTS (SELECT 1 FROM pg_catalog.pg_index i
   JOIN pg_catalog.pg_class c ON c.oid = i.indrelid
   JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'public' AND c.relname = ANY(%s)
     AND (i.indexprs IS NOT NULL OR i.indpred IS NOT NULL
          OR EXISTS (SELECT 1 FROM pg_catalog.unnest(i.indclass) AS opclass WHERE opclass >= 16384)))
 OR EXISTS (SELECT 1 FROM pg_catalog.pg_statistic_ext s
   JOIN pg_catalog.pg_class c ON c.oid = s.stxrelid
   JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'public' AND c.relname = ANY(%s)
     AND s.stxexprs IS NOT NULL)
 OR EXISTS (SELECT 1 FROM pg_catalog.pg_constraint con
   JOIN pg_catalog.pg_class c ON c.oid = con.conrelid
   JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
   JOIN pg_catalog.pg_depend d
     ON d.classid = 'pg_catalog.pg_constraint'::pg_catalog.regclass AND d.objid = con.oid
   WHERE n.nspname = 'public' AND c.relname = ANY(%s) AND con.contype = 'c'
     AND d.refobjid >= 16384
     AND NOT (d.refclassid = 'pg_catalog.pg_class'::pg_catalog.regclass
              AND d.refobjid = con.conrelid))
 AS unsafe
"""


async def verify_sql_access(
    connection: psycopg.AsyncConnection[dict[str, Any]],
) -> None:
    if connection.info.server_version // 10000 != 17:
        raise AppError("sql_rejected", "SQL policy requires PostgreSQL 17.", 422, False)
    async with connection.cursor() as cursor:
        await cursor.execute(COLUMNS_SQL, ("public", list(APPLICATION_TABLES)))
        columns: dict[str, dict[str, tuple[str, bool]]] = {}
        for column in await cursor.fetchall():
            columns.setdefault(column["table_name"], {})[column["column_name"]] = (
                column["data_type"],
                column["nullable"],
            )
        if columns != EXPECTED_COLUMNS:
            raise AppError(
                "schema_unavailable",
                "Schema metadata is inconsistent. Run pnpm db:migrate and review schema changes.",
                503,
                False,
            )
        await cursor.execute(
            UNSAFE_ACCESS_SQL,
            (
                list(APPLICATION_TABLES),
                list(APPLICATION_TABLES),
                list(APPLICATION_TABLES),
                list(APPLICATION_TABLES),
                list(TYPE_OIDS),
                list(APPLICATION_TABLES),
                list(APPLICATION_TABLES),
                list(APPLICATION_TABLES),
            ),
        )
        row = await cursor.fetchone()
        if row is None or row["unsafe"]:
            raise AppError(
                "sql_rejected",
                "Analytical access checks failed. Run explicit reader maintenance and review database permissions and objects.",
                422,
                False,
            )
