"""Read and write schema snapshots as JSON.

Snapshots let you commit a schema to Git, diff against it later, and run the
whole tool in CI without a live database. They are also what the tests use.
"""

from __future__ import annotations

import json
from typing import Any, Dict

from .model import Column, Schema, Table

SNAPSHOT_VERSION = 1


def schema_to_dict(schema: Schema) -> Dict[str, Any]:
    tables = []
    for qname in sorted(schema.tables):
        t = schema.tables[qname]
        tables.append(
            {
                "schema": t.schema,
                "name": t.name,
                "columns": [
                    {
                        "name": c.name,
                        "type": c.type,
                        "nullable": c.nullable,
                        "default": c.default,
                    }
                    for c in t.columns.values()
                ],
            }
        )
    return {"version": SNAPSHOT_VERSION, "tables": tables}


def schema_from_dict(data: Dict[str, Any]) -> Schema:
    version = data.get("version")
    if version != SNAPSHOT_VERSION:
        raise ValueError(f"unsupported snapshot version {version!r}")
    schema = Schema()
    for t in data.get("tables", []):
        table = Table(schema=t["schema"], name=t["name"])
        for c in t.get("columns", []):
            table.columns[c["name"]] = Column(
                name=c["name"],
                type=c["type"],
                nullable=c.get("nullable", True),
                default=c.get("default"),
            )
        schema.add_table(table)
    return schema


def load_snapshot(path: str) -> Schema:
    with open(path, "r", encoding="utf-8") as fh:
        return schema_from_dict(json.load(fh))


def dump_snapshot(schema: Schema, path: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(schema_to_dict(schema), fh, indent=2)
        fh.write("\n")
