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
`totalFiles`), plus `fetched_at`, `snapshot_tag` and `snapshot_created`. Checks
run against stored metadata, so adding a check over those fields needs no
re-crawl. A check over a new field needs a query change and a re-fetch. Storing
the response untouched would avoid that, at the cost of a stored shape that
follows the API's naming.

**No Spark, no Kafka.** The workload is a weekly batch over a few hundred
metadata documents and the file listings of new versions. The largest response
measured was about 7 MB, and the listing table is 45 MB for 1,291 versions. Neither tool
would solve a problem this project has.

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
full fetch, and the same 7 again on 2026-11-27).

**A dataset's versions are its snapshot tags, not the mutable draft.**
Until December every dataset was stored as one version labeled `draft`, and a
draft keeps changing, so a result could not be tied to a fixed state of a
dataset. A survey of the 477 datasets stored then found that every one has at
least one snapshot: 172 have one, 305 have two or more, 1,286 snapshots in
total, at most 33 for one dataset. The bulk listing now requests each dataset's
snapshot tags and creation times, the latest is the one created last, and each
version's name, summary and analytics are read from its own snapshot (a snapshot
exposes the same fields as the draft). `version_label` is the tag, and a new
tag is a new version on the next run, which the key `(dataset, label)` already
allowed. A dataset with no snapshot would fall back to the label `draft`.
Snapshot creation times are UTC ISO-8601 strings, so ordering them as text is
correct. If a snapshot's metadata cannot be fetched after retries, the dataset
gets no version in that run and is retried in the next one, the same
self-healing as file listings.

**Every snapshot is ingested, not only the latest.** The first snapshot-based run
stored one version for each of 485 datasets. Storing all of them (1,291 versions
of 486 datasets) makes it possible to say when a problem appeared or was fixed,
which `db/queries/version_drift.sql` reports. The cost is about 800 more metadata
and listing requests, paid once, because a stored version is never fetched again.

**Per-version checks run on every version, cross-dataset checks on the latest.**
Metadata and listing checks judge a version on its own, so each version gets a
result. Cross-dataset checks compare datasets with each other, and a dataset's own
versions would be flagged as duplicates (same name, near-identical size, same
recordings), so `run_checks.py` passes them only the version with the newest
snapshot for each dataset.

## File listings and recordings

**Metadata and file lists only, never the recordings.** The corpus is roughly
30 TB by OpenNeuro's own size field, so the pipeline reads one file list per
dataset (one GraphQL call, 1 to 9 seconds in measurements, largest response
about 7 MB) instead of downloading data. Signal-level checks, if added, would
sample a few files per dataset.

**Listings live in their own table, one row per dataset version, as JSONB.**
`dataset_file_listings` (migration V9) keeps raw paths, sizes and the annexed
flag. Checks read `raw_metadata` for every version on every run, so a listing
stays out of that row. The table is 45 MB for 1,291 versions. Rejected: one row
per file, which means about 3.5 million rows, most of them sidecar files that no
check reads.

**A listing belongs to a version and is fetched from that version's snapshot
tag**, or from the draft for the `draft` label. The sync only fetches versions
that have no listing, so a snapshot listing is fetched once. The table still
overwrites on a re-fetch. Draft listings, used before December, described the
file tree as of `fetched_at`.

**A listing is complete or absent, never partial.** Any GraphQL error, HTTP
error, timeout or unparsable body raises, even when the response also carries
some data. A partial listing would make a later check report files as missing
when they exist. The dataset id is validated against `ds` plus digits, and the
tag against a short character set, before they go into a query string.

**A listing with too few raw files is fetched again, one folder at a time.**
OpenNeuro can leave files out of the recursive listing without reporting an
error. Requesting each top-level folder separately returned them: `ds006110`
1.2.2 went from 2,515 files to 79,473, and its versions 1.0.0 to 1.2.1 each
gained about 30,000 files and 11 recordings.

