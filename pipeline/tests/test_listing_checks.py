import pytest

from src.provenance_pipeline.checks.listing import (
    EmptyFileListing,
    IncompleteBrainVision,
    MissingRootFiles,
    NoRawRecordings,
    RecordingsOutsideSubjectFolders,
    TasksFromListing,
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


def test_task_labels_in_file_names_pass_even_when_the_summary_has_none():
    listing = [_f("sub-01/eeg/sub-01_task-rest_eeg.edf")]

    outcome = TasksFromListing().run(listing, {"summary": None})

    assert outcome.status == "pass"
    assert outcome.evidence["listing_tasks"] == ["rest"]
    assert outcome.evidence["summary_present"] is False


def test_no_task_labels_in_the_files_fails_and_reports_the_summary_tasks():
    listing = [_f("README"), _f("sub-01/eeg/sub-01_eeg.edf")]

    outcome = TasksFromListing().run(listing, {"summary": {"tasks": ["rest"]}})

    assert outcome.status == "fail"
    assert outcome.evidence["summary_tasks"] == ["rest"]


def test_empty_listing_is_left_to_empty_file_listing():
    assert TasksFromListing().run([], {}).status == "pass"


# --- no_raw_recordings ------------------------------------------------------


def test_a_version_with_a_raw_recording_passes():
    outcome = NoRawRecordings().run([_f("README"), _f("sub-01/eeg/sub-01_task-rest_eeg.edf")], {})

    assert outcome.status == "pass"
    assert outcome.evidence == {"recordings": 1}


def test_leftover_files_without_recordings_fail():
    # ds003816 1.0.2: the data files are gone and only these are left
    listing = [
        _f("CHANGES"), _f("dataset_description.json"), _f(".gitattributes"), _f(".datalad/config"),
    ]
    outcome = NoRawRecordings().run(listing, {"summary": {"total_files": 1}})

    assert outcome.status == "fail"
    assert outcome.evidence == {
        "files": 4, "summary_total_files": 1, "listing_incomplete": False,
        "misnamed_eeg_files": 0, "misnamed_examples": [], "processed_eeg_files": 0,
    }


def test_only_processed_eeg_fails_and_is_counted():
    # ds003505 1.0.0
    listing = [
        _f("sub-01/anat/sub-01_T1w.nii.gz"),
        _f("derivatives/eeglab-v14.1.1/sub-01/sub-01_FACES_250HZ_prepd.set"),
        _f("derivatives/eeglab-v14.1.1/sub-01/sub-01_FACES_250HZ_prepd.fdt"),
    ]
    outcome = NoRawRecordings().run(listing, {})

    assert outcome.status == "fail"
    assert outcome.evidence["processed_eeg_files"] == 1
    assert outcome.evidence["misnamed_eeg_files"] == 0


def test_eeg_files_without_the_eeg_ending_fail_and_are_named():
    # ds005127 1.0.0; the .eeg data file belongs to the .vhdr and is not counted again
    stem = "sub-00078/ses-1/eeg/sub-00078_ses-1_task-sleep_run-20170308_0358"
    outcome = NoRawRecordings().run([_f(f"{stem}.vhdr"), _f(f"{stem}.eeg")], {})

    assert outcome.status == "fail"
    assert outcome.evidence["misnamed_eeg_files"] == 1
    assert outcome.evidence["misnamed_examples"] == [f"{stem}.vhdr"]


def test_misnamed_examples_are_capped():
    listing = [_f(f"sub-{i:02d}/eeg/sub-{i:02d}_rest.edf") for i in range(5)]
    outcome = NoRawRecordings().run(listing, {})

    assert outcome.evidence["misnamed_eeg_files"] == 5
    assert len(outcome.evidence["misnamed_examples"]) == 3


def test_empty_listing_is_not_reported_twice():
    assert NoRawRecordings().run([], {}).status == "pass"


def test_a_listing_shorter_than_the_summary_only_warns():
    # ds006110 1.2.2: the recordings exist, but OpenNeuro's listing leaves them out
    listing = [_f("README"), _f("sub-PC001/ses-01/sub-PC001_ses-01_scans.tsv")]
    outcome = NoRawRecordings().run(listing, {"summary": {"total_files": 6427}})

    assert outcome.status == "warning"
    assert outcome.evidence["listing_incomplete"] is True
    assert outcome.evidence["summary_total_files"] == 6427


# --- incomplete_brainvision ---------------------------------------------------


def _brainvision(stem: str, *extensions: str) -> list[dict]:
    return [_f(f"{stem}.{extension}") for extension in extensions]


SUB_01 = "sub-01/eeg/sub-01_task-rest_eeg"
SUB_02 = "sub-02/eeg/sub-02_task-rest_eeg"


def test_complete_brainvision_recordings_pass():
    listing = _brainvision(SUB_01, "vhdr", "vmrk", "eeg") + [_f("sub-02/eeg/sub-02_task-rest_eeg.edf")]
    assert IncompleteBrainVision().run(listing, {}).status == "pass"


@pytest.mark.parametrize("present, missing", [
    (("vhdr", "vmrk"), ["eeg"]),
    (("eeg", "vmrk"), ["vhdr"]),
    (("vmrk",), ["eeg", "vhdr"]),
])
def test_a_missing_signal_or_header_fails(present, missing):
    outcome = IncompleteBrainVision().run(_brainvision(SUB_01, *present), {})

    assert outcome.status == "fail"
    assert outcome.evidence == {
        "missing_signal_or_header": 1,
        "missing_markers_only": 0,
        "examples": [{"recording": SUB_01, "missing": missing}],
    }


def test_missing_markers_only_warn():
    outcome = IncompleteBrainVision().run(_brainvision(SUB_01, "vhdr", "eeg"), {})

    assert outcome.status == "warning"
    assert outcome.evidence["missing_markers_only"] == 1


def test_the_worst_case_decides_the_status_and_comes_first():
    listing = _brainvision(SUB_01, "vhdr", "eeg") + _brainvision(SUB_02, "vhdr", "vmrk")
    outcome = IncompleteBrainVision().run(listing, {})

    assert outcome.status == "fail"
    assert outcome.evidence["missing_signal_or_header"] == 1
    assert outcome.evidence["missing_markers_only"] == 1
    assert outcome.evidence["examples"][0]["recording"] == SUB_02


def test_hidden_and_derived_files_are_not_brainvision_recordings():
    listing = [
        _f("sub-021/eeg/._sub-021_task-rest_eeg.eeg"),     # as in ds007216
        _f("derivatives/clean/sub-01_task-rest_eeg.vhdr"),
    ]
    assert IncompleteBrainVision().run(listing, {}).status == "pass"


# --- missing_root_files -------------------------------------------------------

DESCRIPTION = _f("dataset_description.json")


@pytest.mark.parametrize("readme", ["README", "README.md", "README.rst", "README.txt"])
def test_a_description_and_any_bids_readme_pass(readme):
    assert MissingRootFiles().run([DESCRIPTION, _f(readme)], {}).status == "pass"


def test_a_missing_description_fails():
    outcome = MissingRootFiles().run([_f("README")], {})

    assert outcome.status == "fail"
    assert outcome.evidence == {"missing": ["dataset_description.json"]}


def test_a_missing_readme_only_warns():
    outcome = MissingRootFiles().run([DESCRIPTION], {})

    assert outcome.status == "warning"
    assert outcome.evidence == {"missing": ["README"]}


def test_root_files_inside_a_folder_do_not_count():
    listing = [
        _f("derivatives/fmriprep/dataset_description.json"), _f("code/README"),
    ]
    outcome = MissingRootFiles().run(listing, {})

    assert outcome.status == "fail"
    assert outcome.evidence == {"missing": ["dataset_description.json", "README"]}


def test_missing_root_files_leaves_an_empty_listing_to_the_other_check():
    assert MissingRootFiles().run([], {}).status == "pass"
