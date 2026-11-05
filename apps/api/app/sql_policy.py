"""SQL policy v1, PostgreSQL 17. Fail closed on every unlisted AST node/field.

The subprocess entry point parses bounded input without database/provider secrets.
The runtime database gate in sql_access.py verifies trusted object resolution.
"""

import json
import sys
from typing import Any

from pglast import parser

from .schema import APPLICATION_TABLES

MAX_QUERY_BYTES = 16384
MAX_NODES = 2048
MAX_DEPTH = 40
# Only these built-in families over builtin table types can reach the database.
FUNCTIONS = {
    "count": (0, 1),
    "sum": (1, 1),
    "avg": (1, 1),
    "min": (1, 1),
    "max": (1, 1),
    "lower": (1, 1),
    "upper": (1, 1),
    "length": (1, 1),
    "abs": (1, 1),
    "round": (1, 2),
}
CASTS = {
    "int2",
    "int4",
    "int8",
    "numeric",
    "text",
    "date",
    "timestamp",
    "timestamptz",
    "bool",
}
OPERATORS = {
    "=",
    "<>",
    "<",
    "<=",
    ">",
    ">=",
    "+",
    "-",
    "*",
    "/",
    "%",
    "~~",
    "!~~",
    "~~*",
    "!~~*",
}
FIELDS = {
    "SelectStmt": {
        "targetList",
        "fromClause",
        "whereClause",
        "groupClause",
        "havingClause",
        "sortClause",
        "limitOffset",
        "limitCount",
        "limitOption",
        "withClause",
        "distinctClause",
        "op",
        "all",
        "larg",
        "rarg",
    },
    "ResTarget": {"name", "val", "location"},
    "RangeVar": {"schemaname", "relname", "inh", "relpersistence", "alias", "location"},
    "ColumnRef": {"fields", "location"},
    "A_Star": set(),
    "List": {"items"},
    "String": {"sval"},
    "A_Const": {"ival", "fval", "sval", "boolval", "isnull", "location"},
    "A_Expr": {
        "kind",
        "name",
        "lexpr",
        "rexpr",
        "location",
        # pglast 8 records source locations for IN/NOT IN list parentheses.
        "rexpr_list_start",
        "rexpr_list_end",
    },
    "BoolExpr": {"boolop", "args", "location"},
    "NullTest": {"arg", "nulltesttype", "location"},
    "BooleanTest": {"arg", "booltesttype", "location"},
    "FuncCall": {
        "funcname",
        "args",
        "agg_star",
        "agg_distinct",
        "agg_filter",
        "funcformat",
        "location",
    },
    "TypeCast": {"arg", "typeName", "location"},
    "TypeName": {"names", "typemod", "location"},
    "SortBy": {"node", "sortby_dir", "sortby_nulls", "location"},
    "JoinExpr": {"jointype", "larg", "rarg", "usingClause", "quals", "alias"},
    "WithClause": {"ctes", "location"},
    "CommonTableExpr": {
        "ctename",
        "aliascolnames",
        "ctematerialized",
        "ctequery",
        "location",
    },
    "RangeSubselect": {"subquery", "alias"},
    "SubLink": {"subLinkType", "testexpr", "operName", "subselect", "location"},
    "CaseExpr": {"arg", "args", "defresult", "location"},
    "CaseWhen": {"expr", "result", "location"},
    "CoalesceExpr": {"args", "location"},
}


class RejectedSqlError(ValueError):
    pass


def names(value: list[dict[str, Any]]) -> list[str]:
    return [part["String"]["sval"] for part in value]


def check_size(tree: object) -> None:
    pending = [(tree, 0)]
    count = 0
    while pending:
        value, depth = pending.pop()
        count += 1
        if count > MAX_NODES or depth > MAX_DEPTH:
            raise RejectedSqlError("syntax_bound")
        if isinstance(value, dict):
            pending.extend((child, depth + 1) for child in value.values())
        elif isinstance(value, list):
            pending.extend((child, depth + 1) for child in value)


def check_function(kind: str, node: dict[str, Any]) -> None:
    if kind == "FuncCall":
        path = names(node["funcname"])
        if len(path) > 2 or (len(path) == 2 and path[0] != "pg_catalog"):
            raise RejectedSqlError("function")
        bounds = FUNCTIONS.get(path[-1])
        if bounds is None or not bounds[0] <= len(node.get("args", [])) <= bounds[1]:
            raise RejectedSqlError("function")
        if node.get("agg_star") and path[-1] != "count":
            raise RejectedSqlError("function")


