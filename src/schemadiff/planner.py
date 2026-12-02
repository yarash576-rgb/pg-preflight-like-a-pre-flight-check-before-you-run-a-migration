"""Turn a list of Changes into ordered SQL.

Ordering rules, so a plan can actually be applied top to bottom.
  1. create tables
  2. add columns
  3. alter columns (type, null, default)
  4. drop columns
  5. drop tables
Destructive steps go last so a failure halfway leaves the old data in place.

The planner does not execute anything. It only prints SQL for a human (or a
migration tool) to run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

from .diff import Change, ChangeKind
from .model import Column
from .risk import Finding, analyze

_ORDER = {
    ChangeKind.ADD_TABLE: 0,
    ChangeKind.ADD_COLUMN: 1,
    ChangeKind.ALTER_COLUMN_TYPE: 2,
    ChangeKind.SET_DEFAULT: 2,
    ChangeKind.DROP_DEFAULT: 2,
    ChangeKind.DROP_NOT_NULL: 2,
    ChangeKind.SET_NOT_NULL: 3,
    ChangeKind.DROP_COLUMN: 4,
    ChangeKind.DROP_TABLE: 5,
}


@dataclass
class Step:
    change: Change
    sql: str
    findings: List[Finding]


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def quote_qualified(qname: str) -> str:
    schema, _, table = qname.partition(".")
    return f"{quote_ident(schema)}.{quote_ident(table)}"


def _column_def(col: Column) -> str:
    parts = [quote_ident(col.name), col.type]
    if not col.nullable:
        parts.append("NOT NULL")
    if col.default is not None:
        parts.append(f"DEFAULT {col.default}")
    return " ".join(parts)


def render_sql(change: Change) -> str:
    t = quote_qualified(change.table)
    k = change.kind

    if k is ChangeKind.ADD_TABLE:
        assert change.table_def is not None
        cols = ",\n  ".join(_column_def(c) for c in change.table_def.columns.values())
        return f"CREATE TABLE {t} (\n  {cols}\n);"
    if k is ChangeKind.DROP_TABLE:
        return f"DROP TABLE {t};"

    col = quote_ident(change.column or "")
    if k is ChangeKind.ADD_COLUMN:
        assert change.new is not None
        return f"ALTER TABLE {t} ADD COLUMN {_column_def(change.new)};"
    if k is ChangeKind.DROP_COLUMN:
        return f"ALTER TABLE {t} DROP COLUMN {col};"
    if k is ChangeKind.ALTER_COLUMN_TYPE:
        assert change.new is not None
        # No USING clause on purpose. If Postgres cannot cast implicitly the
        # statement should fail loudly and make a human write the cast.
        return f"ALTER TABLE {t} ALTER COLUMN {col} TYPE {change.new.type};"
    if k is ChangeKind.SET_NOT_NULL:
        return f"ALTER TABLE {t} ALTER COLUMN {col} SET NOT NULL;"
    if k is ChangeKind.DROP_NOT_NULL:
        return f"ALTER TABLE {t} ALTER COLUMN {col} DROP NOT NULL;"
    if k is ChangeKind.SET_DEFAULT:
        assert change.new is not None
        return f"ALTER TABLE {t} ALTER COLUMN {col} SET DEFAULT {change.new.default};"
    if k is ChangeKind.DROP_DEFAULT:
        return f"ALTER TABLE {t} ALTER COLUMN {col} DROP DEFAULT;"

    raise NotImplementedError(f"no SQL renderer for {k}")


def build_plan(changes: List[Change]) -> List[Step]:
    # sorted() is stable, so the diff's own ordering is kept inside each group.
    ordered = sorted(changes, key=lambda c: _ORDER[c.kind])
    return [Step(c, render_sql(c), analyze(c)) for c in ordered]


# TODO(transactions): CREATE INDEX CONCURRENTLY cannot run in a transaction,
# so once indexes exist the plan needs to be split into transactional and
# non-transactional phases.
# TODO(dependencies): dropping a column that a view depends on will fail.
# Needs pg_depend awareness in introspect.py first.
