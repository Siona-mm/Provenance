# Provenance

A data-quality pipeline for open EEG research datasets. It ingests dataset
metadata and file listings from OpenNeuro, runs versioned quality checks, and
stores every result with its evidence so findings are queryable and
reproducible. It never downloads the recordings themselves.

## Why

Open datasets are inconsistently documented: placeholder text left in
metadata, undocumented tasks, near-identical datasets published under
different accession numbers. Researchers find these problems weeks into an
analysis. Provenance finds them up front.

## Findings so far

Sample: 486 EEG datasets and their 1,291 published snapshots, as stored in late
December 2026 and checked on 2027-01-01. Every snapshot is a version with its
own results. Unless a line says otherwise, counts are for each dataset's latest
snapshot. 7 datasets failed to load from the API on both full fetches in
November and are excluded, so it is unknown whether they are EEG. Runs before
mid-December stored each dataset as its mutable draft, and findings from those
runs are marked as draft findings.

**Metadata and task checks**

- 1 of 486 datasets has template placeholder text in its metadata (`ds002814`)
- 5 of 486 datasets have no task label in any file name. Counting every
  version, 12 of 1,291 fail, from 6 datasets:

| Dataset | Versions | Cause |
|---|---|---|
| ds004017 | 1.0.0 to 1.0.3 | Raw EEG files have no `task-` label |
| ds003420 | 1.0.0 to 1.0.2 | Raw EEG files have no `task-` label |
| ds002791 | 1.0.0 | Raw EEG files have no `task-` label |
| ds003380 | 1.0.0 | 11 of 12 subjects have `.tar.gz` archives instead of EEG files, and no name has a `task-` label |
| ds003505 | 1.0.0, 1.0.1 | No raw EEG files, only processed EEG (fixed in 1.0.2) |
| ds003816 | 1.0.2 | Only 4 housekeeping files left, down from 6,468 in 1.0.1 |

The BIDS file name template for EEG requires `task-<label>`, so the first three
break the naming rule. The first version of this check read OpenNeuro's summary
instead of the file names and failed 66 versions. 55 of those (83%) do have task
labels in their file names.

**Versions without raw recordings**

10 of 1,291 versions have files but no raw EEG recording (`no_raw_recordings`).
Only one of them is a latest version, `ds003816` 1.0.2:

| Dataset | Versions | What is there instead |
|---|---|---|
| ds003816 | 1.0.2 (latest) | 4 housekeeping files |
| ds005079 | 1.0.1 | 8 files, no data (restored in 2.0.0) |
| ds003505 | 1.0.0, 1.0.1 | MRI and processed EEG (raw EEG added in 1.0.2) |
| ds005530 | 1.0.0 | MRI only (EEG added in 1.0.1) |
| ds005127 | 1.0.0 to 1.0.4 | 234 EEG recordings without the `_eeg` ending (renamed in 2.0.0) |

`ds006110` 1.2.2 looked like an eleventh case, but OpenNeuro's listing was
incomplete, not the dataset (see "About the data source").

**Incomplete BrainVision recordings**

BIDS requires three files for a BrainVision recording: `.vhdr` (header), `.vmrk`
(event markers) and `.eeg` (signal). In 27 versions of 13 datasets at least one
recording lacks a file (`incomplete_brainvision`). These 9 are latest versions:

| Dataset | Version | Result | Signal or header missing | Only markers missing |
|---|---|---|---|---|
| ds003620 | 1.1.1 | fail | 2 | 0 |
| ds004067 | 1.0.1 | fail | 2 | 1 |
| ds005273 | 1.0.0 | fail | 1 | 2 |
| ds005815 | 2.0.1 | fail | 1 | 0 |
| ds006576 | 1.0.5 | fail | 2 | 0 |
| ds007454 | 1.0.1 | fail | 3 | 0 |
| ds003944 | 1.0.1 | warning | 0 | 82 (all) |
| ds003947 | 1.0.1 | warning | 0 | 61 (all) |
| ds009133 | 2.0.0 | warning | 0 | 2 |

The other 18 are older versions. 15 of them fail and 3 get a warning.

**Missing root files**

Every version has the `dataset_description.json` that BIDS requires. 46 versions of
30 datasets have no README, which BIDS recommends, so they get a warning
(`missing_root_files`). 19 of them are latest versions: ds001849, ds002094,
ds002791, ds002833, ds003816, ds004075, ds004502, ds004598, ds004980, ds005089,
ds005273, ds005274, ds005486, ds005571, ds006171, ds007028, ds008095, ds008709 and
ds009206.

