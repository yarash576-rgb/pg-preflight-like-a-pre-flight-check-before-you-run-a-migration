# Design notes

Short write up of choices I made and the ones I am still unsure about.

## Diff, plan and risk are separate on purpose

The differ only says what is different. The planner only says how to express
that as SQL. The risk analyzer only looks at one change at a time and says how
bad it is. That keeps each piece small enough to test without a database, and
it means I can add a new object kind by touching each stage once.

The cost is that some risks depend on more than one change. For example adding
a column and then setting NOT NULL on it in the same plan is fine if the table
is empty and bad if it is not. Right now each change is judged alone, which is
conservative. Plan level rules are a later problem.

## Snapshots instead of only live connections

Reading a live database is what people expect, but snapshots are what make the
tool useful in Git and CI. You commit schema.json, a PR changes it, and the
diff runs with no credentials. It also made testing much simpler.

## Conservative risk levels

SAFE, CAUTION and DANGEROUS. When a rule is not sure, it picks the higher
level. A false alarm costs someone a minute. A missed table rewrite can cost an
outage. The type change rule is the clearest example, only varchar widening
and varchar to text are treated as cheap, everything else is assumed to
rewrite the table even though some other casts are binary coercible.

## No USING clause on type changes

If Postgres cannot cast the old type to the new one implicitly, the generated
statement fails. I think that is correct. Guessing a cast and silently
changing data is worse than a plan that stops and makes you write it.

## Everything in one transaction, for now

The plan is wrapped in BEGIN and COMMIT with a short lock_timeout so a step
that cannot get its lock fails fast instead of queueing behind a long query and
blocking every other query behind it. This will have to change when indexes
land, because CREATE INDEX CONCURRENTLY refuses to run inside a transaction.
The plan will need a transactional phase and a non-transactional phase.

## Renames

A renamed column looks identical to a drop plus an add. I do not want to guess
silently, since a wrong guess is a data loss bug. Options I am considering.

- An explicit hints file the user maintains
- A heuristic (same type, same position, similar name) that only produces a
  suggestion, never an automatic rename

Leaning towards the hints file first.

## Open questions

- How much should the tool know about table size. A stats file is easy to add
  but it is one more thing for users to keep fresh.
- Whether to support more than the public schema in one run by default.
- Whether the planner should ever emit the "safer" multi step version of a
  dangerous change, or only describe it in the warning.
