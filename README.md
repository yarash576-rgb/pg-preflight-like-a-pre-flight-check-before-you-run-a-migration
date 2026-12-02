# schemadiff

A command line tool that compares two Postgres schemas, prints the migration
needed to get from one to the other, and warns you about steps that can lock a
table or lose data.

This is a work in progress. The tables and columns slice works and is tested.
Indexes, constraints and a few other things are not built yet, see the roadmap
below. I would rather have an honest "not done" than a feature that looks done
and quietly gets things wrong.

## Why

Most diff tools tell you what changed. They do not tell you that the change
you are about to run on a busy production table takes an ACCESS EXCLUSIVE lock
and rewrites every row. I wanted a tool that treats "is this safe to run" as
the main question, and I wanted it usable in CI so a risky migration fails the
build instead of failing an incident channel.

## Install

```
git clone <this repo>
cd schemadiff
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
# only needed if you want to read from a live database
pip install -e ".[postgres]"
```

Needs Python 3.9 or newer.

## Usage

Take a snapshot of a schema. Snapshots are plain JSON so you can commit them.

```
schemadiff snapshot --dsn postgresql://user@host/db -o schema.json
```

Diff two snapshots (or a snapshot and a live database, or two live databases).

```
schemadiff diff examples/old.json examples/new.json
```

Print the SQL plan.

```
schemadiff plan examples/old.json examples/new.json > migration.sql
```

Fail a CI job if anything dangerous shows up.

```
schemadiff plan old.json new.json --fail-on dangerous
```

Exit code is 0 when clean and 2 when something at or above the chosen level
was found.

### Example output

```
$ schemadiff diff examples/old.json examples/new.json
add_table            public.orders
    [SAFE] add-table: New table, no locks on existing data.
add_column           public.users.country
    [DANGEROUS] add-not-null-no-default: NOT NULL column without a default fails if the table has any rows.
        try: Add it nullable, backfill in batches, then add the NOT NULL check.
alter_column_type    public.users.email
    [CAUTION] alter-type-no-rewrite: character varying(100) to text should not rewrite the table, ...
...
```

## What works today

- Snapshot a live schema to JSON (tables and columns only)
- Diff tables and columns, including type, nullability and default changes
- Ordered SQL plan wrapped in a transaction with a lock_timeout
- Risk rules for add column, drop column, drop table, type changes, and
  SET NOT NULL
- `--fail-on` for CI
- Unit tests for the differ, the risk rules, the planner and the CLI

## What does not work yet

- Indexes and constraints are not read, diffed or analyzed at all
- Renames are not detected, a rename shows up as a drop plus an add
- Views, sequences, enums, extensions, triggers and partitions are ignored
- Live introspection has only been tried against a small local database
- The risk rules assume Postgres 11 or newer
- No awareness of table size, so a rewrite on 50 rows is reported the same as
  a rewrite on 500 million

## Roadmap

- [x] Schema model and JSON snapshots
- [x] Table and column diff
- [x] SQL planner with safe ordering
- [x] First set of lock and data loss rules
- [ ] Index diff, with CREATE INDEX CONCURRENTLY split out of the transaction
- [ ] Constraint diff (foreign keys, checks, unique) with NOT VALID plus
      VALIDATE suggestions
- [ ] Rename detection heuristics
- [ ] Optional row count stats file to scale the risk level
- [ ] Dependency awareness (views, FKs) so a plan does not fail halfway
- [ ] Integration tests against a real Postgres in CI
- [ ] Machine readable output (JSON) for other tooling

## Development

```
pytest
```

The layout is small on purpose.

```
src/schemadiff/
  model.py       schema dataclasses
  introspect.py  live Postgres to model
  snapshot.py    model to and from JSON
  diff.py        model vs model to a list of changes
  risk.py        one rule per change kind
  planner.py     changes to ordered SQL
  cli.py         argparse entry point
```

More detail on the design choices and the trade-offs is in
[docs/DESIGN.md](docs/DESIGN.md).

## License

MIT
