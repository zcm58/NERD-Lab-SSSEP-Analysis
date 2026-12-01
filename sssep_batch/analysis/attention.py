"""Capture exact-frequency cue spectra from the canonical preprocessed recording."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

import numpy as np

from sssep_batch.analysis.spectra import crop_epochs_for_fft
from sssep_batch.config import (
    FFT_CROP_END_SEC,
    FFT_CROP_START_SEC,
    INCLUDE_POST_STIMULUS,
    POST_EVENT_SEC_IF_INCLUDED,
    PRE_EVENT_SEC,
)
from sssep_batch.events.epochs import extract_epochs_for_code

if TYPE_CHECKING:
    from mne.io import BaseRaw
    from sssep_batch.models import AnalysisProtocol, AttentionOptions

LEFT_CENTRAL = ("C1", "C3", "C5", "CP1", "CP3", "CP5")
RIGHT_CENTRAL = ("C2", "C4", "C6", "CP2", "CP4", "CP6")
VERTEX = ("FCz", "Cz", "CPz")
LOCAL_C3 = ("C1", "C5", "FC3", "CP3")
FAMILIES = {
    1: ((11, 12), ("Left hand", "Right hand"), ("Right central", "Left central"), (RIGHT_CENTRAL, LEFT_CENTRAL)),
    2: ((21, 22), ("Right hand", "Right ankle"), ("Left central", "Vertex"), (LEFT_CENTRAL, VERTEX)),
}
CLOSE_OFFSETS = (-0.6, -0.4, 0.4, 0.6)
WIDE_OFFSETS = (-2.4, -2.2, -2.0, -1.8, -1.6, -1.4, 1.4, 1.6, 1.8, 2.0, 2.2, 2.4)
METHODS = ("single_trial", "cue_locked")


@dataclass(frozen=True, slots=True)
class AttentionBands:
    targets: tuple[float, ...]
    exact_hz: tuple[float, ...]
    focus_hz: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class CueSpectra:
    # Each exact array is cue × channel × frequency.
    exact: dict[str, np.ndarray]
    # Each focus array is cue × frequency keyed by (window, sensor, method).
    focus: dict[tuple[str, str, str], np.ndarray]


@dataclass(frozen=True, slots=True)
class PairedCueCapture:
    family: int
    available_counts: tuple[int, int]
    selected_counts: tuple[int, int]
    trial_selection: str
    note: str
    reserved_onsets: tuple[int, ...] = ()
    before_ica: CueSpectra | None = None
    after_ica: CueSpectra | None = None


@dataclass(frozen=True, slots=True)
class AttentionParticipant:
    participant_id: str
    channel_names: tuple[str, ...]
    sampling_rate_hz: float
    analysis_window_sec: float
    bands: AttentionBands
    pairs: tuple[PairedCueCapture, ...]
    ica_status: str


def sidebands(center: float, offsets: tuple[float, ...]) -> tuple[float, ...]:
    return tuple(round(center + offset, 8) for offset in offsets)


def attention_bands(options: AttentionOptions) -> AttentionBands:
    targets = tuple(float(value) for value in (options.primary_hz, options.secondary_hz) if value is not None)
    exact = set(targets)
    for center in targets:
        exact.update(sidebands(center, CLOSE_OFFSETS + WIDE_OFFSETS))
    # A fine evaluation grid supports plotting without altering temporal resolution.
    lower = max(0.025, float(np.floor(min(exact))))
    upper = float(np.ceil(max(exact)))
    grid = set(np.round(np.arange(lower, upper + 0.0125, 0.025), 6))
    return AttentionBands(targets, tuple(sorted(exact)), tuple(sorted(grid | exact)))


@lru_cache(maxsize=8)
def _projection_weights(n_times: int, sfreq: float, frequencies: tuple[float, ...], window: str) -> np.ndarray:
    seconds = np.arange(n_times, dtype=np.float64) / sfreq
    angles = (2 * np.pi * np.asarray(frequencies)[:, None]) * seconds
    basis = np.stack((np.ones_like(angles), np.cos(angles), np.sin(angles)), axis=-1)
    weights = np.hanning(n_times) if window == "hann" else np.ones(n_times, dtype=np.float64)
    weighted_basis = basis * np.sqrt(weights)[None, :, None]
    inverse = np.linalg.pinv(weighted_basis)
    return np.ascontiguousarray(((inverse[:, 1] - 1j * inverse[:, 2]) * np.sqrt(weights)).T)


def project_attention_epochs(
    cropped_epochs: np.ndarray, sfreq: float, frequencies: tuple[float, ...], *, window: str = "rectangular",
) -> np.ndarray:
    """Estimate complex sinusoid coefficients in microvolts, with a fitted intercept."""
    x = np.asarray(cropped_epochs, dtype=np.float64)
    if x.ndim != 3 or x.shape[-1] < (5 if window == "hann" else 3):
        raise ValueError("Attention projection needs a trials × channels × time array and sufficient samples.")
    if window not in {"rectangular", "hann"}:
        raise ValueError(f"Unknown spectral window {window!r}.")
    if not frequencies or not all(0 < hz < sfreq / 2 for hz in frequencies):
        raise ValueError("Attention targets and sidebands must lie strictly between 0 Hz and Nyquist.")
    if not np.isfinite(x).all():
        raise ValueError("Attention projection received nonfinite EEG samples.")
    # Two real matrix multiplies avoid a complex copy of all EEG samples.
    weights = _projection_weights(x.shape[-1], sfreq, frequencies, window)
    return (x @ weights.real + 1j * (x @ weights.imag)) * 1e6


def reserved_trial_selection(
    first: np.ndarray, second: np.ndarray, sfreq: float, *, recording_stop_sample: int,
) -> tuple[tuple[np.ndarray, np.ndarray], tuple[int, ...]] | None:
    """Select the prior four 32-second reservations from a complete 30+30 cue block."""
    if len(first) != 30 or len(second) != 30:
        return None
    samples = np.concatenate((first, second))
    labels = np.repeat((0, 1), 30)
    order = np.argsort(samples, kind="stable")
    samples, labels = samples[order], labels[order]
    if np.any(np.diff(samples) <= 0):
        return None
    full, crop, window = (round(value * sfreq) for value in (6, 1, 32))
    starts = []
    reserved = np.zeros(60, dtype=bool)
    for stratum, anchor in enumerate((4, 18, 33, 48)):
        low, high = stratum * 15 + 1, (stratum + 1) * 15 - 4
        choices = [
            j for j in range(low, high)
            if labels[j:j + 4].sum() == 2
            and samples[j + 3] + full <= samples[j] + window <= samples[j + 4] + crop
        ]
        if not choices:
            return None
        idx = min(choices, key=lambda j: (abs(j - anchor), j))
        starts.append(int(samples[idx]))
        reserved[idx:idx + 4] = True
    if starts[-1] + window > recording_stop_sample or any(
        b < a + window for a, b in zip(starts, starts[1:])
    ):
        return None
    overlaps = np.zeros(60, dtype=bool)
    for start in starts:
        overlaps |= (samples + crop < start + window) & (samples + full > start)
    if not np.array_equal(overlaps, reserved):
        return None
    keep = np.empty(60, dtype=bool)
    keep[order] = ~reserved
    return (np.flatnonzero(keep[:30]), np.flatnonzero(keep[30:])), tuple(starts)


def _complete_onsets(raw: BaseRaw, events: np.ndarray, code: int, window_sec: float) -> np.ndarray:
    sfreq = float(raw.info["sfreq"])
    found = events[events[:, 2] == code, 0]
    start = found - raw.first_samp - round(PRE_EVENT_SEC * sfreq)
    return found[(start >= 0) & (start + round(window_sec * sfreq) <= raw.n_times)]


def _balanced_positions(counts: tuple[int, int]) -> tuple[np.ndarray, np.ndarray]:
    retained = min(counts)
    return tuple(((np.arange(retained) + 0.5) * count / retained).astype(int) for count in counts)


def _cue_reductions(projections: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return np.mean(np.abs(projections), axis=0), np.abs(np.mean(projections, axis=0))


def _branch_spectra(
    raw: BaseRaw,
    events: np.ndarray,
    codes: tuple[int, int],
    channels: tuple[str, ...],
    window_sec: float,
    selected: tuple[np.ndarray, np.ndarray],
    bands: AttentionBands,
    focus_channel: str,
) -> CueSpectra:
    sfreq = float(raw.info["sfreq"])
    all_exact = {method: [] for method in METHODS}
    all_focus: dict[tuple[str, str, str], list[np.ndarray]] = {}
    for code, picks in zip(codes, selected, strict=True):
        epoch_set = extract_epochs_for_code(raw, events, code, list(channels), window_sec)
        cropped = crop_epochs_for_fft(epoch_set.epochs, sfreq)[picks]
        exact = project_attention_epochs(cropped, sfreq, bands.exact_hz)
        for method, spectrum in zip(METHODS, _cue_reductions(exact), strict=True):
            all_exact[method].append(spectrum)
        if focus_channel not in channels:
            continue
        focus_index = channels.index(focus_channel)
        focus = cropped[:, focus_index:focus_index + 1]
        focus_signals = {focus_channel: focus}
        if focus_channel == "C3" and set(LOCAL_C3).issubset(channels):
            neighbors = [channels.index(channel) for channel in LOCAL_C3]
            focus_signals["C3 local"] = focus - cropped[:, neighbors].mean(axis=1, keepdims=True)
        for sensor, samples in focus_signals.items():
            for window in ("rectangular", "hann"):
                values = project_attention_epochs(samples, sfreq, bands.focus_hz, window=window)
                for method, spectrum in zip(METHODS, _cue_reductions(values), strict=True):
                    all_focus.setdefault((window, sensor, method), []).append(spectrum[0])
    return CueSpectra(
        {name: np.stack(spectra) for name, spectra in all_exact.items()},
        {name: np.stack(spectra) for name, spectra in all_focus.items()},
    )


def collect_attention(
    participant_id: str,
    protocol: AnalysisProtocol,
    raw_before: BaseRaw,
    raw_after: BaseRaw | None,
    intended_events: np.ndarray,
    channel_names: tuple[str, ...],
    *,
    ica_status: str,
) -> AttentionParticipant:
    """Capture only small spectra for file-level workers to return to the batch."""
    options = protocol.attention
    if options is None:
        raise ValueError("An attention run needs explicit AttentionOptions.")
    sfreq = float(raw_before.info["sfreq"])
    channels = tuple(channel_names)
    bands = attention_bands(options)
    post = POST_EVENT_SEC_IF_INCLUDED if INCLUDE_POST_STIMULUS else 0.0
    window_sec = PRE_EVENT_SEC + protocol.event_duration_sec + post
    n_times = round(window_sec * sfreq) - round(FFT_CROP_START_SEC * sfreq) - round(FFT_CROP_END_SEC * sfreq)
    if raw_after is not None and (
        raw_after.first_samp != raw_before.first_samp
        or raw_after.n_times != raw_before.n_times
        or float(raw_after.info["sfreq"]) != sfreq
        or not set(channels).issubset(raw_after.ch_names)
    ):
        ica_status = f"{ica_status}. Matched sensitivity unavailable because the sample grid or electrodes changed."
        raw_after = None

    results = []
    default_timing = (
        protocol.event_duration_sec == 6 and PRE_EVENT_SEC == post == FFT_CROP_END_SEC == 0
        and FFT_CROP_START_SEC == 1 and protocol.expected_repetitions_per_trigger == 30
    )
    for family, (codes, _, _, _) in FAMILIES.items():
        onsets = tuple(_complete_onsets(raw_before, intended_events, code, window_sec) for code in codes)
        counts = tuple(len(samples) for samples in onsets)
        if min(counts) == 0:
            results.append(PairedCueCapture(family, counts, (0, 0), "unavailable", "At least one cue has no complete trial."))
            continue
        split = reserved_trial_selection(
            *onsets, sfreq, recording_stop_sample=raw_before.first_samp + raw_before.n_times,
        ) if default_timing and counts == (30, 30) else None
        if split is None:
            selected, reserved = _balanced_positions(counts), ()
            selection = "balanced_all_trials"
            note = "The standard four-window reservation did not apply. Cues use equal counts sampled across their complete trials."
        else:
            selected, reserved = split
            selection = "held_out"
            note = "Four balanced 32-second windows were reserved. Neither cue contributes overlapping test samples."
        before = _branch_spectra(raw_before, intended_events, codes, channels, window_sec, selected, bands, options.focus_channel)
        after = None
        if raw_after is raw_before:
            after = before
        elif raw_after is not None:
            after = _branch_spectra(raw_after, intended_events, codes, channels, window_sec, selected, bands, options.focus_channel)
        results.append(PairedCueCapture(family, counts, tuple(len(x) for x in selected), selection, note, reserved, before, after))
    return AttentionParticipant(participant_id, channels, sfreq, n_times / sfreq, bands, tuple(results), ica_status)


def build_attention_tables(participants: list[AttentionParticipant], options: AttentionOptions):
    """Summarize paired cue spectra for the workbook's named tables."""
    from threadpoolctl import threadpool_limits

    from sssep_batch.analysis._attention_statistics import build_tables

    with threadpool_limits(limits=1, user_api="blas"):
        return build_tables(participants, options)
