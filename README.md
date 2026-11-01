# Provenance

A data-quality pipeline for open EEG research datasets. It ingests dataset
metadata from OpenNeuro, runs versioned quality checks, and stores every
result with its evidence so findings are queryable and reproducible.

## Why

Open datasets are inconsistently documented: placeholder text left in
metadata, undocumented tasks, near-identical datasets published under
different accession numbers. Researchers find these problems weeks into an
analysis. Provenance finds them up front.

## Findings so far (50 OpenNeuro EEG datasets)

- 1 dataset still has template placeholder text in its name and a task label
- 3 datasets document no tasks at all
- 2 pairs of datasets have near-identical names, sizes, and task metadata
  (candidates for duplication, pending manual review)
- 2 pairs of datasets might be identical. After running cross-cheks we see that the pairs of datasets with ids: "ds002791" and "ds003420", as well as "ds002833" and "ds003421" have exactly the same fields and values. Upon manual inspection, I was able to prove they are the same datasets, just different versions.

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

## Run it

```bash
docker compose up -d
flyway -configFiles=db/flyway.conf migrate
cd pipeline
cp .env.example .env
pip install -r requirements.txt
python run_ingestion.py
python run_checks.py
pytest tests/
```

Postgres runs on port 5544 locally, and JDBC URLs need `?sslmode=disable`.

## Status

- [x] Ingestion from OpenNeuro (draft versions)
- [x] Structural checks: `placeholder_metadata`, `empty_tasks`
- [x] Cross-dataset duplicate-candidate check
- [ ] Signal-level checks (MNE)
- [ ] Orchestration
- [ ] API and UI

## Known limitations

- All datasets are versioned as `draft`; real snapshot tags are not tracked yet
- Duplicate detection uses a heuristic tuned on a 50-dataset sample

See [docs/decisions.md](docs/decisions.md) for design decisions and rejected
alternatives.