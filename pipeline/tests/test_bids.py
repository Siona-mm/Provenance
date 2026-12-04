from src.provenance_pipeline.bids import find_recordings, find_wrapper_folders

def f(name: str, directory: bool = False) -> dict:
    return {"filename": name, "size": 100, "annexed": True, "directory": directory}


def test_recording_with_session_is_parsed():
    result = find_recordings([f("sub-LTP440/ses-1/eeg/sub-LTP440_ses-1_task-VFFR_eeg.bdf")])

    assert len(result) == 1
    assert result[0].file_path == "sub-LTP440/ses-1/eeg/sub-LTP440_ses-1_task-VFFR_eeg.bdf"
    assert result[0].subject_label == "sub-LTP440"
    assert result[0].session_label == "ses-1"
    assert result[0].extension == "bdf"


def test_recording_without_session_has_no_session_label():
    result = find_recordings([f("sub-01/eeg/sub-01_task-rest_eeg.edf")])

    assert result[0].subject_label == "sub-01"
    assert result[0].session_label is None


def test_root_files_are_not_recordings():
    result = find_recordings([f("README"), f("CHANGES"), f("dataset_description.json")])
    assert result == []


def test_sidecars_are_not_recordings():
    result = find_recordings([
        f("sub-01/eeg/sub-01_task-rest_eeg.json"),
        f("sub-01/eeg/sub-01_task-rest_channels.tsv"),
        f("sub-01/eeg/sub-01_task-rest_events.tsv"),
    ])
    assert result == []


def test_brainvision_header_counts_but_companions_do_not():
    result = find_recordings([
        f("sub-01/eeg/sub-01_task-rest_eeg.vhdr"),
        f("sub-01/eeg/sub-01_task-rest_eeg.vmrk"),
        f("sub-01/eeg/sub-01_task-rest_eeg.eeg"),
    ])
    assert [r.extension for r in result] == ["vhdr"]


def test_eeglab_header_counts_but_fdt_does_not():
    result = find_recordings([
        f("sub-01/eeg/sub-01_task-rest_eeg.set"),
        f("sub-01/eeg/sub-01_task-rest_eeg.fdt"),
    ])
    assert [r.extension for r in result] == ["set"]


def test_derivatives_are_excluded():
    result = find_recordings([f("derivatives/pipeline/sub-01/eeg/sub-01_task-rest_eeg.set")])
    assert result == []


def test_non_eeg_data_is_ignored():
    result = find_recordings([f("sub-01/anat/sub-01_T1w.nii.gz")])
    assert result == []


def test_eeg_file_outside_a_subject_folder_has_no_subject():
    result = find_recordings([f("stray/task-rest_eeg.edf")])

    assert len(result) == 1
    assert result[0].subject_label is None


def test_directory_entries_are_ignored():
    result = find_recordings([f("sub-01/eeg/sub-01_task-rest_eeg.edf", directory=True)])
    assert result == []


def test_derivatives_below_a_wrapper_folder_are_excluded():
    result = find_recordings([
        f("openneuro_upload/derivatives/eeglab/sub-01/eeg/sub-01_task-soundscape_eeg.set")
    ])
    assert result == []


def test_sourcedata_and_code_are_excluded_at_any_depth():
    result = find_recordings([
        f("wrapper/sourcedata/sub-01/eeg/sub-01_task-rest_eeg.edf"),
        f("wrapper/code/sub-01/eeg/sub-01_task-rest_eeg.edf"),
    ])
    assert result == []


def test_a_file_name_containing_an_ignored_word_is_not_excluded():
    # the folder names are compared as whole path segments, not as substrings
    result = find_recordings([f("sub-01/eeg/derivatives_task_eeg.edf")])
    assert len(result) == 1


def test_wrapper_folder_leaves_the_subject_empty():
    result = find_recordings([f("LTAE_Rest_BIDS/sub-001/eeg/sub-001_task-Rest_eeg.set")])

    assert len(result) == 1
    assert result[0].subject_label is None


def test_dataset_with_subjects_at_the_root_has_no_wrapper():
    files = [f("README"), f("sub-01/eeg/sub-01_task-rest_eeg.edf")]
    assert find_wrapper_folders(files) == {}


def test_subjects_inside_one_wrapper_folder_are_detected():
    files = [
        f("LTAE_Rest_BIDS/sub-001/eeg/sub-001_task-Rest_eeg.set"),
        f("LTAE_Rest_BIDS/sub-001/eeg/sub-001_task-Rest_eeg.json"),
        f("LTAE_Rest_BIDS/sub-002/eeg/sub-002_task-Rest_eeg.set"),
        f("LTAE_Rest_BIDS/dataset_description.json"),
    ]
    # the count is files inside sub-* folders below the wrapper
    assert find_wrapper_folders(files) == {"LTAE_Rest_BIDS": 3}


def test_derivatives_below_a_wrapper_do_not_count():
    files = [
        f("openneuro_upload/sub-01/eeg/sub-01_task-soundscape_eeg.edf"),
        f("openneuro_upload/derivatives/eeglab/sub-01/eeg/sub-01_task-soundscape_eeg.set"),
    ]
    assert find_wrapper_folders(files) == {"openneuro_upload": 1}


def test_a_wrapper_can_be_more_than_one_folder_deep():
    files = [f("a/b/sub-01/eeg/sub-01_task-rest_eeg.edf")]
    assert find_wrapper_folders(files) == {"a/b": 1}


def test_subjects_only_inside_derivatives_are_not_a_wrapper():
    files = [f("README"), f("derivatives/pipeline/sub-01/eeg/sub-01_task-rest_eeg.set")]
    assert find_wrapper_folders(files) == {}


def test_a_subject_folder_at_the_root_wins_over_a_nested_one():
    files = [
        f("sub-01/eeg/sub-01_task-rest_eeg.edf"),
        f("extra/sub-02/eeg/sub-02_task-rest_eeg.edf"),
    ]
    assert find_wrapper_folders(files) == {}


def test_a_root_file_named_like_a_subject_is_not_a_folder():
    assert find_wrapper_folders([f("sub-01_scans.tsv")]) == {}


def test_directory_entries_are_ignored_by_the_wrapper_check():
    assert find_wrapper_folders([f("wrap/sub-01/eeg/x_eeg.set", directory=True)]) == {}


def test_empty_listing_has_no_wrapper():
    assert find_wrapper_folders([]) == {}