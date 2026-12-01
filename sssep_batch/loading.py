"""Read the same BioSemi channel subset as FPVS Toolbox's active loader."""

from datetime import date
from pathlib import Path

import mne

from sssep_batch.config import REFERENCE_CHANNELS, SCALP_CHANNEL_COUNT, STIM_CHANNEL


def bdf_recording_date(bdf_path: str | Path) -> date:
    """Read the local acquisition date in the fixed BDF header."""
    with Path(bdf_path).open("rb") as recording:
        header = recording.read(256)
    if len(header) != 256:
        raise ValueError("The BDF header is incomplete.")
    if header[:8] != b"\xffBIOSEMI":
        raise ValueError("The file does not have a BioSemi BDF header.")
    text = header[168:176].decode("ascii")
    parts = text.split(".")
    if len(parts) != 3 or any(len(part) != 2 or not part.isdecimal() for part in parts):
        raise ValueError("Expected a BDF acquisition date in DD.MM.YY format.")
    day, month, short_year = map(int, parts)
    year = (1900 if short_year >= 85 else 2000) + short_year
    return date(year, month, day)


def load_bdf(bdf_path: str | Path) -> mne.io.BaseRaw:
    """Read first-N channels plus references and Status in original file order.

    FPVS uses a disk-backed preload; an in-memory preload here has the same
    float64 samples and avoids leaving temporary recording files behind.
    """
    header = mne.io.read_raw_bdf(
        str(bdf_path), preload=False, stim_channel=STIM_CHANNEL, verbose=False
    )
    try:
        names = list(header.ch_names)
    finally:
        header.close()
    wanted = {name.casefold() for name in names[:SCALP_CHANNEL_COUNT]}
    wanted.update(name.casefold() for name in (*REFERENCE_CHANNELS, STIM_CHANNEL))
    include = [name for name in names if name.casefold() in wanted]
    return mne.io.read_raw_bdf(
        str(bdf_path), preload=True, stim_channel=STIM_CHANNEL,
        include=include, verbose=False,
    )
