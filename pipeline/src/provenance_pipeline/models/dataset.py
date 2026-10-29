from datetime import datetime
from typing import Optional
from pydantic import BaseModel

class OpenNeuroDatasetSummary(BaseModel):
    modalities: list[str] = []
    total_files: Optional[int] = None
    tasks: list[str] = []
    size: Optional[int] = None

class OpenNeuroDatasetAnalytics(BaseModel):
    views: Optional[int] = None
    downloads: Optional[int] = None

class RawDatasetRecord(BaseModel):
    external_id: str
    name: Optional[str] = None
    summary: Optional[OpenNeuroDatasetSummary] = None
    analytics: Optional[OpenNeuroDatasetAnalytics] = None
    fetched_at: datetime

    def is_eeg(self) -> bool:
        if not self.summary:
            return False
        return "EEG" in [m.upper() for m in self.summary.modalities]
