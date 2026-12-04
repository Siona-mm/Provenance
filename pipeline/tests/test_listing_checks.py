from src.provenance_pipeline.checks.listing import EmptyFileListing, NestedBidsRoot


def _f(name: str) -> dict:
    return {"filename": name, "size": 1, "annexed": False}


def test_empty_listing_fails_and_reports_the_summary_count():
    outcome = EmptyFileListing().run([], {"summary": {"total_files": 158}})

    assert outcome.status == "fail"
    assert outcome.evidence["summary_total_files"] == 158


def test_empty_listing_fails_even_without_a_summary():
    outcome = EmptyFileListing().run([], {"summary": None})

    assert outcome.status == "fail"
    assert outcome.evidence["summary_total_files"] is None


def test_listing_with_files_passes():
    assert EmptyFileListing().run([_f("README")], {}).status == "pass"


def test_nested_root_fails_with_the_wrapper_in_the_evidence():
    listing = [_f("openneuro_upload/sub-01/eeg/sub-01_task-soundscape_eeg.edf")]

    outcome = NestedBidsRoot().run(listing, {})

    assert outcome.status == "fail"
    assert outcome.evidence["wrapper_folders"] == {"openneuro_upload": 1}
    assert outcome.evidence["wrapper_count"] == 1


def test_normal_root_passes_the_nested_root_check():
    listing = [_f("README"), _f("sub-01/eeg/sub-01_task-rest_eeg.edf")]
    assert NestedBidsRoot().run(listing, {}).status == "pass"


def test_empty_listing_passes_the_nested_root_check():
    
    assert NestedBidsRoot().run([], {}).status == "pass"


def test_evidence_lists_at_most_ten_wrappers():
    listing = [_f(f"wrap{i:02d}/sub-01/eeg/sub-01_task-rest_eeg.edf") for i in range(15)]

    outcome = NestedBidsRoot().run(listing, {})

    assert outcome.evidence["wrapper_count"] == 15
    assert len(outcome.evidence["wrapper_folders"]) == 10