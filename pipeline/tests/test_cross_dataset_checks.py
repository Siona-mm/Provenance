from src.provenance_pipeline.checks.cross_dataset import (
    find_candidate_duplicates,
    CandidateDuplicateDatasets,
    DuplicateFileOverlap,
    SharedRecordings,
)


def make_version(version_id, external_id, name, size, tasks):
    return {
        "id": version_id,
        "external_id": external_id,
        "version_label": "draft",
        "raw_metadata": {
            "external_id": external_id,
            "name": name,
            "summary": {"size": size, "tasks": tasks},
        },
    }


def test_near_identical_pair_is_flagged_on_both_sides():
    versions = [
        make_version(1, "ds003420", "Dataset 1", 50565140405, []),
        make_version(2, "ds002791", "DataSet1", 50562457222, []),
    ]
    result = find_candidate_duplicates(versions)
    assert result[1][0]["external_id"] == "ds002791"
    assert result[2][0]["external_id"] == "ds003420"


def test_same_name_but_very_different_size_is_not_flagged():
    versions = [
        make_version(1, "ds003478", "Rest", 11430503904, ["Rest"]),
        make_version(2, "ds003490", "Rest", 6276604033, ["Rest"]),
    ]
    assert find_candidate_duplicates(versions) == {}


def test_same_name_and_size_but_different_tasks_is_not_flagged():
    versions = [
        make_version(1, "ds000001", "Oddball", 1000000, ["auditory"]),
        make_version(2, "ds000002", "Oddball", 1000000, ["visual"]),
    ]
    assert find_candidate_duplicates(versions) == {}


def test_unique_dataset_is_not_flagged():
    versions = [
        make_version(1, "ds000001", "Face processing", 1000000, ["faces"]),
        make_version(2, "ds000002", "Meditation study", 1000000, ["meditation"]),
    ]
    assert find_candidate_duplicates(versions) == {}


def test_missing_size_does_not_crash_and_is_not_flagged():
    versions = [
        make_version(1, "ds000001", "Same name", None, ["rest"]),
        make_version(2, "ds000002", "Same name", None, ["rest"]),
    ]
    assert find_candidate_duplicates(versions) == {}


def test_wrapper_returns_one_outcome_per_version():
    versions = [
        make_version(1, "ds003420", "Dataset 1", 50565140405, []),
        make_version(2, "ds002791", "DataSet1", 50562457222, []),
        make_version(3, "ds000003", "Unrelated", 1000, ["rest"]),
    ]
    outcomes = CandidateDuplicateDatasets().run_all(versions)

    assert outcomes[1].status == "warning"
    assert outcomes[2].status == "warning"
    assert outcomes[3].status == "pass"
    assert outcomes[1].evidence["candidates"][0]["external_id"] == "ds002791"


# --- duplicate_file_overlap ---------------------------------------------


def _listing(*entries):
    return [{"filename": name, "size": size, "annexed": False} for name, size in entries]


PAIR = [
    make_version(1, "ds003420", "Dataset 1", 50565140405, []),
    make_version(2, "ds002791", "DataSet1", 50562457222, []),
    make_version(3, "ds000003", "Unrelated", 1000, ["rest"]),
]


def test_flagged_pair_gets_file_overlap_evidence_on_both_sides():
    listings = {
        1: _listing(("README", 1), ("sub-01/a.edf", 10), ("sub-01/b.json", 5), ("sub-02/c.edf", 7)),
        2: _listing(("README", 1), ("sub-01/a.edf", 10), ("sub-01/b.json", 6)),
    }

    outcomes = DuplicateFileOverlap(listings.get).run_all(PAIR)

    assert outcomes[1].status == outcomes[2].status == "warning"
    assert outcomes[1].evidence["candidates"] == [{
        "external_id": "ds002791", "compared": True,
        "files_this": 4, "files_other": 3, "same_path": 3, "same_path_and_size": 2,
    }]
    assert outcomes[2].evidence["candidates"] == [{
        "external_id": "ds003420", "compared": True,
        "files_this": 3, "files_other": 4, "same_path": 3, "same_path_and_size": 2,
    }]
    assert outcomes[3].status == "pass"


