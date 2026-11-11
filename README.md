# Provenance

A data-quality pipeline for open EEG research datasets. It ingests dataset
metadata from OpenNeuro, runs versioned quality checks, and stores every
result with its evidence so findings are queryable and reproducible.

## Why

Open datasets are inconsistently documented: placeholder text left in
metadata, undocumented tasks, near-identical datasets published under
different accession numbers. Researchers find these problems weeks into an
analysis. Provenance finds them up front.

## Findings so far

Sample: the first 50 EEG datasets returned by OpenNeuro's listing
(ds001785 to ds003555). This is not a random sample of OpenNeuro.

- 1 dataset still has template placeholder text in its name and a task label
- 3 datasets document no tasks at all
- 2 pairs of datasets were flagged as candidate duplicates by the
  cross-dataset check (ds002791 / ds003420 and ds002833 / ds003421). Each
  pair has near-identical names, sizes (within 0.005% and 0.47%), and task
  metadata. Manual review of the OpenNeuro pages confirmed that both pairs
  are different versions of the same dataset
  ([what you compared, e.g. authors and descriptions]).

## Architecture

```
OpenNeuro GraphQL API
        |  extract (httpx, paginated)
        v
Pydantic validation + EEG filter      <- transform
        |
        v
PostgreSQL  <- load (idempotent upserts, raw metadata kept as JSONB)
        |
        v
Check runner -> check_results (status, severity, evidence, rule_version)
```

- **Schema** is managed by Flyway migrations in `db/migrations`, owned by no
  single service.
- **Checks** implement a small interface and are registered in the runner.
  Each result records the rule version that produced it.
- **Idempotent**: re-running ingestion or checks never creates duplicate rows.
- **Orchestration**: Dagster defines two assets (`eeg_datasets`,
  `check_results`), each with its own job and weekly schedule (Mondays
  06:00 and 07:00 UTC). Each run reports its counts as asset metadata.

## Run it

```bash
docker compose up -d
flyway -configFiles=db/flyway.conf migrate
cd pipeline
cp .env.example .env
pip install -r requirements.txt
```

Run the pipeline with scripts:

```bash
python run_ingestion.py
python run_checks.py
pytest tests/
```

Or through Dagster, which provides the UI, run history, and schedules:

```bash
dagster dev -f definitions.py   # then open http://localhost:3000
```

Postgres runs on port 5544 locally, and JDBC URLs need `?sslmode=disable`.

## Status

- [x] Ingestion from OpenNeuro (draft versions)
- [x] Structural checks: `placeholder_metadata`, `empty_tasks`
- [x] Cross-dataset duplicate-candidate check
- [x] Dagster assets, jobs, and weekly schedules
- [ ] Signal-level checks (MNE)
- [ ] API and UI

## Known limitations

- Ingestion is capped at 50 datasets, taken from the start of OpenNeuro's
  listing, so results describe that sample and not all EEG datasets
- Datasets that OpenNeuro’s API fails to return are skipped and reported,
  not ingested (7 of the listing in the latest full fetch).
- All datasets are versioned as `draft`; real snapshot tags are not tracked yet
- Duplicate detection uses a heuristic tuned on a 50-dataset sample. Both
  flagged pairs were confirmed on manual review, but two pairs is too few
  to estimate precision
- Schedules only fire while Dagster is running, and the two schedules do not
  enforce order (checks run one hour after ingestion)

See [docs/decisions.md](docs/decisions.md) for design decisions and rejected
alternatives.