The trigger is fewer raw files than the summary's `total_files`. Counting every
file was tried first and missed 1.0.0 to 1.2.1, because their derivatives hid the
missing raw files. It is only a hint, since the summary can be the wrong one: of
the 14 versions it selected, 5 were incomplete and 9 returned the same number of
files both ways. So the fuller listing is stored and the summary is never treated
as the truth. Rejected: fetching every listing by folder, which needs one request
per top-level folder instead of one per version.

If the second fetch fails, the version is skipped and a listing that may be
incomplete is not stored. A skipped version keeps any listing it already has. Each
folder is retried on its own: at first one failed folder restarted all of them, and
`ds005507` 1.0.0 was fetched on one run and skipped on the next.

**Transient failures are retried, persistent ones are skipped and reported.**
On the first full pass 42 of 468 draft listing requests (9%) failed with a
server-side "fetch failed" error, all within the first 175 of the 468 requests,
and all 42 succeeded on a rerun. The loop now retries twice (after 2 s, then
5 s) and skips a dataset only after the third failure, and snapshot metadata
requests use the same schedule. A skipped dataset has no listing row, so the
"versions missing a listing" query picks it up on the next run. A malformed id
is not retried, and unexpected exceptions are not caught, so a bug cannot hide
as a skipped dataset. All 1,291 stored versions have a listing.

**Recordings are derived from the listing by a pure function.**
`find_recordings` turns paths into (subject, session, file) records and is
tested with paths taken from real datasets. The header file is the recording
(`.edf`, `.bdf`, `.set`, `.vhdr`). BrainVision companions (`.vmrk`, `.eeg`) and
EEGLAB `.fdt` are not counted, so one recording counts once. Anything below a
`derivatives`, `sourcedata` or `code` folder is ignored at any depth, and so are
hidden files: a macOS `._` copy of a header was stored as a recording in all three
versions of `ds007216`. The
extension list and the folder list were written from memory of the BIDS spec
and have not been checked against it yet. EEG files outside a top-level `sub-*`
folder cannot be stored, because `recordings.subject_label` is NOT NULL, so they
are counted and reported instead of failing the run.

**Recordings are upserted and stale rows deleted, never rebuilt from scratch.**
Deleting and re-inserting would give every recording a new id, and
`check_results.recording_id` cascades on delete, so each refresh would erase
per-recording results. Because the listings are stored, a change to the parser
is applied with `run_rebuild_recordings.py`, with no network access.

**The listing's file count is not compared with OpenNeuro's summary count.**
On the draft listings and draft summaries in late November they never matched:
0 of 473 non-empty listings equalled the summary's `totalFiles`. Excluding
`derivatives`, `sourcedata`, `code` and dotfiles put 392 of 473 (83%) within 5
files, against 212 (45%) without the exclusion, so the summary mostly counts the
raw dataset. About 80 datasets still differed by more than 5, and the reason is
unknown. Listings and summaries now come from the same snapshot, and the
comparison has not been repeated. A "counts must match" check would have failed
on nearly every draft.

## Idempotency and versioning

**Every write path is idempotent.** Datasets upsert on `external_id`,
versions on `(dataset_id, version_label)`, listings on `dataset_version_id`,
recordings on `(dataset_version_id, file_path)`, and check results on
`(check, dataset_version, recording, rule_version)`.

**One result row per rule version, overwritten on re-run.** Re-running the
same rule updates its row. Changing a check's logic means bumping
`rule_version`, which adds a new row and preserves the old result. A query that
counts results by check must therefore join on
`cr.rule_version = c.rule_version`, or it counts a changed check twice.
Tradeoff: no per-run history for a given rule version.

**`NULLS NOT DISTINCT` on the unique constraint (migration V8).**
`recording_id` is NULL for dataset-level checks, and Postgres treats NULLs as
distinct by default, which would let duplicates through.

**The code's `rule_version` is authoritative.** The runner warns if the
`checks` table disagrees, because the code is what actually ran.