**Cut-off recordings**

An `.edf` or `.bdf` header says how large the file should be (`truncated_recordings`).
Of the 32,552 recordings in latest versions whose header could be read from
OpenNeuro, 61 are smaller than that, so their end is missing. They come from 10
datasets:

| Dataset | Version | Recordings cut off | Share of the file present |
|---|---|---|---|
| ds005841 | 1.0.0 | 31 of 288 | 1% to 91% |
| ds004563 | 1.0.1 | 14 of 119 | 6% to 98% |
| ds005170 | 1.1.2 | 8 of 225 | 7% to 11% |
| ds005540 | 1.0.7 | 2 of 103 | 61% and 97% |
| ds002720 | 1.0.1 | 1 of 165 | 56% |
| ds003626 | 2.1.2 | 1 of 30 | all but the last 1.8 KB |
| ds004395 | 2.0.0 | 1 of 6,483 | 50% |
| ds005857 | 1.0.0 | 1 of 110 | 72% |
| ds007181 | 1.0.1 | 1 of 59 | 21% |
| ds009134 | 1.0.0 | 1 of 28 | 79% |

Two more datasets get a warning because their files can't be judged. All 59
recordings of `ds003343` declare a header size that contradicts the rest of the
header, and OpenNeuro refuses access to the 95 recordings of `ds009215`.

**Wrong sampling rates**

`sidecar_mismatch` compares the sampling rate and EEG channel count in the `_eeg.json`
with the header of each `.edf` or `.bdf` recording in latest versions. Of the 32,490
compared, 32,043 agree and 27 have a different sampling rate:

| Dataset | Version | Recordings | Described | In the file |
|---|---|---|---|---|
| ds006465 | 2.0.0 | 20 of 80 (sub-16 to sub-20) | 500 Hz | 1000 Hz |
| ds006171 | 1.0.0 | 4 of 104 (sub-35, sub-36) | 1024 Hz | 2048 Hz |
| ds003555 | 1.0.1 | 2 of 30 (sub-07, sub-30) | 1024 Hz | 2048 Hz |
| ds005540 | 1.0.7 | 1 of 103 (sub-56) | 1200 Hz | 600 Hz |

For the first three datasets the recordings sampled support the header: the event
timings fit it in `ds006465` and `ds006171`, and `channels.tsv` agrees with it in
`ds003555`. For `ds005540` nothing else was found to compare with. No recording has
fewer signals than its described EEG channels.

Five more datasets get a warning. `ds007181` describes the rate of one channel out of
many, and `ds003380`, `ds003626`, `ds005028` and `ds005170` describe no rate, which
BIDS requires.

**Duplicate datasets**

31 of 486 datasets hold the same raw recordings as another dataset. They form 13
groups:

| Group | Raw EEG files | Shared |
|---|---|---|
| ds004849, ds004850, ds004852, ds004853, ds004854, ds004855 | 1 each | 1 |
| ds007823, ds008082, ds009198 | 173 each | 172 or 173 |
| ds002791, ds003420 | 92 each | 92 |
| ds002833, ds003421 | 80 each | 78 |
| ds005863, ds006018 | 357 each | 350 |
| ds005872, ds007338 | 1 each | 1 |
| ds005982, ds006033 | 5 each | 5 |
| ds006222, ds007509 | 70 each | 70 |
| ds007314, ds007315 | 14 each | 14 |
| ds007666, ds007667 | 110 each | 110 |
| ds007895, ds007949 | 44 each | 44 |
| ds008867, ds009033 | 30 each | 30 |
| ds009167, ds009169 | 119 each | 119 |

`shared_recordings` produces these groups and `db/queries/duplicate_groups.sql`
lists them. Two files count as shared when path and size are equal, and datasets
are grouped when they share at least half of the larger one's files. Names are
not used:

- The first group is six datasets with different names whose READMEs call them
  placeholders. The signal file they share is also subject 1 of `ds004661`, a
  17-person study, which is recorded as a partial overlap and not grouped.
- `ds006222` / `ds007509` have different names, the same authors and the same
  signal files, with different events files.
- `ds003885` / `ds003887` have near-identical names but are two experiments from
  one paper. They share no raw recording and are not grouped.

Path and size are strong evidence, not proof. For four of the groups (the
placeholders, `ds007823`, `ds005982` and `ds006222`) a sample of files was also
compared by the checksums OpenNeuro's storage publishes, and every signal file
sampled was identical.

