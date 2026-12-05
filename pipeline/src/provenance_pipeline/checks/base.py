from dataclasses import dataclass, field


@dataclass
class CheckOutcome:
    status: str                                  
    evidence: dict = field(default_factory=dict) 


class Check:
    name: str            
    rule_version: int

    def run(self, metadata: dict) -> CheckOutcome:
        raise NotImplementedError


class CrossDatasetCheck:
    name: str
    rule_version: int

    def run_all(self, versions: list[dict]) -> dict[int, CheckOutcome]:
        """Takes every dataset version; returns one outcome per version id."""
        raise NotImplementedError


class ListingCheck:
    name: str
    rule_version: int

    def run(self, listing: list[dict], metadata: dict) -> CheckOutcome:
        """Takes one version's stored file listing and its metadata."""
        raise NotImplementedError