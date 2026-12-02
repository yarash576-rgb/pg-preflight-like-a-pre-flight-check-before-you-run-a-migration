"""Compare two Schema objects and produce a list of Change records.

This module only answers "what is different". It does not decide how to apply
the difference (planner.py) or how dangerous it is (risk.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import List, Optional

from .model import Column, Schema, Table


class ChangeKind(str, Enum):
    ADD_TABLE = "add_table"
    DROP_TABLE = "drop_table"
    ADD_COLUMN = "add_column"
    DROP_COLUMN = "drop_column"
    ALTER_COLUMN_TYPE = "alter_column_type"
    SET_NOT_NULL = "set_not_null"
    DROP_NOT_NULL = "drop_not_null"
    SET_DEFAULT = "set_default"
    DROP_DEFAULT = "drop_default"
    # TODO(indexes): ADD_INDEX, DROP_INDEX
    # TODO(constraints): ADD_CONSTRAINT, DROP_CONSTRAINT


@dataclass
class Change:
    kind: ChangeKind
    table: str  # qualified name
    column: Optional[str] = None
    old: Optional[Column] = None
    new: Optional[Column] = None
    # Only set for ADD_TABLE so the planner can emit CREATE TABLE.
    table_def: Optional[Table] = None


def diff_schemas(old: Schema, new: Schema) -> List[Change]:
    """Return changes needed to turn `old` into `new`, in a stable order."""
    changes: List[Change] = []

    old_names = set(old.tables)
    new_names = set(new.tables)

    for qname in sorted(new_names - old_names):
        changes.append(
            Change(ChangeKind.ADD_TABLE, qname, table_def=new.tables[qname])
        )

    for qname in sorted(old_names - new_names):
        changes.append(Change(ChangeKind.DROP_TABLE, qname))

    for qname in sorted(old_names & new_names):
        changes.extend(_diff_table(old.tables[qname], new.tables[qname]))

    return changes


def _diff_table(old: Table, new: Table) -> List[Change]:
    out: List[Change] = []
    q = new.qualified_name

    for name in new.columns:
        if name not in old.columns:
            out.append(Change(ChangeKind.ADD_COLUMN, q, name, new=new.columns[name]))

    for name in old.columns:
        if name not in new.columns:
            out.append(Change(ChangeKind.DROP_COLUMN, q, name, old=old.columns[name]))

    for name, new_col in new.columns.items():
        old_col = old.columns.get(name)
        if old_col is None:
            continue
        out.extend(_diff_column(q, old_col, new_col))

    # TODO(indexes): diff by name first, then by definition so a rename of an
    # index does not turn into drop + create of the same thing.
    # TODO(constraints): same idea, and watch out for auto-generated names.
    return out


def _diff_column(table: str, old: Column, new: Column) -> List[Change]:
    out: List[Change] = []
    name = new.name

    if old.type != new.type:
        out.append(Change(ChangeKind.ALTER_COLUMN_TYPE, table, name, old=old, new=new))

    if old.nullable and not new.nullable:
        out.append(Change(ChangeKind.SET_NOT_NULL, table, name, old=old, new=new))
    elif not old.nullable and new.nullable:
        out.append(Change(ChangeKind.DROP_NOT_NULL, table, name, old=old, new=new))

    if old.default != new.default:
        kind = (
            ChangeKind.DROP_DEFAULT if new.default is None else ChangeKind.SET_DEFAULT
        )
        out.append(Change(kind, table, name, old=old, new=new))

    # Known gap, we do not detect renames. A renamed column shows up as a drop
    # plus an add, which the risk analyzer will (correctly, but noisily) flag
    # as data loss. See docs/DESIGN.md.
    return out
