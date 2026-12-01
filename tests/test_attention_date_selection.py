"""Use BDF acquisition dates for the optional GUI cutoff."""

from dataclasses import replace
from datetime import date
import os
from pathlib import Path

import pytest

from sssep_batch.analysis.protocol import default_analysis_protocol
from sssep_batch.batch import BatchValidationError, select_recording_dates
from sssep_batch.models import AttentionOptions


def _protocol(cutoff: date | None):
    return replace(default_analysis_protocol(), attention=AttentionOptions(25.47, 26.36, "C3", cutoff))


def _bdf_header(path: Path, day: bytes) -> Path:
    header = bytearray(b" " * 256)
    header[:8] = b"\xffBIOSEMI"
    header[168:176] = day
    path.write_bytes(header)
    return path


def test_date_cutoff_is_exclusive_and_uses_header_not_modification_date(tmp_path):
    on_cutoff = _bdf_header(tmp_path / "on_cutoff.bdf", b"10.10.26")
    newer = _bdf_header(tmp_path / "newer.bdf", b"11.10.26")
    os.utime(newer, (0, 0))

    selected, audit = select_recording_dates([on_cutoff, newer], _protocol(date(2026, 10, 10)))

    assert selected == [newer]
    assert [row["included"] for row in audit] == [False, True]
    assert audit[1]["recording_date"] == date(2026, 10, 11)


def test_unreadable_assessment_dates_cannot_silently_change_cutoff_cohort(tmp_path):
    invalid = tmp_path / "incomplete.bdf"
    invalid.write_bytes(b"bad")

    selected, audit = select_recording_dates([invalid], _protocol(None))
    assert selected == [invalid]
    assert audit[0]["date_issue"]
    with pytest.raises(BatchValidationError, match="Cannot apply the date cutoff to incomplete.bdf"):
        select_recording_dates([invalid], _protocol(date(2026, 10, 10)))
