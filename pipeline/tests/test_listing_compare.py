from src.provenance_pipeline.listing_compare import compare_listings


def f(name, size):
    return {"filename": name, "size": size, "annexed": False}


def test_identical_listings_match_completely():
    a = [f("README", 1), f("sub-01/x.edf", 10)]
    assert compare_listings(a, list(a)) == {
        "files_a": 2, "files_b": 2, "same_path": 2, "same_path_and_size": 2,
    }


def test_same_path_with_a_different_size_is_counted_separately():
    a = [f("README", 1), f("sub-01/x.edf", 10)]
    b = [f("README", 1), f("sub-01/x.edf", 11), f("sub-02/y.edf", 5)]
    assert compare_listings(a, b) == {
        "files_a": 2, "files_b": 3, "same_path": 2, "same_path_and_size": 1,
    }


def test_disjoint_listings_have_no_overlap():
    assert compare_listings([f("a", 1)], [f("b", 1)]) == {
        "files_a": 1, "files_b": 1, "same_path": 0, "same_path_and_size": 0,
    }


def test_empty_listing_has_no_overlap():
    assert compare_listings([], [f("a", 1)]) == {
        "files_a": 0, "files_b": 1, "same_path": 0, "same_path_and_size": 0,
    }


def test_overlap_is_symmetric():
    a = [f("a", 1), f("b", 2)]
    b = [f("b", 2), f("c", 3), f("d", 4)]
    forward, backward = compare_listings(a, b), compare_listings(b, a)

    assert forward["same_path"] == backward["same_path"] == 1
    assert forward["same_path_and_size"] == backward["same_path_and_size"] == 1
    assert (forward["files_a"], forward["files_b"]) == (backward["files_b"], backward["files_a"])