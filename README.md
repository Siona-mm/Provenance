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

Sample: the 485 EEG datasets stored as of the latest run (December 2026), each
at its latest OpenNeuro snapshot. OpenNeuro's EEG listing held 474 datasets on
2026-11-19 (about 827,000 files and roughly 30 TB for those 474, by OpenNeuro's
own counts for their drafts), 477 on 2026-11-27 and 485 in the December run. 7
datasets failed to load from the API on both earlier full fetches and are
excluded, so it is unknown whether they are EEG. Earlier runs stored each
dataset as its mutable draft, and two of their findings do not appear on
snapshots; they are marked below.

**Metadata checks**

- 1 of 485 datasets has template placeholder text in its name and a task label
- 13 of 485 datasets document no tasks at all (9 of 477 on the drafts)
- 7 pairs of datasets are flagged as candidate duplicates. Each pair has a
  matching normalized name, matching task metadata, and sizes within 1% of each
  other. Their file lists were then compared:

| Pair | Files (A / B) | Same path | Same path and size | Manual review |
|---|---|---|---|---|
| ds005872 / ds007338 | 20 / 20 | 20 | 6 | Same dataset (identical or a different version) |
| ds007314 / ds007315 | 78 / 79 | 78 | 76 | Same dataset (identical or a different version) |
| ds007666 / ds007667 | 666 / 666 | 666 | 666 | Same dataset (identical or a different version) |
| ds007895 / ds007949 | 458 / 448 | 448 | 379 | Same dataset (identical or a different version) |
| ds008082 / ds009198 | 1569 / 1571 | 1569 | 1388 | Not reviewed |
| ds008867 / ds009033 | 195 / 196 | 195 | 194 | Not reviewed |
| ds009167 / ds009169 | 1195 / 1196 | 1195 | 1194 | Not reviewed |

This table is produced by the `duplicate_file_overlap` check and can be
regenerated with `db/queries/duplicate_pairs.sql`. "Same path" counts the files
of dataset A whose path also exists in B, and "Same path and size" counts those
that also have the same size.

On the draft-based run, 7 pairs were flagged and all 7 were checked by hand on
the OpenNeuro pages: each is the same dataset, either an identical upload or a
different version of it. On the latest snapshots the heuristic flags 7 pairs
again, but not the same 7. Four of the earlier pairs are still flagged (marked
as reviewed above), three dropped out (`ds002791` / `ds003420`,
`ds002833` / `ds003421`, `ds007823` / `ds008082`), and three new ones appeared
that have not been reviewed. Which of name, size or tasks changed for the
dropped pairs was not checked. Low file overlap did not mean a false positive:
`ds005872` / `ds007338` matches in size for only 6 of 20 files (4 of 17 on the
drafts) and was still confirmed, so the overlap numbers describe how close two
copies are, not whether they are duplicates. Shared paths alone are weak
evidence, because BIDS file names are standardized, and neither measure is
proof, because the listings store no content hash. Copies the heuristic does
not flag, such as renamed ones, are not covered, and a handful of pairs from
one reviewer is a small sample.

**File-tree findings**

- 106,830 EEG recordings were found in the latest-snapshot file lists of the
  485 datasets, all under a top-level `sub-*` folder. The largest dataset
  (`ds004395`, snapshot 2.0.0) has a listing of 62,640 files, 6,483 recordings
  and 364 subjects.
- `empty_file_listing` and `recordings_outside_subject_folders` flag 0 of 485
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
  a rerun, so the sync retries twice before it skips a dataset. On the snapshot
  run all 485 file-list requests succeeded and none was skipped.
- The 7 datasets that fail in the dataset listing failed the same way on both
  earlier full fetches, so they look persistent, unlike the file-list failures.
- 305 of the 477 datasets surveyed in November have two or more snapshots (172
  have one, 1,286 snapshots in total, at most 33 for one dataset), so most have
  a version history that is not ingested yet.

## Architecture

