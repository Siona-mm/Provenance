from src.provenance_pipeline.checks.cross_dataset import (
    find_candidate_duplicates,
    CandidateDuplicateDatasets,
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