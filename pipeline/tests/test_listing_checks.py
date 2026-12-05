from src.provenance_pipeline.checks.listing import (
    EmptyFileListing,
    RecordingsOutsideSubjectFolders,
)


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


def test_recordings_in_subject_folders_pass():
    listing = [_f("README"), _f("sub-01/eeg/sub-01_task-rest_eeg.edf")]
    assert RecordingsOutsideSubjectFolders().run(listing, {}).status == "pass"


def test_mixed_layout_fails_with_the_wrapper_in_the_evidence():
  
    listing = [
        _f("sub-01/eeg/sub-01_task-rest_eeg.edf"),
        _f("LTAE_Rest_BIDS/sub-001/eeg/sub-001_task-Rest_eeg.set"),
        _f("LTAE_Rest_BIDS/sub-002/eeg/sub-002_task-Rest_eeg.set"),
    ]

    outcome = RecordingsOutsideSubjectFolders().run(listing, {})

    assert outcome.status == "fail"
    assert outcome.evidence["recordings"] == 2
    assert outcome.evidence["top_level_folders"] == {"LTAE_Rest_BIDS": 2}
    assert outcome.evidence["examples"] == [
        "LTAE_Rest_BIDS/sub-001/eeg/sub-001_task-Rest_eeg.set",
        "LTAE_Rest_BIDS/sub-002/eeg/sub-002_task-Rest_eeg.set",
    ]


def test_recording_at_the_root_is_reported_as_root():
    outcome = RecordingsOutsideSubjectFolders().run([_f("stray_eeg.edf")], {})

    assert outcome.status == "fail"
    assert outcome.evidence["top_level_folders"] == {"(root)": 1}


def test_recordings_under_derivatives_are_not_counted():
    listing = [_f("derivatives/pipeline/sub-01/eeg/sub-01_task-rest_eeg.set")]
    assert RecordingsOutsideSubjectFolders().run(listing, {}).status == "pass"


def test_a_wrapper_with_no_recordings_passes():
    listing = [_f("extras/sub-01/eeg/sub-01_task-rest_eeg.json"), _f("extras/notes.txt")]
    assert RecordingsOutsideSubjectFolders().run(listing, {}).status == "pass"


def test_empty_listing_passes_the_outside_folders_check():
  
    assert RecordingsOutsideSubjectFolders().run([], {}).status == "pass"


def test_evidence_is_capped():
    listing = [_f(f"wrap{i:02d}/sub-01/eeg/sub-01_task-rest_eeg.edf") for i in range(15)]

    outcome = RecordingsOutsideSubjectFolders().run(listing, {})

    assert outcome.evidence["recordings"] == 15
    assert len(outcome.evidence["top_level_folders"]) == 10
    assert len(outcome.evidence["examples"]) == 3