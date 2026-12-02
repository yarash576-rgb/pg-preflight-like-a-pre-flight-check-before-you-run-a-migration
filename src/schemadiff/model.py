"""In-memory representation of a schema.

Kept deliberately small. Everything the diff engine compares lives here, so
adding a new object kind (indexes, constraints) means adding a dataclass here
first and then teaching diff.py about it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional


@dataclass(frozen=True)
class Column:
    name: str
    # Type exactly as Postgres prints it, e.g. "character varying(255)".
    type: str
    nullable: bool = True
    # Default expression as text from pg_get_expr, or None.
    default: Optional[str] = None


@dataclass
class Table:
    schema: str
    name: str
    columns: Dict[str, Column] = field(default_factory=dict)
    # TODO(indexes): indexes: Dict[str, Index]
    # TODO(constraints): constraints: Dict[str, Constraint]

    @property
    def qualified_name(self) -> str:
        return f"{self.schema}.{self.name}"


@dataclass
class Schema:
    # Keyed by qualified name ("public.users").
    tables: Dict[str, Table] = field(default_factory=dict)

    def add_table(self, table: Table) -> None:
        self.tables[table.qualified_name] = table
