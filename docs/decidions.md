# Design decisions

## Architecture

**PostgreSQL with Flyway migrations, run standalone.** The schema lives in
`db/migrations` and belongs to no single service. Neither the pipeline nor a
future API can alter it implicitly. Rejected: ORM-managed schema
(Hibernate `ddl-auto`, Prisma migrate), because two services share the
database and neither should own its shape.

**Raw SQL via psycopg2 for the write path, no ORM.** The writes are a few
parameterized upserts using `ON CONFLICT`, which an ORM would obscure.
Values are always passed as parameters, never interpolated into SQL.

**Raw API responses are kept as JSONB.** Extract and load first, derive
later (ELT). Checks run against stored metadata, so new checks never need
a re-crawl.

**No Spark, no Kafka.** The data is a few hundred small JSON documents and
the workload is batch. Neither tool would solve a problem this project has.

**Backend deferred, planned as Node/TypeScript.** The findings come first.
An API over an empty `check_results` table proves nothing.

## Idempotency and versioning

**Every write path is idempotent.** Datasets upsert on `external_id`,
versions on `(dataset_id, version_label)`, and check results on
`(check, dataset_version, recording, rule_version)`.

**One result row per rule version, overwritten on re-run.** Re-running the
same rule updates its row. Changing a check's logic means bumping
`rule_version`, which adds a new row and preserves the old result.
Tradeoff: no per-run history for a given rule version.

**`NULLS NOT DISTINCT` on the unique constraint (migration V8).**
`recording_id` is NULL for dataset-level checks, and Postgres treats NULLs as
distinct by default, which would let duplicates through.

**The code's `rule_version` is authoritative.** The runner warns if the
`checks` table disagrees, because the code is what actually ran.

**Severity and rule version are copied onto each result.** Editing the
catalog later cannot rewrite what a historical result meant.

## Checks

**Two interfaces.** Per-dataset checks receive one metadata dict. Cross-dataset
checks receive every version and return one outcome per version. A pair finding
is stored as two rows, one per side, each pointing at the other.

**A crashing check records `error` instead of stopping the run.** One broken
check on one dataset shouldn't hide the other results.

**Duplicate detection is a heuristic, reported as `warning`.** A pair is a
candidate when normalized names match, sizes are within 1%, and task sets are
equal. Name alone flagged unrelated datasets (`Rest`, `SimonConflict`), and
the size condition removed them. The threshold was tuned on 50 datasets.
Manual review confirmed both flagged pairs, but two pairs cannot estimate
precision.

## Orchestration

**Dagster, with assets that declare dependencies instead of passing data.**
The pipeline's data lives in Postgres, not in memory. `check_results`
therefore declares `deps=[eeg_datasets]`, which controls run order and shows
the dependency in the graph, and reads what it needs from the database itself.
Rejected: passing records between assets through Dagster's IO managers, which
would duplicate what Postgres already stores and put a layer between the
check runner and its source of truth.

**Dagster's own state is kept out of the Provenance database.** Run history,
logs, and schedules are orchestration state. `datasets`, `check_results`, and
`pipeline_runs` are domain data. Dagster stores its state locally
(`DAGSTER_HOME`, gitignored). Reasons: Flyway owns the Provenance schema and
Dagster's tables would not be under its control; resetting the dev database
must not erase orchestration history, and the reverse; and replacing the
orchestrator should not touch the data schema.

**Two Dagster jobs and two weekly schedules, one per asset.** Ingestion runs
Mondays at 06:00 UTC and the checks at 07:00 UTC.
Separate jobs let the checks be re-run on their own, for example after
adding a check or bumping a `rule_version`, without repeating an OpenNeuro
crawl. Tradeoff: the schedules no longer enforce order, so correctness
depends on the time gap. If ingestion fails or runs late, the checks evaluate
the previous week's stored data, which is harmless because checks are
idempotent. Rejected: a single job containing both assets, which enforces
order but forces a re-crawl on every re-check. Possible later improvement: a
sensor that triggers the checks when ingestion succeeds.


## Known limitations

- Every dataset is versioned as `draft`. A later change to a draft is not
  detected. Real snapshot tags are the fix.
- Tests share the dev database. A fixture removes the runs they create, but
  running pytest during a real pipeline run could delete that run's row. A
  separate test database is the proper fix.
- Each result is committed individually. That is fine at 50 datasets and
  should be batched at scale.
- `empty_tasks` is a weak signal. OpenNeuro derives tasks from file names, so
  an empty list means no `task-` labels were found.

## Bugs that taught something

- **`totalFiles` silently dropped.** The API sends camelCase, the model
  declared snake_case, and Pydantic ignores unknown keys by default. Every
  record had `total_files=None` and nothing failed. Fixed with an alias, plus a
  test. `extra="forbid"` would make this fail loudly.
- **A misplaced `break`.** The pagination check sat inside the inner `for`
  loop and only exited that loop. Manual runs hid it because the first page
  already satisfied the limit. A mocked test with a larger limit exposed it.
- **`Json()` placed inside the SQL string.** Python-side wrappers belong in
  the parameters tuple, and the SQL text may only contain names and
  placeholders.
- **Port and SSL conflicts.** The default Postgres port was already taken by
  other local services, and the JDBC driver needed `sslmode=disable` against a
  plain Docker Postgres.