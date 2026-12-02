from schemadiff.diff import ChangeKind, diff_schemas
from schemadiff.model import Column, Schema, Table


def make(*tables):
    s = Schema()
    for t in tables:
        s.add_table(t)
    return s


def table(name, *cols):
    t = Table("public", name)
    for c in cols:
        t.columns[c.name] = c
    return t


def kinds(changes):
    return [c.kind for c in changes]


def test_identical_schemas_have_no_changes():
    a = make(table("users", Column("id", "bigint", False)))
    b = make(table("users", Column("id", "bigint", False)))
    assert diff_schemas(a, b) == []


def test_added_and_dropped_tables():
    old = make(table("a"), table("b"))
    new = make(table("b"), table("c"))
    changes = diff_schemas(old, new)
    assert kinds(changes) == [ChangeKind.ADD_TABLE, ChangeKind.DROP_TABLE]
    assert changes[0].table == "public.c"
    assert changes[1].table == "public.a"


def test_added_and_dropped_columns():
    old = make(table("t", Column("id", "bigint"), Column("gone", "text")))
    new = make(table("t", Column("id", "bigint"), Column("fresh", "text")))
    ks = kinds(diff_schemas(old, new))
    assert ChangeKind.ADD_COLUMN in ks
    assert ChangeKind.DROP_COLUMN in ks


def test_type_change_detected():
    old = make(table("t", Column("n", "integer")))
    new = make(table("t", Column("n", "bigint")))
    changes = diff_schemas(old, new)
    assert kinds(changes) == [ChangeKind.ALTER_COLUMN_TYPE]


def test_nullability_and_default_changes():
    old = make(table("t", Column("a", "text", True, None), Column("b", "text", False, "'x'")))
    new = make(table("t", Column("a", "text", False, "'y'"), Column("b", "text", True, None)))
    ks = set(kinds(diff_schemas(old, new)))
    assert ks == {
        ChangeKind.SET_NOT_NULL,
        ChangeKind.SET_DEFAULT,
        ChangeKind.DROP_NOT_NULL,
        ChangeKind.DROP_DEFAULT,
    }
