from pathlib import Path

from src.provenance_pipeline.checks.runner import (
    ALL_CHECKS,
    ALL_LISTING_CHECKS,
    default_cross_checks,
)

SEED = Path(__file__).resolve().parents[2] / "db" / "seed" / "checks_seed.sql"


def test_every_registered_check_has_a_seed_row():
    seed = SEED.read_text(encoding="utf-8")
    registered = [*ALL_CHECKS, *default_cross_checks(None), *ALL_LISTING_CHECKS]

    missing = [check.name for check in registered if f"('{check.name}'" not in seed]

    assert missing == []