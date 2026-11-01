import re

from src.provenance_pipeline.checks.base import Check, CheckOutcome

#ktu i boj the actual checks

PLACEHOLDER_PATTERN = re.compile(r"\b(todo|tbd|lorem ipsum)\b", re.IGNORECASE) #ideja qitu o qe ni fjale qe perman "todo" brenda, sbon mu kan flagged si emer i dbs

class PlaceholderMetadata(Check):
    name = "placeholder_metadata"
    rule_version = 1


    def run(self, metadata: dict) -> CheckOutcome:
        matches = []

        dataset_name = metadata.get("name") or ""
        if PLACEHOLDER_PATTERN.search(dataset_name):
            matches.append({"field": "name", "value": dataset_name})

        summary = metadata.get("summary") or {}
        for task in summary.get("tasks") or []:
            if PLACEHOLDER_PATTERN.search(task):
                matches.append({"field": "tasks", "value": task})

        if matches:
            return CheckOutcome("fail", {"matches": matches})
        return CheckOutcome("pass", {})

class EmptyTasks(Check):
    name = "empty_tasks"
    rule_version = 1

    def run(self, metadata: dict) -> CheckOutcome:
        summary = metadata.get("summary") or {}
        tasks = summary.get("tasks") or []
        if not tasks:
            return CheckOutcome("fail", {"tasks": tasks})
        return CheckOutcome("pass", {})