An older rule, `candidate_duplicate_datasets`, compares name, size and tasks. It
flags 16 of these 31 datasets, and `duplicate_file_overlap` counts the files its
pairs have in common (`db/queries/duplicate_pairs.sql`). It misses copies with
different names.

**Changes between versions**

Comparing each version with the one before it (805 comparisons,
`db/queries/version_drift.sql`), the per-version checks changed result 32 times:

- `missing_root_files`: 1 introduced (`ds003816`) and 12 fixed
- `incomplete_brainvision`: 6 introduced and 4 fixed
- `no_raw_recordings`: 2 introduced and 4 fixed
- `empty_tasks`: 1 introduced (`ds003816`) and 1 fixed (`ds003505`)
- `placeholder_metadata`: 1 fixed

**File-tree findings**

- 106,988 EEG recordings were found in the latest-snapshot file lists of the
  486 datasets (255,396 across all 1,291 versions), all under a top-level
  `sub-*` folder. The longest latest listing (`ds005811`, snapshot 1.0.9) has
  83,367 files.
- `empty_file_listing` and `recordings_outside_subject_folders` flag 0 of 1,291
  versions on the snapshots. On the drafts they flagged 1 and 2 of 477 in late
  November, and neither finding reproduces on snapshots:
  - `ds008837`: its draft file list was empty on two fetches while OpenNeuro's
    summary reported 158 files. On 2026-12-19 the draft lists 291 files (38
    `.set` recordings, 18 subjects). Whether the draft changed or the earlier
    responses were bad ones that the sync stored as valid is unknown.
  - `ds004584` and `ds008867`: in late November their drafts held 62 recordings
    outside any top-level `sub-*` folder (32 inside `LTAE_Rest_BIDS/`, 30
    inside `openneuro_upload/`), next to ordinary top-level subject folders (149
    and 30). The drafts still do on 2026-12-19, and the latest snapshots do
    not. In `ds008867` every file in the wrapper's subject folders had a
    top-level file with the same path and size, which looks like a duplicate
    copy. In `ds004584` none of the 32 `.set` or 32 `.fdt` files matched in size
    (the wrapper's were 81 to 83% of the top-level size on average), while 127
    of 160 sidecar files did.
- Draft-era file counts: a draft listing's file count never equalled the
  summary's count (0 of 473 non-empty listings), and excluding `derivatives`,
  `sourcedata`, `code` and dotfiles, 392 of 473 (83%) were within 5 files, which
  suggests the summary mostly counts the raw dataset. Listings and summaries
  now come from the same snapshot, and this comparison has not been repeated.

**About the data source**

- 42 of 468 draft file-list requests (9%) failed on the first pass with a
  server-side error, all within the first 175 requests, and all 42 succeeded on
  a rerun, so the sync retries twice before it skips a dataset. All 1,291 stored
  versions now have a file list.
- OpenNeuro can leave files out of a listing without an error. All five versions
  of `ds006110` were affected: 1.2.2 came back with 2,515 files, and asking for
  one folder at a time returned 79,473. The sync now does that whenever a listing
  has fewer raw files than OpenNeuro's summary counts. That selected 14 versions
  of 9 datasets. The 9 versions that are not `ds006110` were complete: both
  requests returned the same number of files, so there the count is what is off.
- The 7 datasets that fail in the dataset listing failed the same way on both
  earlier full fetches, so they look persistent, unlike the file-list failures.
- 305 of the 486 datasets have two or more snapshots, and 181 have one. The
  most for one dataset is 33.
- OpenNeuro's summary is not a reliable source for tasks: it is sometimes missing
  or has an empty task list while the files carry task labels.

## Architecture

```
OpenNeuro GraphQL API
   |
   |-- dataset listing (paginated, with each dataset's snapshot tags)
   |      --> EEG filter --> every snapshot's metadata (retries)
   |      --> datasets, dataset_versions   (one version = one snapshot tag)
   |
   '-- file listing per version (snapshot tag, retries) --> dataset_file_listings (JSONB)
                                                    |
                                        find_recordings (pure function)
                                                    v
                                                recordings

Check runner --> check_results (status, severity, evidence, rule_version)
   reads every version                        (metadata checks)
   reads dataset_file_listings                (file-tree checks, every version)
   reads the latest version of each dataset   (cross-dataset checks)
```

- **Schema** is managed by Flyway migrations in `db/migrations`, owned by no
  single service.
- **Versions** are OpenNeuro snapshots: every snapshot tag is stored as a version
  of its dataset, so a result belongs to a fixed state of the dataset. A new
  snapshot becomes a new version on the next run.
- **Checks** implement a small interface and are registered in the runner.
  Each result records the rule version that produced it. File-tree checks read
  one stored listing at a time, and a version with no listing is counted as
  not evaluated instead of failed.
- **Idempotent**: re-running ingestion, listings or checks never creates
  duplicate rows.
- **File listings** are stored raw as JSONB. Recordings are derived from them
  by a tested pure function and can be re-derived without network access.
- **Orchestration**: Dagster defines four assets (`eeg_datasets`,
  `file_listings`, `recording_headers`, `check_results`), each with its own job and
  weekly schedule (Mondays 06:00, 06:30, 06:45 and 07:00 UTC). Each run reports its counts as asset
  metadata.

## Run it

```bash
docker compose up -d
flyway -configFiles=db/flyway.conf migrate
docker compose exec -T postgres psql -U provenance -d provenance < db/seed/checks_seed.sql
cd pipeline
cp .env.example .env
pip install -r requirements.txt
```

The seed step loads the check catalog and needs a Bash-style shell (Git Bash,
Linux or macOS). Then run the pipeline with scripts:

```bash
python run_ingestion.py        # dataset metadata, from every snapshot
python run_file_listings.py    # file lists and recordings (slow the first time: about 1,300 requests)
python run_recording_headers.py  # .edf and .bdf headers and their _eeg.json, latest versions only (about an hour the first time)
python run_checks.py
pytest tests/
```

GitHub runs the same tests on every pull request and on `main`
(`.github/workflows/tests.yml`), against an empty database built from the migrations.

`python run_file_listings.py --recheck-short` fetches stored listings again if they
have fewer raw files than OpenNeuro counts.

`python run_rebuild_recordings.py` re-derives recordings from the stored
listings after a change to the parser.

Or run it through Dagster, which provides the UI, run history, and schedules:

```bash
dagster dev -f definitions.py   # then open http://localhost:3000
```

Postgres runs on port 5544 locally, and JDBC URLs need `?sslmode=disable`.

## Status

- [x] Ingestion of every snapshot of each dataset as its own version (`draft`
      only as a fallback)
- [x] Structural checks: `placeholder_metadata`, `empty_tasks` (reads task labels
      from file names since rule version 2)
- [x] Cross-dataset duplicate-candidate check by name, size and tasks
- [x] Duplicate groups by shared raw recordings: `shared_recordings`
- [x] File listings and EEG recordings for every stored version
- [x] File-tree checks: `empty_file_listing`, `recordings_outside_subject_folders`,
      `no_raw_recordings`, `incomplete_brainvision`, `missing_root_files`
- [x] File-list overlap for flagged duplicate pairs: `duplicate_file_overlap`
- [x] Dagster assets, jobs, and weekly schedules
- [x] Version history: every snapshot is checked, and a query reports what
      changed between versions
- [x] Tests run on GitHub for every pull request
- [x] Header checks for `.edf` and `.bdf` files: `truncated_recordings`,
      `sidecar_mismatch`
- [ ] Header checks for the other formats, and signal-level checks (MNE)
- [ ] API and UI

## Known limitations

- Datasets that OpenNeuro's API fails to return are skipped and reported, not
  ingested, so the results exclude them
- Cross-dataset checks only evaluate each dataset's latest version, and an older
  version keeps its old cross-dataset results once a newer one is ingested
- Results describe published snapshots, not current drafts, and drafts can
  differ: the drafts of `ds004584` and `ds008867` still have recordings outside
  a top-level subject folder that their snapshots do not
- A dataset is selected as EEG by its draft's modalities, and its snapshot's
  modalities are not re-checked
- `shared_recordings` compares paths and sizes, not content, so copies whose
  files were renamed or re-exported are not found
- An incomplete file listing is only noticed if it has fewer raw files than
  OpenNeuro's summary counts. Missing derivatives, and the 21 versions without a
  count, are not covered
- `truncated_recordings` and `sidecar_mismatch` cover `.edf` and `.bdf` files in
  latest versions, not `.set` or BrainVision files
- An empty file listing is stored as valid and flagged by a check, and the sync
  does not retry it
- The run entrypoints and Dagster definitions have no automated tests
- Schedules only fire while Dagster is running, and the four schedules do not
  enforce order

See [docs/decisions.md](docs/decisions.md) for design decisions and rejected
alternatives.
