from src.provenance_pipeline.checks.structural import PlaceholderMetadata, EmptyTasks


def make_metadata(name="Resting state EEG", tasks=None):
    return {
        "external_id": "ds000001",
        "name": name,
        "summary": {"modalities": ["eeg"], "tasks": tasks or ["rest"]},
    }

def test_clean_metadata_passes():
    outcome = PlaceholderMetadata().run(make_metadata())
    assert outcome.status == "pass"


def test_todo_in_name_fails():
    outcome = PlaceholderMetadata().run(make_metadata(name="TODO: name of the dataset"))
    assert outcome.status == "fail"
    assert outcome.evidence["matches"][0]["field"] == "name"


def test_todo_in_tasks_fails():
    outcome = PlaceholderMetadata().run(make_metadata(tasks=["rest", "TODO: full task name for rest"]))
    assert outcome.status == "fail"
    assert outcome.evidence["matches"][0]["field"] == "tasks"


def test_missing_summary_and_name_does_not_crash():
    outcome = PlaceholderMetadata().run({"external_id": "ds000001", "name": None, "summary": None})
    assert outcome.status == "pass"

def test_word_containing_todo_is_not_flagged():
    outcome = PlaceholderMetadata().run(make_metadata(name="Photodocumentation EEG study"))
    assert outcome.status == "pass"



def test_empty_tasks_list_fails():
    metadata = {"external_id": "ds000001", "name": "x", "summary": {"tasks": []}}
    outcome = EmptyTasks().run(metadata)
    assert outcome.status == "fail"


def test_missing_tasks_key_fails():
    metadata = {"external_id": "ds000001", "name": "x", "summary": {"modalities": ["eeg"]}}
    outcome = EmptyTasks().run(metadata)
    assert outcome.status == "fail"


def test_missing_summary_fails_empty_tasks():
    metadata = {"external_id": "ds000001", "name": "x", "summary": None}
    outcome = EmptyTasks().run(metadata)
    assert outcome.status == "fail"


def test_documented_tasks_pass():
    metadata = {"external_id": "ds000001", "name": "x", "summary": {"tasks": ["rest"]}}
    outcome = EmptyTasks().run(metadata)
    assert outcome.status == "pass"