def check_operation(kind: str, node: dict[str, Any], scope: set[str]) -> None:
    if kind == "RangeVar":
        schema, relation = node.get("schemaname"), node["relname"]
        if schema is None and relation in scope:
            return
        # Physical tables must be explicitly qualified to exclude pg_temp shadowing.
        if schema != "public" or relation not in APPLICATION_TABLES:
            raise RejectedSqlError("relation")
    elif kind == "A_Expr":
        if node["kind"] not in {"AEXPR_OP", "AEXPR_IN", "AEXPR_LIKE", "AEXPR_ILIKE"}:
            raise RejectedSqlError("operator")
        if names(node["name"]) not in [[operator] for operator in OPERATORS]:
            raise RejectedSqlError("operator")
    elif kind == "TypeName":
        path = names(node["names"])
        if (
            len(path) > 2
            or (len(path) == 2 and path[0] != "pg_catalog")
            or path[-1] not in CASTS
        ):
            raise RejectedSqlError("cast")


def check_special(kind: str, node: dict[str, Any], scope: set[str]) -> None:
    check_function(kind, node)
    check_operation(kind, node, scope)
    if kind == "SelectStmt" and node.get("op", "SETOP_NONE") != "SETOP_NONE":
        raise RejectedSqlError("set_operation")
    elif kind == "JoinExpr" and node["jointype"] not in {
        "JOIN_INNER",
        "JOIN_LEFT",
        "JOIN_RIGHT",
        "JOIN_FULL",
    }:
        raise RejectedSqlError("join")
    elif kind == "SubLink" and node["subLinkType"] not in {
        "EXISTS_SUBLINK",
        "EXPR_SUBLINK",
        "ANY_SUBLINK",
        "ALL_SUBLINK",
    }:
        raise RejectedSqlError("subquery")
    elif kind == "SubLink" and node.get("operName"):
        if names(node["operName"]) not in [[operator] for operator in OPERATORS]:
            raise RejectedSqlError("operator")
    elif kind == "SortBy" and node.get("sortby_dir") == "SORTBY_USING":
        raise RejectedSqlError("operator")


def walk(value: Any, scope: set[str]) -> None:  # noqa: C901, one traversal with fail-closed field checks.
    if isinstance(value, list):
        for child in value:
            walk(child, scope)
    elif isinstance(value, dict):
        for kind, node in value.items():
            if (
                kind not in FIELDS
                or not isinstance(node, dict)
                or set(node) - FIELDS[kind]
            ):
                raise RejectedSqlError("syntax")
            check_special(kind, node, scope)
            if kind == "SelectStmt":
                walk_select(node, scope)
            else:
                for key, child in node.items():
                    if key == "alias":
                        if set(child) - {"aliasname", "colnames"}:
                            raise RejectedSqlError("alias")
                        walk(child.get("colnames", []), scope)
                    elif key == "typeName":
                        walk({"TypeName": child}, scope)
                    elif kind == "A_Const":
                        # Constants contain primitive value records, not nested ASTs.
                        continue
                    else:
                        walk(child, scope)


def walk_select(node: dict[str, Any], outer: set[str]) -> None:
    scope = set(outer)
    with_node = node.get("withClause", {})
    if set(with_node) - FIELDS["WithClause"]:
        raise RejectedSqlError("recursive_cte")
    for wrapped in with_node.get("ctes", []):
        cte = wrapped.get("CommonTableExpr", {})
        if not cte or set(cte) - FIELDS["CommonTableExpr"]:
            raise RejectedSqlError("cte")
        walk(cte["ctequery"], scope)
        if "SelectStmt" not in cte["ctequery"]:
            raise RejectedSqlError("cte")
        walk(cte.get("aliascolnames", []), scope)
        scope.add(cte["ctename"])
    for key, value in node.items():
        if key != "withClause":
            walk(value, scope)


def validate(query: str) -> None:
    if (
        not query.strip()
        or len(query.encode("utf-8")) > MAX_QUERY_BYTES
        or "\x00" in query
    ):
        raise RejectedSqlError("input_bound")
    try:
        tree = json.loads(parser.parse_sql_json(query))
    except (parser.ParseError, ValueError, RecursionError) as exc:
        raise RejectedSqlError("parse") from exc
    check_size(tree)
    statements = tree.get("stmts", [])
    if len(statements) != 1 or "SelectStmt" not in statements[0]["stmt"]:
        raise RejectedSqlError("statement")
    walk(statements[0]["stmt"], set())


def main() -> None:
    try:
        validate(sys.stdin.buffer.read(MAX_QUERY_BYTES + 1).decode("utf-8"))
    except (RejectedSqlError, UnicodeError):
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
