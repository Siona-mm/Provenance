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

Sample: all EEG datasets in OpenNeuro's listing as of [date of run], 471
ingested. 1 more dataset could not be retrieved from the API and was
excluded.

- 1 dataset still has template placeholder text in its name and a task label
- 9 datasets document no tasks at all
- 7 pairs of datasets were flagged as candidate duplicates by the
  cross-dataset check. Each pair has a matching normalized name, matching
  task metadata, and sizes within [max gap]% of each other.

| Pair | Size gap | Manual review |
|---|---|---|
| ds002791 / ds003420 | 0.005% | Different versions of the same dataset |
| ds002833 / ds003421 | 0.468% | Different versions of the same dataset |
| ds005872 / ds007338 | 0.006% | Identical datasets |
| ds007314 / ds007315 | 0.000% | Identical datasets |
| ds007666 / ds007667 | 0.000% | Identical datasets |
| ds007823 / ds008082 | 0.000% | Identical datasets |
| ds007895 / ds007949 | 0.000% | Identical datasets |

5 of 7 flagged pairs were confirmed as the same dataset on manual review.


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

- Datasets that OpenNeuro's API fails to return are skipped and reported, not
  ingested (1 in the latest run), so the results exclude them
- All datasets are versioned as `draft`; real snapshot tags are not tracked yet
- Duplicate detection is a heuristic. The 1% size tolerance was chosen on the
  first 50 datasets and then applied to all 471. Precision is 7 of 7 on
  manual review, so it is an estimate from a small number of pairs
- Schedules only fire while Dagster is running, and the two schedules do not
  enforce order (checks run one hour after ingestion)


See [docs/decisions.md](docs/decisions.md) for design decisions and rejected
alternatives.
