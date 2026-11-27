from src.provenance_pipeline.checks.listing import EmptyFileListing


def test_empty_listing_fails_and_reports_the_summary_count():
    outcome = EmptyFileListing().run([], {"summary": {"total_files": 158}})

    assert outcome.status == "fail"
    assert outcome.evidence["summary_total_files"] == 158


def test_empty_listing_fails_even_without_a_summary():
    outcome = EmptyFileListing().run([], {"summary": None})

    assert outcome.status == "fail"
    assert outcome.evidence["summary_total_files"] is None


def test_listing_with_files_passes():
    listing = [{"filename": "README", "size": 1, "annexed": False}]
    assert EmptyFileListing().run(listing, {}).status == "pass"