from datetime import datetime, timezone
import pytest
from pydantic import ValidationError

from src.provenance_pipeline.models.dataset import RawDatasetRecord


def test_is_eeg_true_when_eeg_in_modalities():
    record = RawDatasetRecord(
        external_id="ds002718",
        name="Test dataset",
        summary={"modalities": ["EEG"], "total_files": 50},
        fetched_at=datetime.now(timezone.utc),
    )
    assert record.is_eeg() is True


def test_is_eeg_false_when_no_summary():
    record = RawDatasetRecord(
        external_id="ds002718",
        fetched_at=datetime.now(timezone.utc),
    )
    assert record.is_eeg() is False


def test_is_eeg_false_when_modality_is_not_eeg():
    record = RawDatasetRecord(
        external_id="ds002718",
        summary={"modalities": ["MRI"]},
        fetched_at=datetime.now(timezone.utc),
    )
    assert record.is_eeg() is False


def test_missing_external_id_raises_validation_error():
    with pytest.raises(ValidationError):
        RawDatasetRecord(
            name="Missing the ID field",
            fetched_at=datetime.now(timezone.utc),
        )


def test_summary_reads_camelcase_total_files_from_api():
    record = RawDatasetRecord(
        external_id="ds000001",
        summary={"modalities": ["EEG"], "totalFiles": 10},
        fetched_at=datetime.now(timezone.utc),
    )
    assert record.summary.total_files == 10