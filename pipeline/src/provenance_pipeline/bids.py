import re
from dataclasses import dataclass

RECORDING_EXTENSIONS = {"edf", "bdf", "set", "vhdr"}
# these hold derived or source data, so anything below them is not a raw recording
IGNORED_FOLDERS = {"derivatives", "sourcedata", "code"}
TASK_ENTITY = re.compile(r"(?:^|_)task-([A-Za-z0-9]+)")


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
        if "." not in name:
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