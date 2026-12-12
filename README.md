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

Sample: the 477 EEG datasets stored as of the latest run. OpenNeuro's listing
held 474 on 2026-11-19 (about 827,000 files and roughly 30 TB for those 474, by
OpenNeuro's own counts) and 477 on 2026-11-27. All checks ran on all 477
versions, and the three datasets added after the first 474 produced no new
findings: the counts are identical. 7 further datasets fail to load from the API
and are excluded (the same 7 in the first full fetch and on 2026-11-27), so it
is unknown whether they are EEG.

**Metadata checks**

- 1 dataset still has template placeholder text in its name and a task label
- 9 datasets document no tasks at all
- 7 pairs of datasets were flagged as candidate duplicates. Each pair has a
  matching normalized name, matching task metadata, and sizes within 0.47% of
  each other. Their file lists were then compared:

| Pair | Size gap | Files (A / B) | Same path | Same path and size | Manual review |
|---|---|---|---|---|---|
| ds002791 / ds003420 | 0.005% | 650 / 975 | 650 | 555 | Different versions of the same dataset |
| ds002833 / ds003421 | 0.468% | 626 / 1031 | 626 | 561 | Different versions of the same dataset |
| ds005872 / ds007338 | 0.006% | 17 / 20 | 17 | 4 | Same dataset (identical or a different version) |
| ds007314 / ds007315 | 0.0% | 78 / 79 | 78 | 76 | Same dataset (identical or a different version) |
| ds007666 / ds007667 | 0.0% | 666 / 666 | 666 | 666 | Same dataset (identical or a different version) |
| ds007823 / ds008082 | 0.0% | 1568 / 1569 | 1568 | 1165 | Same dataset (identical or a different version) |
| ds007895 / ds007949 | 0.0% | 458 / 448 | 448 | 379 | Same dataset (identical or a different version) |

This table is produced by the `duplicate_file_overlap` check and can be
regenerated with `db/queries/duplicate_pairs.sql`. "Same path" counts the files
of dataset A whose path also exists in B, and "Same path and size" counts those
that also have the same size.

All seven flagged pairs were checked by hand on the OpenNeuro pages,
and each is the same dataset, either an identical upload
or a different version of it. That is 7 of 7 for the pairs the heuristic
flagged. It says nothing about copies it does not flag, such as renamed ones,
and seven pairs from one reviewer is a small sample. Low file overlap did not
mean a false positive: `ds005872` / `ds007338` matches in size for only 4 of 17
files and was still confirmed, so the overlap numbers describe how close two
copies are, not whether they are duplicates. Shared paths alone are weak
evidence, because BIDS file names are standardized, and neither measure is
proof, because the listings store no content hash.

**File-tree findings**

- 107,593 EEG recordings are stored across 476 dataset versions, found from
  their file lists, plus 62 more that no top-level `sub-*` folder leads to
  (107,655 in total). The largest dataset (`ds004395`) has a listing of 62,640
  files, 6,483 recordings and 364 subjects.
- `empty_file_listing` flags 1 of 477 versions. `ds008837` reports 158 files
  in OpenNeuro's summary, but its draft file listing was empty on two separate
  fetches.
- `recordings_outside_subject_folders` flags 2 of 477 versions, with 62
  recordings that no top-level `sub-*` folder leads to: `ds004584` (32,
  inside `LTAE_Rest_BIDS/`) and `ds008867` (30, inside `openneuro_upload/`).
  Both also have ordinary top-level `sub-*` folders (149 and 30), so the layout
  is mixed. In `ds008867`, all 120 files in the wrapper's subject folders have a
  top-level file with the same path and size, which looks like a duplicate
  copy. In `ds004584`, all 224 have a top-level file with the same path, but
  none of the 32 `.set` or 32 `.fdt` recording files match in size (the
  wrapper's are 81 to 83% of the top-level size on average), while the sidecar
  files are very close in size (127 of 160 identical). These 62 recordings are
  not stored per subject, so they are counted and reported.
- A dataset's file count never equals OpenNeuro's summary count (0 of 473
  non-empty listings). Excluding `derivatives`, `sourcedata`, `code` and
  dotfiles, 392 of 473 (83%) are within 5 files of the summary, which suggests
  the summary mostly counts the raw dataset. About 80 datasets still differ by
  more than 5, and the reason is unknown.

**About the data source**

- 42 of 468 file-list requests (9%) failed on the first pass with a
  server-side error, all within the first 175 requests. All 42 succeeded on a
  rerun, so the sync now retries twice before it skips a dataset.
- The 7 datasets that fail in the dataset listing failed the same way in both
  full fetches, so they look persistent, unlike the file-list failures.

## Architecture

```
OpenNeuro GraphQL API
   |
   |-- dataset listing (paginated) --> validate + EEG filter --> datasets, dataset_versions
   |
   '-- file listing per dataset (retries) --> dataset_file_listings (JSONB)
                                                    |
                                        find_recordings (pure function)
                                                    v
                                                recordings

Check runner --> check_results (status, severity, evidence, rule_version)
   reads dataset_versions        (metadata and cross-dataset checks)
   reads dataset_file_listings   (file-tree checks)
```

- **Schema** is managed by Flyway migrations in `db/migrations`, owned by no
  single service.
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
python run_ingestion.py        # dataset metadata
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

- [x] Ingestion from OpenNeuro (draft versions)
- [x] Structural checks: `placeholder_metadata`, `empty_tasks`
- [x] Cross-dataset duplicate-candidate check
- [x] File listings and EEG recordings for every stored dataset version
- [x] File-tree checks: `empty_file_listing`, `recordings_outside_subject_folders`
- [x] Dagster assets, jobs, and weekly schedules
- [ ] More file-tree checks (candidates: incomplete BrainVision sets, missing
      required root files)
- [ ] Signal-level checks (MNE)
- [ ] API and UI

## Known limitations

- Datasets that OpenNeuro's API fails to return are skipped and reported, not
  ingested (7 in the latest run), so the results exclude them
- All datasets are versioned as `draft`, and file listings are fetched once and
  never refreshed, so later changes to a dataset are not detected
- Duplicate detection is a heuristic. The 1% size tolerance was chosen on the
  first 50 datasets. All 7 flagged pairs were confirmed by hand, but that
  measures only the pairs it flags, and the check only looks at pairs the
  name-and-size heuristic already flagged, so a renamed copy is not found
- An empty file listing is stored as valid and flagged by a check, and the sync
  does not retry it
- The 62 recordings outside a top-level subject folder are not stored in the
  `recordings` table, so per-recording checks would not see them
- The run entrypoints and Dagster definitions have no automated tests, and
  there is no CI, so the suite is run by hand before merging
- Schedules only fire while Dagster is running, and the three schedules do not
  enforce order

See [docs/decisions.md](docs/decisions.md) for design decisions and rejected
alternatives.