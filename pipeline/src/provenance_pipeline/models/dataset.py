from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class OpenNeuroDatasetSummary(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    modalities: list[str] = []
    total_files: Optional[int] = Field(default=None, alias="totalFiles")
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
    snapshot_tag: Optional[str] = None
    snapshot_created: Optional[str] = None

    def is_eeg(self) -> bool:
        if not self.summary:
            return False
        return "EEG" in [m.upper() for m in self.summary.modalities]