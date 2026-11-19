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

**The validated record is stored as JSONB, not the raw API response.**
`raw_metadata` holds `RawDatasetRecord.model_dump()`: the fields the query
requests and the model declares, in the model's naming (`total_files`, not
`totalFiles`), plus `fetched_at`. Checks run against stored metadata, so
adding a check over those fields needs no re-crawl. A check over a new field
needs a query change and a re-fetch. Storing the response untouched would
avoid that, at the cost of a stored shape that follows the API's naming.

**No Spark, no Kafka.** The data is about 470 small metadata documents and the
workload is a weekly batch. Neither tool would solve a problem this project has.

**Backend deferred, planned as Node/TypeScript.** The pipeline and its
findings come first. A read-only API will read the tables the pipeline writes
and will not change the schema.

## Ingestion

**No ingestion cap.** The first version fetched the first 50 EEG datasets. In
every fetch, OpenNeuro's listing came back in ascending accession order, so a
cap would permanently hide newly published datasets and the weekly run would
never see anything new. The cap was removed. Each run pages through the whole
listing and idempotent upserts skip what is already stored. Cost: every run
re-reads the full listing.

**Datasets that fail upstream are skipped and reported.** An error response can
still contain data for every other dataset. Errors that point into a specific
dataset (`datasets.edges[i].node`) cause that dataset to be skipped and listed
in the fetch result and in the run's metadata. Any error that cannot be tied
to one dataset aborts the fetch, since it may mean the query is wrong.
Rejected: raising on any error, because one broken upstream dataset would
fail every weekly run; and ignoring errors, because a dataset whose summary
failed to load would be filtered out as "not EEG" and disappear without a
trace. Skipped datasets can't be classified as EEG or not (7 in the first
full fetch).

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

**Catalog rows without code are skipped.** The `checks` table lists checks that
are designed but not implemented. The runner matches code to the catalog by
name and skips rows with no implementation.

**A crashing check records `error` instead of stopping the run.** One broken
check on one dataset shouldn't hide the other results. When a cross-dataset
check crashes, every version gets an `error` row.

**Duplicate detection is a heuristic, reported as `warning`.** A pair is a
candidate when normalized names match, sizes are within 1%, and task sets are
equal. Name alone flagged unrelated datasets (`Rest`, `SimonConflict`), and
the size condition removed them. The 1% tolerance was chosen while looking at
the first 50 datasets. On the full set of about 470 it flagged 7 pairs.
7 of the 7 were confirmed by comparing the OpenNeuro pages, which is the
only precision estimate available. Seven pairs is a small sample, and matching
on name first cannot find copies that were renamed.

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

**The quality checks are not Dagster asset checks.** Check results are domain
data with rule versions and evidence, stored in the Provenance schema and
queryable on their own. Asset checks would keep them as orchestration state.

**Run counts are attached to each asset as metadata.** The reshaping of the
runner's counters is a pure function, so it is unit-tested without a database.

**Two Dagster jobs and two weekly schedules, one per asset.** Ingestion runs
Mondays at 06:00 UTC and the checks at 07:00 UTC. The weekly cadence is an
assumption about how often datasets appear, not a measured rate.
Separate jobs let the checks be re-run on their own, for example after
adding a check or bumping a `rule_version`, without repeating an OpenNeuro
crawl. Tradeoff: the schedules no longer enforce order, so correctness
depends on the time gap. If ingestion fails or runs late, the checks evaluate
the previous week's stored data, which is harmless because checks are
idempotent. Rejected: a single job containing both assets, which enforces
order but forces a re-crawl on every re-check. Possible later improvement: a
sensor that triggers the checks when ingestion succeeds.

## Testing

**Pure logic is tested without a database.** Checks take plain dicts, the
OpenNeuro client is tested against mocked HTTP responses, and result
reshaping is a pure function. Only tests that request `db_conn` need Postgres,
and that fixture removes the `pipeline_runs` and results they create.

## Known limitations

- Every dataset is versioned as `draft`. A later change to a draft is not
  detected, because existing versions are skipped. Real snapshot tags are
  the fix.
- Tests that use the database share the dev database. The cleanup fixture
  removes the runs they create, but running pytest during a real pipeline run
  could delete that run's row. A separate test database is the proper fix.
- The `run()` entrypoints and the Dagster assets are not covered by automated
  tests. Their pure parts are tested, and the entrypoints themselves are thin.
- Each result is committed individually. That is fine at about 470 datasets
  (roughly 1,400 results per run) and should be batched at larger scale.
- `empty_tasks` is a weak signal. OpenNeuro's task list appears to come from
  `task-` labels in file names (not verified against its source), so an empty
  list likely means no such labels were found, not that the study had no tasks.
- Datasets the API fails to return are excluded from all results.
- Schedules only fire while Dagster is running.
- Versions are immutable, so a model fix does not repair data that is already
  stored. Dev data was wiped and re-ingested. A backfill path would be needed
  before production.

## Bugs that taught something

- **`totalFiles` silently dropped.** The API sends camelCase, the model
  declared snake_case, and Pydantic ignores unknown keys by default. Every
  stored version had `total_files` null for weeks, and nothing flagged a field
  that was null in 100% of records. The fix is an alias plus a test, and
  because stored versions are immutable it also required wiping and
  re-ingesting the dev data. `extra="forbid"` would make this fail loudly.
- **A misplaced `break`.** The pagination check sat inside the inner `for`
  loop and only exited that loop. Manual runs hid it because the first page
  already satisfied the limit. A mocked test with a larger limit exposed it.
- **`Json()` placed inside the SQL string.** Python-side wrappers belong in
  the parameters tuple, and the SQL text may only contain names and
  placeholders.
- **An autouse fixture coupled unit tests to the database.** A cleanup
  fixture marked `autouse=True` ran before every test, so mocked HTTP tests
  failed with "connection refused" whenever Postgres was down. Fixed by making
  `db_conn` depend on it instead.
- **An asset shadowed the module it called.** Inside the `check_results` asset,
  `check_results.run()` referred to the asset object, not the script, and
  failed with `'AssetsDefinition' object has no attribute 'run'`.
- **One broken upstream dataset crashed the whole fetch.** A first full fetch
  died on a single dataset whose snapshots returned 404 on OpenNeuro's side.
  The 50-dataset cap had hidden it by never reaching that dataset.
- **Port and SSL conflicts.** The default Postgres port was already taken by
  other local services, and the JDBC driver needed `sslmode=disable` against a
  plain Docker Postgres.