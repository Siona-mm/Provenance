from dataclasses import dataclass, field

#here I define an interface for the checks

@dataclass
class CheckOutcome:
    status: str
    evidence: dict = field(default_factory=dict)


class Check:
    name: str
    rule_version: int

    def run(self, metadata: dict) -> CheckOutcome:
        raise NotImplementedError