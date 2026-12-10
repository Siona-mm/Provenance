def compare_listings(a: list[dict], b: list[dict]) -> dict:
    """
    How much two file listings share. Counts every file, with no folder
    exclusions, so the numbers reproduce the one-off comparison in the README.
    """
    sizes_b = {entry["filename"]: entry["size"] for entry in b}
    same_path = 0
    same_path_and_size = 0
    for entry in a:
        if entry["filename"] in sizes_b:
            same_path += 1
            if sizes_b[entry["filename"]] == entry["size"]:
                same_path_and_size += 1
    return {
        "files_a": len(a),
        "files_b": len(b),
        "same_path": same_path,
        "same_path_and_size": same_path_and_size,
    }