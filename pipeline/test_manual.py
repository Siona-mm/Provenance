from datetime import datetime, timezone
from src.provenance_pipeline.models.dataset import RawDatasetRecord

record = RawDatasetRecord(
    external_id="ds002718",
    name="Test dataset",
    summary={"modalities": ["EEG"], "total_files": 50},
    fetched_at=datetime.now(timezone.utc),
)
print("is_eeg():", record.is_eeg())

try:
    RawDatasetRecord(name="Missing the ID field", fetched_at=datetime.now(timezone.utc))
except Exception as e:
    print("Validation correctly failed:")
    print(e)