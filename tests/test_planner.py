from schemadiff.diff import diff_schemas
from schemadiff.model import Column, Schema, Table
from schemadiff.planner import build_plan, quote_ident


def schema_with(table_name, *cols):
    s = Schema()
    t = Table("public", table_name)
    for c in cols:
        t.columns[c.name] = c
    s.add_table(t)
    return s


def test_quote_ident_escapes_quotes():
    assert quote_ident('we"ird') == '"we""ird"'


def test_destructive_steps_come_last():
    old = schema_with("a", Column("id", "bigint", False), Column("old", "text"))
    new = Schema()
    new.tables.update(schema_with("a", Column("id", "bigint", False), Column("new", "text")).tables)
    new.add_table(Table("public", "b", {"id": Column("id", "bigint", False)}))
    sqls = [s.sql for s in build_plan(diff_schemas(old, new))]
    assert sqls[0].startswith("CREATE TABLE")
    assert "ADD COLUMN" in sqls[1]
    assert "DROP COLUMN" in sqls[-1]


def test_create_table_sql():
    old = Schema()
    new = schema_with("t", Column("id", "bigint", False), Column("n", "text", True, "'x'"))
    sql = build_plan(diff_schemas(old, new))[0].sql
    assert '"public"."t"' in sql
    assert '"id" bigint NOT NULL' in sql
    assert "DEFAULT 'x'" in sql
