"""Read a live Postgres schema into the model.

Only tables and columns for now. Uses pg_catalog directly instead of
information_schema because information_schema reports types in a lossy way
and hides objects depending on privileges.

NOTE this has not been run against a wide range of real databases yet.
"""

from __future__ import annotations

from .model import Column, Schema, Table

# relkind r = ordinary table, p = partitioned table.
_COLUMNS_SQL = """
SELECT n.nspname,
       c.relname,
       a.attname,
       format_type(a.atttypid, a.atttypmod),
       a.attnotnull,
       pg_get_expr(d.adbin, d.adrelid)
FROM pg_attribute a
JOIN pg_class c ON c.oid = a.attrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
WHERE n.nspname = ANY(%s)
  AND c.relkind IN ('r', 'p')
  AND a.attnum > 0
  AND NOT a.attisdropped
ORDER BY n.nspname, c.relname, a.attnum
"""


def introspect(dsn: str, schemas=("public",)) -> Schema:
    try:
        import psycopg  # imported lazily so the rest of the tool works without it
    except ImportError as exc:
        raise RuntimeError(
            "psycopg is required for live introspection, "
            "install with: pip install 'schemadiff[postgres]'"
        ) from exc

    result = Schema()
    with psycopg.connect(dsn) as conn:
        # Read-only on purpose. We should never be able to change the target.
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute(_COLUMNS_SQL, (list(schemas),))
            for nsp, rel, col, typ, notnull, default in cur.fetchall():
                qname = f"{nsp}.{rel}"
                table = result.tables.get(qname)
                if table is None:
                    table = Table(schema=nsp, name=rel)
                    result.tables[qname] = table
                table.columns[col] = Column(
                    name=col, type=typ, nullable=not notnull, default=default
                )

    # TODO(indexes): pg_index + pg_get_indexdef
    # TODO(constraints): pg_constraint + pg_get_constraintdef
    return result
