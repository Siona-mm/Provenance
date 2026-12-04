from dataclasses import dataclass

RECORDING_EXTENSIONS = {"edf", "bdf", "set", "vhdr"}

IGNORED_FOLDERS = {"derivatives", "sourcedata", "code"}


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


def find_wrapper_folders(files: list[dict]) -> dict[str, int]:

    counts: dict[str, int] = {}
    for entry in files:
        if entry.get("directory"):
            continue
        folders = (entry.get("filename") or "").split("/")[:-1]
        if any(folder in IGNORED_FOLDERS for folder in folders):
            continue
        for index, folder in enumerate(folders):
            if folder.startswith("sub-"):
                if index == 0:
                    return {}
                wrapper = "/".join(folders[:index])
                counts[wrapper] = counts.get(wrapper, 0) + 1
                break
    return counts