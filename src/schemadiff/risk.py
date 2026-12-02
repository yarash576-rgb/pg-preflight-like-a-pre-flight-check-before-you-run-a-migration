"""Lock and data-loss risk analysis.

Each rule looks at one Change and returns zero or more Findings. Rules are
plain functions so they are easy to unit test on their own.

The risk model is conservative. When we are not sure a statement is cheap we
say so, because a false alarm costs a minute of reading and a missed one can
take a table offline.

Rough lock facts this file relies on (Postgres 11+), please verify against
the docs for your version before trusting any of it blindly.
  - ADD COLUMN with a constant default does not rewrite the table.
  - ADD COLUMN with a volatile default rewrites the table.
  - ALTER COLUMN TYPE usually rewrites the table under ACCESS EXCLUSIVE.
  - SET NOT NULL scans the whole table under ACCESS EXCLUSIVE.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import IntEnum
from typing import Callable, List, Optional

from .diff import Change, ChangeKind


class Level(IntEnum):
    SAFE = 0
    CAUTION = 1
    DANGEROUS = 2


@dataclass
class Finding:
    level: Level
    rule: str
    table: str
    column: Optional[str]
    message: str
    suggestion: Optional[str] = None


# Functions whose result changes per row. A default using one of these forces
# a table rewrite when the column is added. Not exhaustive.
_VOLATILE = re.compile(
    r"\b(random|gen_random_uuid|uuid_generate_v\d|clock_timestamp|nextval|"
    r"timeofday|setseed)\s*\(",
    re.IGNORECASE,
)

_VARCHAR = re.compile(r"^character varying\((\d+)\)$")


def _varchar_len(t: str) -> Optional[int]:
    m = _VARCHAR.match(t)
    return int(m.group(1)) if m else None


def is_cheap_type_change(old: str, new: str) -> bool:
    """True for the few type changes Postgres can do without a rewrite.

    Only covers varchar widening and varchar to text. Anything else is treated
    as a rewrite. TODO numeric precision increase, timestamp to timestamptz
    depends on session timezone so leave that one alone.
    """
    if new == "text" and (old == "text" or _varchar_len(old) is not None):
        return True
    old_n, new_n = _varchar_len(old), _varchar_len(new)
    if old_n is not None and new_n is not None and new_n >= old_n:
        return True
    if old == "character varying" and new == "text":
        return True
    return False


def _add_table(c: Change) -> List[Finding]:
    return [Finding(Level.SAFE, "add-table", c.table, None, "New table, no locks on existing data.")]


def _drop_table(c: Change) -> List[Finding]:
    return [
        Finding(
            Level.DANGEROUS,
            "drop-table",
            c.table,
            None,
            "Drops a table and all of its data. Takes ACCESS EXCLUSIVE.",
            "Rename it first and drop later once you are sure nothing reads it.",
        )
    ]


def _add_column(c: Change) -> List[Finding]:
    col = c.new
    assert col is not None
    out: List[Finding] = []
    if not col.nullable and col.default is None:
        out.append(
            Finding(
                Level.DANGEROUS,
                "add-not-null-no-default",
                c.table,
                col.name,
                "NOT NULL column without a default fails if the table has any rows.",
                "Add it nullable, backfill in batches, then add the NOT NULL check.",
            )
        )
    if col.default is not None and _VOLATILE.search(col.default):
        out.append(
            Finding(
                Level.DANGEROUS,
                "add-column-volatile-default",
                c.table,
                col.name,
                "Volatile default forces a full table rewrite under ACCESS EXCLUSIVE.",
                "Add the column without a default, then backfill in batches.",
            )
        )
    if not out:
        out.append(
            Finding(Level.SAFE, "add-column", c.table, col.name, "Metadata-only change.")
        )
    return out


def _drop_column(c: Change) -> List[Finding]:
    return [
        Finding(
            Level.DANGEROUS,
            "drop-column",
            c.table,
            c.column,
            "Destroys data. Also breaks any running code that still reads the column.",
            "Deploy code that stops using it first. If this is really a rename, "
            "use RENAME COLUMN instead.",
        )
    ]


def _alter_type(c: Change) -> List[Finding]:
    assert c.old is not None and c.new is not None
    if is_cheap_type_change(c.old.type, c.new.type):
        return [
            Finding(
                Level.CAUTION,
                "alter-type-no-rewrite",
                c.table,
                c.column,
                f"{c.old.type} to {c.new.type} should not rewrite the table, "
                "but still takes a brief ACCESS EXCLUSIVE lock.",
                "Set lock_timeout so it fails fast instead of queueing behind long queries.",
            )
        ]
    return [
        Finding(
            Level.DANGEROUS,
            "alter-type-rewrite",
            c.table,
            c.column,
            f"{c.old.type} to {c.new.type} likely rewrites the whole table "
            "under ACCESS EXCLUSIVE.",
            "Add a new column, dual write, backfill, swap, drop the old one.",
        )
    ]


def _set_not_null(c: Change) -> List[Finding]:
    return [
        Finding(
            Level.CAUTION,
            "set-not-null-scan",
            c.table,
            c.column,
            "SET NOT NULL scans the whole table while holding ACCESS EXCLUSIVE.",
            "ADD CONSTRAINT ... CHECK (col IS NOT NULL) NOT VALID, then VALIDATE "
            "CONSTRAINT, then SET NOT NULL (PG 12+ skips the scan).",
        )
    ]


def _simple_safe(rule: str, msg: str) -> Callable[[Change], List[Finding]]:
    def rule_fn(c: Change) -> List[Finding]:
        return [Finding(Level.SAFE, rule, c.table, c.column, msg)]

    return rule_fn


_RULES = {
    ChangeKind.ADD_TABLE: _add_table,
    ChangeKind.DROP_TABLE: _drop_table,
    ChangeKind.ADD_COLUMN: _add_column,
    ChangeKind.DROP_COLUMN: _drop_column,
    ChangeKind.ALTER_COLUMN_TYPE: _alter_type,
    ChangeKind.SET_NOT_NULL: _set_not_null,
    ChangeKind.DROP_NOT_NULL: _simple_safe("drop-not-null", "Metadata-only change."),
    ChangeKind.SET_DEFAULT: _simple_safe(
        "set-default", "Only affects future inserts, existing rows untouched."
    ),
    ChangeKind.DROP_DEFAULT: _simple_safe(
        "drop-default", "Only affects future inserts. Check app code relied on it."
    ),
}


def analyze(change: Change) -> List[Finding]:
    rule = _RULES.get(change.kind)
    if rule is None:
        # Unknown kinds must never silently pass as safe.
        return [
            Finding(
                Level.CAUTION,
                "unanalyzed",
                change.table,
                change.column,
                f"No risk rule for {change.kind.value}, review by hand.",
            )
        ]
    return rule(change)


def worst_level(findings: List[Finding]) -> Level:
    return max((f.level for f in findings), default=Level.SAFE)


# ---------------------------------------------------------------------------
# Planned rules, not written yet. Roughly in the order I want to do them.
#
# TODO(indexes)
#   - CREATE INDEX without CONCURRENTLY blocks writes for the whole build.
#   - CREATE INDEX CONCURRENTLY cannot run inside a transaction block, so the
#     planner has to split it out of the main transaction.
#   - DROP INDEX on an index that backs a constraint or a hot query.
#
# TODO(constraints)
#   - ADD FOREIGN KEY without NOT VALID locks both tables while it validates.
#   - ADD CHECK without NOT VALID scans the table under lock.
#   - ADD UNIQUE builds an index, same concerns as CREATE INDEX.
#
# TODO(table size awareness)
#   - Optional --stats file with row counts so a rewrite on a 200 row table
#     is not reported the same as a rewrite on 400M rows.
# ---------------------------------------------------------------------------