def test_unflagged_versions_pass_without_loading_any_listing():
    def loader_must_not_run(version_id):
        raise AssertionError("loaded a listing for an unflagged version")

    versions = [
        make_version(1, "ds000001", "Face", 1000000, ["faces"]),
        make_version(2, "ds000002", "Meditation", 1000000, ["meditation"]),
    ]

    outcomes = DuplicateFileOverlap(loader_must_not_run).run_all(versions)

    assert [o.status for o in outcomes.values()] == ["pass", "pass"]


def test_missing_listing_is_reported_as_not_compared():
    listings = {1: _listing(("README", 1))}     # version 2 has no stored listing

    outcomes = DuplicateFileOverlap(listings.get).run_all(PAIR)

    assert outcomes[1].status == "warning"
    assert outcomes[1].evidence["candidates"] == [{"external_id": "ds002791", "compared": False}]


# --- shared_recordings ----------------------------------------------------


def _recordings(*sizes):
    return _listing(*(
        (f"sub-{i:02d}/eeg/sub-{i:02d}_task-rest_eeg.edf", size)
        for i, size in enumerate(sizes, start=1)
    ))


def _run_shared(listings):
    """Every dataset gets its own name, so nothing here can match by name."""
    versions = [
        make_version(i, f"ds{i:06d}", f"Study {i}", 1000 * i, []) for i in listings
    ]
    return SharedRecordings(listings.get).run_all(versions)


def test_same_recordings_under_different_names_are_grouped():
    outcomes = _run_shared({
        1: _recordings(10, 20, 30),
        2: _recordings(10, 20, 30),
        3: _recordings(11, 21, 31),
    })

    assert [outcomes[i].status for i in (1, 2, 3)] == ["warning", "warning", "pass"]
    assert outcomes[1].evidence == {
        "compared": True,
        "recordings": 3,
        "group": ["ds000001", "ds000002"],
        "matches": [{
            "external_id": "ds000002", "shared": 3,
            "recordings_other": 3, "share_of_larger": 1.0,
        }],
    }


def test_three_copies_form_one_group_even_if_one_recording_changed():
    outcomes = _run_shared({
        1: _recordings(10, 20, 30, 40),
        2: _recordings(10, 20, 30, 40),
        3: _recordings(10, 20, 30, 99),
    })

    group = ["ds000001", "ds000002", "ds000003"]
    assert all(outcomes[i].evidence["group"] == group for i in (1, 2, 3))


def test_datasets_linked_only_through_a_third_share_its_group():
    # 1 and 3 share nothing directly
    outcomes = _run_shared({
        1: _recordings(10, 20, 31, 41),
        2: _recordings(10, 20, 30, 40),
        3: _recordings(11, 21, 30, 40),
    })

    assert outcomes[1].evidence["group"] == ["ds000001", "ds000002", "ds000003"]
    assert [m["external_id"] for m in outcomes[1].evidence["matches"]] == ["ds000002"]


def test_one_recording_taken_from_a_big_study_is_a_partial_overlap():
    outcomes = _run_shared({
        1: _recordings(*range(10, 27)),
        2: _recordings(10),
        3: _recordings(10),
    })

    assert outcomes[1].status == "pass"
    assert "group" not in outcomes[1].evidence
    assert [m["external_id"] for m in outcomes[1].evidence["partial_overlaps"]] == [
        "ds000002", "ds000003",
    ]
    # the two copies are still grouped, without pulling the big study in
    assert outcomes[2].evidence["group"] == ["ds000002", "ds000003"]


def test_same_paths_with_different_sizes_do_not_match():
    outcomes = _run_shared({1: _recordings(10, 20), 2: _recordings(11, 21)})

    assert outcomes[1].status == outcomes[2].status == "pass"
    assert outcomes[1].evidence == {"compared": True, "recordings": 2}


def test_edited_set_files_still_match_through_their_data_files():
    def listing(set_size):
        return _listing(
            ("sub-01/eeg/sub-01_task-pvt_eeg.set", set_size),
            ("sub-01/eeg/sub-01_task-pvt_eeg.fdt", 500),
        )

    outcomes = _run_shared({1: listing(40), 2: listing(60)})

    assert outcomes[1].status == "warning"


def test_datasets_that_cannot_be_compared_say_why():
    outcomes = _run_shared({1: None, 2: _listing(("README", 1)), 3: _listing(("README", 1))})

    assert outcomes[1].status == outcomes[2].status == "pass"
    assert outcomes[1].evidence == {"compared": False, "reason": "no stored listing"}
    assert outcomes[2].evidence == {"compared": False, "reason": "no raw EEG files"}