**Severity and rule version are copied onto each result.** Editing the
catalog later cannot rewrite what a historical result meant.

## Checks

**Three interfaces.** Per-dataset checks receive one metadata dict.
Cross-dataset checks receive every version and return one outcome per version,
and a pair finding is stored as two rows, one per side, each pointing at the
other. Listing checks receive one version's stored file listing and its
metadata. The runner loads listings one at a time and runs every listing check
on each, because holding all of them would mean about 3.5 million file entries
in memory.

**A version with no listing is "not evaluated", not failed.** No result row is
written for it, and the run summary counts it as `not_evaluated`. A failed
fetch therefore cannot show up as a failed check.

**Catalog rows without code are skipped.** The `checks` table lists checks that
are designed but not implemented. The runner matches code to the catalog by
name and skips rows with no implementation.

**A crashing check records `error` instead of stopping the run.** One broken
check on one dataset shouldn't hide the other results. When a cross-dataset
check crashes, every version gets an `error` row.

**`empty_file_listing` fails when a version's listing has no files.** The
evidence records the file count that OpenNeuro's summary reports. On the drafts
it flagged 1 of 477 versions, `ds008837`, whose summary reported 158 files and
whose draft listing was empty on two fetches. It flags 0 of 485 on the latest
snapshots, and on 2026-12-19 the draft of `ds008837` lists 291 files, so the
finding no longer reproduces. Either the draft changed, or the earlier
responses were bad ones that the sync stored as valid. An empty listing is
stored as valid, and the sync does not retry it. The check means exactly "no
files": `ds003816` 1.0.2 has 4 housekeeping files and no data, and passes. That
case belongs to `no_raw_recordings`.