```
OpenNeuro GraphQL API
   |
   |-- dataset listing (paginated, with each dataset's snapshot tags)
   |      --> EEG filter --> latest snapshot's metadata (retries)
   |      --> datasets, dataset_versions   (one version = one snapshot tag)
   |
   '-- file listing per version (snapshot tag, retries) --> dataset_file_listings (JSONB)
                                                    |
                                        find_recordings (pure function)
                                                    v
                                                recordings

Check runner --> check_results (status, severity, evidence, rule_version)
   reads the latest version of each dataset   (metadata and cross-dataset checks)
   reads dataset_file_listings                (file-tree checks)
```

- **Schema** is managed by Flyway migrations in `db/migrations`, owned by no
  single service.
- **Versions** are OpenNeuro snapshots: a dataset's version is its latest
  snapshot tag, so a result belongs to a fixed state of the dataset. A new
  snapshot becomes a new version on the next run.
- **Checks** implement a small interface and are registered in the runner.
  Each result records the rule version that produced it. File-tree checks read
  one stored listing at a time, and a version with no listing is counted as
  not evaluated instead of failed.
- **Idempotent**: re-running ingestion, listings or checks never creates
  duplicate rows.
- **File listings** are stored raw as JSONB. Recordings are derived from them
  by a tested pure function and can be re-derived without network access.
- **Orchestration**: Dagster defines three assets (`eeg_datasets`,
  `file_listings`, `check_results`), each with its own job and weekly schedule
  (Mondays 06:00, 06:30 and 07:00 UTC). Each run reports its counts as asset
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
python run_ingestion.py        # dataset metadata, from each dataset's latest snapshot
python run_file_listings.py    # file lists and recordings (15 to 45 minutes the first time)
python run_checks.py
pytest tests/
```

`python run_rebuild_recordings.py` re-derives recordings from the stored
listings after a change to the parser.

Or run it through Dagster, which provides the UI, run history, and schedules:

```bash
dagster dev -f definitions.py   # then open http://localhost:3000
```

Postgres runs on port 5544 locally, and JDBC URLs need `?sslmode=disable`.

## Status

- [x] Ingestion of each dataset's latest snapshot as its version (`draft` only
      as a fallback)
- [x] Structural checks: `placeholder_metadata`, `empty_tasks`
- [x] Cross-dataset duplicate-candidate check
- [x] File listings and EEG recordings for every stored version
- [x] File-tree checks: `empty_file_listing`, `recordings_outside_subject_folders`
- [x] File-list overlap for flagged duplicate pairs: `duplicate_file_overlap`
- [x] Dagster assets, jobs, and weekly schedules
- [ ] Version history: ingest and check every snapshot, and report what
      changed between versions
- [ ] More file-tree checks (candidates: incomplete BrainVision sets, missing
      required root files)
- [ ] Signal-level checks (MNE)
- [ ] API and UI

## Known limitations

- Datasets that OpenNeuro's API fails to return are skipped and reported, not
  ingested, so the results exclude them
- Only the latest snapshot of each dataset is stored, so there is no version
  history yet, and an older version keeps its old results once a newer one is
  ingested
- Results describe published snapshots, not current drafts, and drafts can
  differ: the drafts of `ds004584` and `ds008867` still have recordings outside
  a top-level subject folder that their snapshots do not
- A dataset is selected as EEG by its draft's modalities, and its snapshot's
  modalities are not re-checked
- Duplicate detection is a heuristic. The 1% size tolerance was chosen on the
  first 50 datasets, 4 of the 7 currently flagged pairs have been reviewed by
  hand, and only pairs the name-and-size heuristic flags are compared, so a
  renamed copy is not found
- An empty file listing is stored as valid and flagged by a check, and the sync
  does not retry it
- The run entrypoints and Dagster definitions have no automated tests, and
  there is no CI, so the suite is run by hand before merging
- Schedules only fire while Dagster is running, and the three schedules do not
  enforce order

See [docs/decisions.md](docs/decisions.md) for design decisions and rejected
alternatives.