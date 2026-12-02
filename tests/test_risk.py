from schemadiff.diff import Change, ChangeKind
from schemadiff.model import Column
from schemadiff.risk import Level, analyze, is_cheap_type_change, worst_level


def add_col(col):
    return Change(ChangeKind.ADD_COLUMN, "public.t", col.name, new=col)


def test_nullable_add_is_safe():
    assert worst_level(analyze(add_col(Column("x", "text")))) == Level.SAFE


def test_not_null_without_default_is_dangerous():
    f = analyze(add_col(Column("x", "text", nullable=False)))
    assert worst_level(f) == Level.DANGEROUS
    assert f[0].rule == "add-not-null-no-default"


def test_constant_default_is_safe():
    c = Column("x", "integer", nullable=False, default="0")
    assert worst_level(analyze(add_col(c))) == Level.SAFE


def test_volatile_default_is_dangerous():
    c = Column("id", "uuid", nullable=False, default="gen_random_uuid()")
    f = analyze(add_col(c))
    assert any(x.rule == "add-column-volatile-default" for x in f)


def test_now_default_is_not_treated_as_volatile():
    c = Column("t", "timestamptz", nullable=False, default="now()")
    assert worst_level(analyze(add_col(c))) == Level.SAFE


def test_drop_column_is_dangerous():
    ch = Change(ChangeKind.DROP_COLUMN, "public.t", "x", old=Column("x", "text"))
    assert worst_level(analyze(ch)) == Level.DANGEROUS


def test_cheap_type_changes():
    assert is_cheap_type_change("character varying(50)", "character varying(100)")
    assert is_cheap_type_change("character varying(50)", "text")
    assert not is_cheap_type_change("character varying(100)", "character varying(50)")
    assert not is_cheap_type_change("integer", "bigint")


def test_type_rewrite_is_dangerous():
    ch = Change(
        ChangeKind.ALTER_COLUMN_TYPE,
        "public.t",
        "n",
        old=Column("n", "integer"),
        new=Column("n", "bigint"),
    )
    assert worst_level(analyze(ch)) == Level.DANGEROUS
