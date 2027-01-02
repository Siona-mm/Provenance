import re
from collections.abc import Iterable
from dataclasses import dataclass

RECORDING_EXTENSIONS = {"edf", "bdf", "set", "vhdr"}
# the files that hold the samples: .vhdr is only a header for a .eeg file
SIGNAL_EXTENSIONS = {"edf", "bdf", "set", "eeg", "fdt"}
# a BrainVision recording is one file of each: header, markers and samples
BRAINVISION_EXTENSIONS = {"vhdr", "vmrk", "eeg"}
# these hold derived or source data, so anything below them is not a raw recording
IGNORED_FOLDERS = {"derivatives", "sourcedata", "code"}
# BIDS labels are letters, digits and +
TASK_ENTITY = re.compile(r"(?:^|_)task-([A-Za-z0-9+]+)")


@dataclass
class Recording:
    file_path: str
    subject_label: str | None
    session_label: str | None
    extension: str


def find_recordings(files: list[dict]) -> list[Recording]:
    recordings = []
    for entry in files:
        if entry.get("directory"):
            continue
        entry_filename = entry.get("filename") or ""
        parts = entry_filename.split("/")
        if any(part in IGNORED_FOLDERS for part in parts[:-1]):
            continue

        name = parts[-1]
        # hidden files are not data: macOS leaves "._" copies beside the real ones
        if name.startswith(".") or "." not in name:
            continue
        stem, extension = name.rsplit(".", 1)

        if stem.endswith("_eeg") and extension in RECORDING_EXTENSIONS:
            subject_label = parts[0] if parts[0].startswith("sub-") else None
            session_label = parts[1] if len(parts) > 1 and parts[1].startswith("ses-") else None
            recordings.append(Recording(
                file_path=entry_filename,
                subject_label=subject_label,
                session_label=session_label,
                extension=extension,
            ))

    return recordings


def find_task_labels(files: list[dict]) -> list[str]:
    """Distinct task labels in file names, ignoring derivatives, sourcedata and code."""
    labels = set()
    for entry in files:
        parts = (entry.get("filename") or "").split("/")
        if any(part in IGNORED_FOLDERS for part in parts[:-1]):
            continue
        match = TASK_ENTITY.search(parts[-1])
        if match:
            labels.add(match.group(1))
    return sorted(labels)


def find_signal_files(files: list[dict]) -> set[tuple[str, int]]:
    """
    (path, size) of every raw EEG data file, ignoring derivatives, sourcedata and code.
    A .set with a .fdt beside it is skipped: the .fdt holds the samples, and the
    .set changes whenever events or channel info are edited.
    """
    sizes = {
        entry["filename"]: entry["size"]
        for entry in files
        if entry.get("filename") and not entry.get("directory")
    }
    signal_files = set()
    for path, size in sizes.items():
        *folders, name = path.split("/")
        if any(folder in IGNORED_FOLDERS for folder in folders):
            continue
        stem, _, extension = name.rpartition(".")
        if not stem.endswith("_eeg") or extension not in SIGNAL_EXTENSIONS:
            continue
        if extension == "set" and path[: -len("set")] + "fdt" in sizes:
            continue
        if size:    # a missing or zero size can't show that two files match
            signal_files.add((path, size))
    return signal_files


def count_raw_files(files: list[dict]) -> int:
    """Files outside derivatives, sourcedata and code, which is roughly what OpenNeuro counts."""
    return sum(
        not any(folder in IGNORED_FOLDERS for folder in entry["filename"].split("/")[:-1])
        for entry in files
    )


def find_incomplete_brainvision(files: list[dict]) -> dict[str, list[str]]:
    """
    Raw BrainVision recordings that lack a file: path without extension -> missing
    extensions. Hidden files are ignored, because macOS leaves "._" copies behind.
    """
    found: dict[str, set[str]] = {}
    for entry in files:
        path = entry.get("filename") or ""
        *folders, name = path.split("/")
        if entry.get("directory") or name.startswith("."):
            continue
        if any(folder in IGNORED_FOLDERS for folder in folders):
            continue
        stem, _, extension = path.rpartition(".")
        if stem.endswith("_eeg") and extension in BRAINVISION_EXTENSIONS:
            found.setdefault(stem, set()).add(extension)
    return {
        stem: sorted(BRAINVISION_EXTENSIONS - extensions)
        for stem, extensions in sorted(found.items())
        if extensions != BRAINVISION_EXTENSIONS
    }


def find_sidecars(recordings: Iterable[str], files: Iterable[str]) -> dict[str, list[str]]:
    """
    recording path -> the _eeg.json files that describe it, most general first, so a
    later one overrides an earlier one. BIDS lets a sidecar sit in any folder above the
    recording, and it applies when the recording's name has all the parts of its name.
    """
    by_folder: dict[str, list[tuple[set[str], str]]] = {}
    for path in files:
        folder, _, name = path.rpartition("/")
        if name.endswith("_eeg.json") and not name.startswith("."):
            by_folder.setdefault(folder, []).append((set(name.split("_")[:-1]), path))

    found = {}
    for recording in recordings:
        *folders, name = recording.split("/")
        entities = set(name.split("_")[:-1])
        found[recording] = [
            path
            for depth in range(len(folders) + 1)
            for parts, path in sorted(
                by_folder.get("/".join(folders[:depth]), []),
                key=lambda sidecar: (len(sidecar[0]), sidecar[1]),
            )
            if parts <= entities
        ]
    return found
