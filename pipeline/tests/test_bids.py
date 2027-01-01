from src.provenance_pipeline.bids import (
    find_recordings,
    find_sidecars,
    find_signal_files,
    find_task_labels,
)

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


def test_hidden_files_are_not_recordings():
    folder = "sub-001/ses-001/eeg"
    name = "sub-001_ses-001_task-ExperienceSampling_run-001_eeg.vhdr"    # ds007216
    result = find_recordings([f(f"{folder}/._{name}"), f(f"{folder}/{name}")])

    assert [r.file_path for r in result] == [f"{folder}/{name}"]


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


def test_task_labels_are_read_from_file_names():
    files = [
        f("sub-01/eeg/sub-01_task-rest_eeg.edf"),
        f("sub-01/eeg/sub-01_task-memory_run-1_events.tsv"),
        f("README"),
    ]
    assert find_task_labels(files) == ["memory", "rest"]


def test_task_labels_ignore_derivatives_and_folder_names():
    files = [f("derivatives/x/sub-01_task-hidden_eeg.set"), f("task-folder/notes.txt")]
    assert find_task_labels(files) == []


def test_a_plus_is_part_of_a_task_label():
    assert find_task_labels([f("sub-01_task-faces+n+back_eeg.edf")]) == ["faces+n+back"]


def test_a_word_ending_in_task_is_not_a_task_label():
    assert find_task_labels([f("sub-01_multitask-x_eeg.edf")]) == []


def _sized(*entries):
    return [{"filename": name, "size": size} for name, size in entries]


def test_signal_files_use_the_data_file_and_not_its_header():
    files = _sized(
        ("sub-01/eeg/sub-01_task-rest_eeg.vhdr", 1),
        ("sub-01/eeg/sub-01_task-rest_eeg.eeg", 100),
        ("sub-02/eeg/sub-02_task-rest_eeg.set", 2),
        ("sub-02/eeg/sub-02_task-rest_eeg.fdt", 200),
        ("sub-03/eeg/sub-03_task-rest_eeg.set", 300),
        ("sub-04/eeg/sub-04_task-rest_eeg.edf", 400),
    )
    assert find_signal_files(files) == {
        ("sub-01/eeg/sub-01_task-rest_eeg.eeg", 100),
        ("sub-02/eeg/sub-02_task-rest_eeg.fdt", 200),
        ("sub-03/eeg/sub-03_task-rest_eeg.set", 300),
        ("sub-04/eeg/sub-04_task-rest_eeg.edf", 400),
    }


def test_signal_files_ignore_derivatives_other_files_and_missing_sizes():
    files = _sized(
        ("derivatives/x/sub-01/eeg/sub-01_task-rest_eeg.edf", 100),
        ("sub-01/eeg/sub-01_task-rest_eeg.json", 5),
        ("sub-01/eeg/sub-01_task-rest_events.tsv", 5),
        ("sub-01/eeg/sub-01_task-rest_eeg.edf", None),
        ("README", 1),
    )
    assert find_signal_files(files) == set()


def test_sidecars_are_found_in_every_folder_above_most_general_first():
    recording = "sub-01/eeg/sub-01_task-rest_run-1_eeg.edf"
    files = [
        "sub-01/eeg/sub-01_task-rest_run-1_eeg.json", "task-rest_eeg.json",
        "task-memory_eeg.json", "sub-02/eeg/sub-02_task-rest_eeg.json",
        "sub-01/eeg/sub-01_task-rest_run-2_eeg.json", "sub-01/eeg/._sub-01_eeg.json",
        "derivatives/task-rest_eeg.json",
    ]
    assert find_sidecars([recording], files) == {
        recording: ["task-rest_eeg.json", "sub-01/eeg/sub-01_task-rest_run-1_eeg.json"],
    }


def test_a_recording_without_a_sidecar_gets_an_empty_list():
    assert find_sidecars(["sub-01_eeg.edf"], ["README"]) == {"sub-01_eeg.edf": []}