**`recordings_outside_subject_folders` fails when EEG recordings have no
top-level subject folder.** It reuses `find_recordings` and reports the
recordings with no subject, with a count per top-level folder and up to three
example paths. On the drafts it flagged 2 of 477 versions, with 62 recordings:
`ds004584` (32, inside `LTAE_Rest_BIDS/`) and `ds008867` (30, inside
`openneuro_upload/`). Both also had ordinary top-level subject folders (149 and
30), so the layout was mixed. Comparing the draft file lists in late November,
all 120 files in `ds008867`'s wrapper had a top-level file with the same path
and size. In `ds004584`, all 224 wrapper files had a top-level file with the
same path, but none of the 32 `.set` or 32 `.fdt` files matched in size (the
wrapper's were 81% to 83% of the top-level size on average) while 127 of 160
sidecar files did. The check reports where the recordings are, and it does not
say what the extra folder means. It flags 0 of 485 on the latest snapshots,
while the drafts of both datasets still have the recordings outside a subject
folder on 2026-12-19.

**`empty_tasks` reads task labels from file names since rule version 2.** Version
1 read the task list in OpenNeuro's summary, which is sometimes missing or empty
while the files carry labels, so it measured the summary and not the dataset:
`ds002034` flipped between pass and fail on consecutive versions with the same
file count. Version 2 looks for `task-<label>` in the stored listing, outside
`derivatives`, `sourcedata` and `code`, and keeps the summary's list as evidence.
On 1,291 versions, 55 went from fail to pass, 11 stayed fail, 1 went from pass to
fail and 1,224 stayed pass. All 12 failures were looked at and none is a false
alarm: 8 versions have raw EEG files without the label that the BIDS file name
template requires, 1 has archives instead of most EEG files, and 3 have no raw EEG
files. Changes between consecutive versions dropped from 32 to 2, both real. An
empty listing passes, because `empty_file_listing` already reports it.

**`no_raw_recordings` fails when a version has files but no raw EEG recording.**
It reuses `find_recordings`, and its evidence separates the causes: EEG files
without the `_eeg` ending (`misnamed_eeg_files`), processed EEG only
(`processed_eeg_files`), or neither. It fails 10 of 1,291 versions, from 5
datasets, and `empty_tasks` had passed 7 of them, for example because a
`task-*_events.json` was left behind. An empty listing passes, because
`empty_file_listing` reports it.

It warns instead of failing when the listing is shorter than the summary's
`total_files`. The first run failed `ds006110` 1.2.2, whose listing has 2,515
files against 48,902 for the version before, which looked like lost data. The
summary counts 6,427 files, and the dataset's GitHub mirror has the recordings at
that tag, so the listing was incomplete. The sync now repairs such listings, and
that version passes. The warning stays for any that cannot be repaired.

For the datasets that fail, at least one flagged version of each was compared with
the mirror at the same tag, and all agreed. The exception is `ds005127`, which was
not compared: its misnamed files are in the listing.

**`incomplete_brainvision` fails or warns depending on which file is missing.** BIDS
requires a `.vhdr`, `.vmrk` and `.eeg` for each BrainVision recording. Without the
`.eeg` or the `.vhdr` the signal is lost or can't be read, so that fails. Without
only the `.vmrk` the signal is still there, so that warns. It fails 21 versions of
10 datasets and warns on 6 versions of 3. One version of each was compared with the
GitHub mirror at the same tag, and the same files were missing there.

Files are matched by their path without the extension, so a renamed file counts as
missing: `ds004067` has markers named `run-01` and `run-02` for a recording without a
run label. The check does not read the `.vhdr`, which also names the files it
belongs to. Hidden files are ignored, because `ds007216` has 147 macOS `._` files
that would otherwise look like recordings without a header.

**`missing_root_files` follows the levels in the BIDS schema.** The schema marks
`dataset_description.json` as required and `README` as recommended, so the first
fails and the second warns. A README may also end in `.md`, `.rst` or `.txt`. Names
are matched exactly, and a file inside a folder does not count. No version fails, and
46 versions of 30 datasets have no README. The 19 that are latest versions were
compared with the GitHub mirror at the same tag: 17 have no README there either, and
the mirrors of `ds008095` and `ds009206` are empty. Only presence is checked, not
whether the files are valid or useful.

**Cut-off recordings are found from the header, without downloading the signal.** An
EDF or BDF header gives the number of records and the samples in each, so it gives
the file size. A smaller file fails. A larger one warns, and so does a header without
a record count (`-1`), because neither shows lost data. A trial on one file per format
and dataset came first. The middle file found nothing and the smallest found 5, so a
sample depends too much on the choice, and every latest recording is read now.

All 61 cut-off files end partway through a record, which a wrong record count alone
would not explain. Two sizes point at a cause: `ds002720` has exactly 7 MiB, and the
one in `ds004395` ends 4 KB below 2 GiB, a common limit for a single copy.

**Headers are stored, and a failed fetch is not.** `recording_headers` keeps what the
header says instead of a verdict, so the rule can change without fetching again. A
header that makes no sense is stored with its error, because fetching it again gives
the same bytes. A failed fetch leaves no row, so the next run retries it, and the
check reports it as "header not fetched". OpenNeuro's `urls` field gives the link,
because a plain path in its bucket serves the newest file and not the one in the
version. 16 KB is read first, which covers 64 signals.

`truncated_recordings` is registered as a cross-dataset check although it compares
nothing across datasets: those run on latest versions only, like the header sync. A
version without `.edf` or `.bdf` files passes with `recordings: 0`.

**`sidecar_mismatch` is strict about the sampling rate and lenient about channels.**
One recording per dataset was compared before the rule was written. The rate agreed in
103 of the 104 that could be compared, so a rate that no signal has fails. A
difference of up to 1% passes. A rate that only a minority of the signals have warns,
and so does a missing one.

The number of channels differed in about 70 of them, mostly because recorders also save
unused inputs and a status channel. So only the impossible case fails: more EEG
channels described than the file has signals. Annotation signals are never counted.

BIDS lets one `_eeg.json` describe many recordings from a folder above them, so
`find_sidecars` collects every file that applies and the closest one wins. The files are
stored as published in `eeg_sidecars`, and the header rows now keep each signal's label
and samples per record, so the rule can change without fetching again.

**`shared_recordings` groups datasets by their raw recordings, not their names.**
The name rule below misses copies published under different names. This check
takes the (path, size) of every raw EEG data file in each dataset's latest
version and groups datasets that share at least half of the larger one's files.
It finds 13 groups with 31 datasets, of which the name rule flags 16.

- *Data files, not headers.* `find_signal_files` uses `.edf`, `.bdf`, `.eeg`,
  `.fdt`, and `.set` only when it has no `.fdt`. A `.set` changes when events are
  edited: `ds006222` and `ds007509` share all 70 `.fdt` files and none of their
  `.set` sizes.
- *Share of the larger dataset.* Measured on the smaller one, a one-recording
  placeholder copied from a 17-person study (`ds004661`) would count as a
  duplicate of the whole study. Such pairs are stored as `partial_overlaps` and
  pass.
- *The cut-off is not tuned.* Across all 486 datasets every pair with anything in
  common shares either 97% or more, or 6% or less, so any value in between gives
  the same groups.
- *Groups, not pairs.* Linked pairs are merged, so three copies are one group,
  even if two of them match only through the third.
- *Versions that cannot be compared say so.* With no listing or no raw EEG files
  the result is a pass with `compared: false` and a reason.

Equal path and size is not proof of equal content. For four groups a sample of
files was compared by the checksums OpenNeuro's storage publishes, and every
signal file sampled was identical. Rejected: fetching checksums for every file,
because it needs a request per file and would not have changed a group so far.

**The name-based duplicate check is a heuristic, reported as `warning`.** A pair
is a candidate when normalized names match, sizes are within 1%, and task sets are
equal, all read from each dataset's latest version. Name alone flagged
unrelated datasets (`Rest`, `SimonConflict`), and the size condition removed
them. The 1% tolerance was chosen while looking at the first 50 datasets. On
the draft-based run it flagged 7 pairs, and all 7 were compared by hand on the
OpenNeuro pages: each is the same dataset (identical, or a different version of
it). On the latest snapshots it flags 7 pairs again, but not the same ones. Four
of the earlier pairs are still flagged and were reviewed, three dropped out
(`ds002791` / `ds003420`, `ds002833` / `ds003421`, `ds007823` / `ds008082`), and
three new ones appeared (`ds008082` / `ds009198`, `ds008867` / `ds009033`,
`ds009167` / `ds009169`) that have not been reviewed. Which of name, size or
tasks changed for the dropped pairs was not checked, except for `ds007823`: its
latest snapshot is named just `ds007823`. With `ds006033` 1.0.3 stored, it flags
8 pairs (`ds005982` / `ds006033` is the new one). `shared_recordings` groups all
8, and also the three pairs that dropped out. Both checks are kept because they
are independent evidence: this one can flag a copy whose files were renamed.

**`duplicate_file_overlap` compares the file lists of flagged pairs.** For each
pair that `candidate_duplicate_datasets` flags, it loads both stored listings
and records how many files each lists, how many paths they share, and how many
of those also have the same size. The counts go on both sides of the pair with
status `warning` and no threshold, because a cut-off chosen on 7 pairs would be
tuned to those pairs, the same problem as the 1% size tolerance. Only flagged
versions load a listing (16 of 486), so memory stays small, and a pair with a
missing listing is reported with `compared: false`. `ds007666` / `ds007667`
match file for file (666 of 666) and `ds007314` / `ds007315` nearly (76 of 78).
The reviewed pairs were all confirmed, including the one with the lowest
overlap (`ds005872` / `ds007338`, 6 of 20 files matching in size on the latest
snapshots and 4 of 17 on the drafts), so overlap measures how close two copies
are, not whether they are duplicates, which is why the check reports counts and
not a verdict.

**Cross-dataset checks are built per connection.** `DuplicateFileOverlap` and
`SharedRecordings` read stored listings, so they take a loader function, and the
runner builds its default list with `default_cross_checks(conn)`. Tests pass fake loaders.
Rejected: a module-level list of check instances, which cannot hold a
connection.

## Orchestration

**Dagster, with assets that declare dependencies instead of passing data.**
The pipeline's data lives in Postgres, not in memory. `check_results`
therefore declares `deps=[eeg_datasets, file_listings]`, which controls run
order and shows the dependencies in the graph, and reads what it needs from the
database itself. Rejected: passing records between assets through Dagster's IO
managers, which would duplicate what Postgres already stores and put a layer
between the check runner and its source of truth.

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

**Three jobs and three weekly schedules, one per asset.** Ingestion runs
Mondays at 06:00 UTC, file listings at 06:30, recording
headers at 06:45 and checks at 07:00. The weekly
cadence is an assumption about how often datasets appear: the EEG listing grew
from 470 datasets in the first uncapped fetch to 474 on 2026-11-19, 477 on
2026-11-27 and 485 in the December run, about 11 new datasets in the month from
2026-11-19, roughly 2 to 3 a week. A weekly run therefore finds new datasets,
though four observations are a small basis for the cadence. A new snapshot of an
existing dataset is also a new version, which the weekly ingestion picks up and
the weekly listing run then fetches. Separate jobs let any stage be re-run on
its own, for example the checks after adding a check or bumping a
`rule_version`, without repeating an OpenNeuro crawl. Tradeoff: the schedules no
longer enforce order, so correctness depends on the time gaps. If an earlier
stage fails or runs late, the later one evaluates the previous week's stored
data, which is harmless because every stage is idempotent. The weekly listing
run fetches only versions that have no listing yet. Rejected: a single job
containing every asset, which enforces order but forces a re-crawl on every
re-check. Possible later improvement: a sensor that triggers each stage when the
previous one succeeds.

## Testing

**Pure logic is tested without a database.** Checks take plain dicts or plain
lists, the OpenNeuro clients are tested against mocked HTTP responses
(including a two-page pagination test and the snapshot fetch with retries, a
missing snapshot, a non-JSON body and an invalid tag), path parsing is a pure
function, and result reshaping is a pure function. The listing sync takes its
fetch function and its sleep function as parameters, so retry tests run in
milliseconds. Only tests that request `db_conn` or `cleanup_dataset` need
Postgres, and `db_conn` also removes the `pipeline_runs` and results they
create. The latest-version queries are tested against the database with
versions inserted in both orders. The runner tests cover a version with a
listing, a version without one, and a listing check that raises.

**A new check is run against real known-bad data before it is trusted.** Unit
tests only prove that a check does what its author assumed.

A test checks that every registered check has a row in
`db/seed/checks_seed.sql`. It cannot detect a check class that was never
registered, because the seed deliberately lists checks that are designed but not
yet implemented.

## Known limitations

- Cross-dataset checks only evaluate the latest version of each dataset, and an
  older version keeps its old cross-dataset results once a newer one is ingested.
- Results describe published snapshots, not current drafts, and drafts can
  differ (the drafts of `ds004584` and `ds008867` still have recordings outside
  a top-level subject folder that their snapshots do not).
- A dataset is selected as EEG by its draft's modalities, and its snapshot's
  modalities are not re-checked.
- A dataset with no snapshot is stored with the label `draft`. None of the 477
  datasets surveyed in November was in that case.
- Versions are immutable, so a model fix does not repair data that is already
  stored. Dev data was wiped and re-ingested after the `totalFiles` fix and again
  for snapshot versions, so the draft-era results quoted in these documents can
  no longer be regenerated from the stored data. A backfill path would be needed
  before production.
- An empty listing is stored as valid and flagged by `empty_file_listing`. The
  sync does not retry it, so a listing that was empty because of a bad
  response would stay empty.
- Recordings outside a top-level subject folder are not stored in `recordings`
  (its subject column is NOT NULL), so per-recording checks do not see them.
  There are none on the current snapshots.
- The duplicate checks compare paths and sizes, not content hashes, so a copy
  whose files were renamed or re-exported is not found.
- Tests that use the database share the dev database. The cleanup fixture
  removes the runs they create, but running pytest during a real pipeline run
  could delete that run's row. A separate test database is the proper fix.
- The `run()` entrypoints, the rebuild script and the Dagster definitions are
  not covered by automated tests. Their pure parts are tested, and the
  entrypoints themselves are thin.
- An interrupted run (Ctrl+C, a sleeping laptop) leaves its `pipeline_runs`
  row marked `running`. The next run is unaffected.
- Each result is committed individually, now about 11,500 per run. It should be
  batched if that keeps growing.
- An incomplete listing is only noticed if it has fewer raw files than the summary
  counts. Missing derivatives are not noticed, and neither is anything in the 21
  versions whose summary has no count.
- Datasets the API fails to return are excluded from all results.
- Schedules only fire while Dagster is running.
- GitHub runs the suite on every pull request, because one merge reached `main` with
  five failing tests after a conflict resolution had silently reverted a fix. It
  applies the migrations with `psql` instead of Flyway, and skips three Windows-only
  packages in `requirements.txt`. A failing run does not block merging unless `main`
  has a branch rule that requires it.

## Bugs that taught something

- **Findings tied to a mutable draft.** The first ingestion stored every
  dataset as `draft`. Re-ingesting on each dataset's latest snapshot made two
  earlier findings disappear: the empty file list of `ds008837` (its draft now
  lists 291 files) and the wrapper folders in `ds004584` and `ds008867` (still
  in the drafts, absent from the latest snapshots). A result tied to a draft
  cannot be reproduced later, which is what snapshot versions fix. The change
  also moved other numbers: `empty_tasks` went from 9 to 13 fails and three
  duplicate pairs dropped out.
- **A check that measured its source instead of the data.** `empty_tasks` trusted
  the task list in OpenNeuro's summary. Checking every version exposed it: the
  same dataset passed and failed on consecutive versions with the same file count.
  55 of its 66 failures were the summary's fault. Reading file names fixed it.
- **`totalFiles` silently dropped.** The API sends camelCase, the model
  declared snake_case, and Pydantic ignores unknown keys by default. Every
  stored version had `total_files` null for weeks, and nothing flagged a field
  that was null in 100% of records. The fix is an alias plus a test, and
  because stored versions are immutable it also required wiping and
  re-ingesting the dev data. `extra="forbid"` would make this fail loudly.
- **A misplaced `break`.** The pagination check sat inside the inner `for`
  loop and only exited that loop. Manual runs hid it because the first page
  already satisfied the limit. A mocked test with a larger limit exposed it.
- **A fix lost in a merge.** The skip-and-report change was reverted when a
  conflict was resolved in favor of the other side, and the merge went through
  with five failing tests. The suite caught it when run by hand afterward.
- **A check and a README claim built on one example each.** The first version
  of the wrapper-folder check, `nested_bids_root`, flagged datasets whose
  `sub-*` folders were all inside an extra folder. It was designed from one
  example path per dataset and passed all 477 datasets, including the two it
  was written for, because both also have ordinary top-level subject folders.
  Its unit tests passed because they encoded the same assumption as the code.
  The README had described the same two datasets as "wholly nested" for the
  same reason. Querying the whole listing showed the mixed layout, the check was
  replaced by `recordings_outside_subject_folders`, and the README was corrected.
- **Derivatives hidden by a wrapper folder.** The recording parser only
  checked the first path segment against the ignored folders, so
  `openneuro_upload/derivatives/...` was not ignored. Fixed with a test, and
  the stored recordings were re-derived from the saved listings.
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
- **A check with green tests that never ran.** `duplicate_file_overlap` had a
  class and passing tests, but the runner's registry and the catalog row had
  not been updated, so `run_checks.py` finished without errors and simply had
  no line for it. The missing summary line was the only symptom.
