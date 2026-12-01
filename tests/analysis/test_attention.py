"""Regression tests for exact projections and paired trial selection."""
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
import mne

from sssep_batch.analysis.attention import (
    AttentionParticipant, CueSpectra, PairedCueCapture, attention_bands,
    build_attention_tables, collect_attention, project_attention_epochs, reserved_trial_selection,
)
from sssep_batch.models import AnalysisProtocol, AnalysisTrigger, AttentionOptions


@pytest.mark.parametrize("window", ["rectangular", "hann"])
def test_exact_projection_fits_off_grid_amplitude_and_constant(window):
    sfreq = 256
    hz = 25.47
    seconds = np.arange(1280) / sfreq
    volts = (3 + 2.25 * np.cos(2 * np.pi * hz * seconds + np.array([0.3, 0.3 + np.pi])[:, None])) * 1e-6
    projections = project_attention_epochs(volts[:, None, :], sfreq, (hz,), window=window)
    np.testing.assert_allclose(np.abs(projections[:, 0, 0]), [2.25, 2.25], atol=1e-10)
    np.testing.assert_allclose(projections.mean(axis=0), 0, atol=1e-10)


def test_reserved_training_preserves_22_test_trials_per_cue_and_is_label_invariant():
    sfreq = 256
    samples = 256 + np.arange(60) * (8 * sfreq)
    first, second = samples[::2], samples[1::2]
    selections, starts = reserved_trial_selection(first, second, sfreq, recording_stop_sample=samples[-1] + 8 * sfreq)
    reversed_selections, reversed_starts = reserved_trial_selection(
        second, first, sfreq, recording_stop_sample=samples[-1] + 8 * sfreq,
    )
    assert len(starts) == 4 and reversed_starts == starts
    assert all(len(selected) == 22 for selected in selections)
    for idx, onsets in enumerate((first, second)):
        np.testing.assert_array_equal(selections[idx], reversed_selections[1 - idx])
        kept = onsets[selections[idx]]
        assert all(not ((kept + sfreq < start + 32 * sfreq) & (kept + 6 * sfreq > start)).any() for start in starts)
    assert reserved_trial_selection(first[:-1], second, sfreq, recording_stop_sample=samples[-1] + 8 * sfreq) is None


def _records():
    options = AttentionOptions(25.47, None, "C3")
    bands = attention_bands(options)
    channels = ("C1", "C3", "C5", "CP1", "CP3", "CP5", "C2", "C4", "C6", "CP2", "CP4", "CP6", "FCz", "Cz", "CPz")
    participants = []
    for number, increment in enumerate((.1, .2, .3), start=1):
        before = np.ones((2, len(channels), len(bands.exact_hz)))
        before[0, channels.index("C3"), bands.exact_hz.index(25.47)] += increment
        after = before.copy()
        after[0, channels.index("C3"), bands.exact_hz.index(25.47)] -= increment / 2
        baseline = CueSpectra({method: before for method in ("single_trial", "cue_locked")}, {})
        cleaned = CueSpectra({method: after for method in ("single_trial", "cue_locked")}, {})
        pair = PairedCueCapture(1, (30, 30), (22, 22), "held_out", "", (1, 2, 3, 4), baseline, cleaned)
        participants.append(AttentionParticipant(f"P{number:03d}", channels, 256, 5, bands, (pair,), "cleaned"))
    return options, participants


def test_group_sensor_contrast_uses_matched_ica_pairs_and_exact_swaps():
    options, participants = _records()
    tables = build_attention_tables(participants, options)
    sensor = tables["Electrodes"].query(
        "electrode == 'C3' and amplitude == 'corrected' and method == 'single_trial'"
    ).set_index("branch")
    assert sensor.loc["before_ica", "difference_uv"] == pytest.approx(.2)
    assert sensor.loc["before_ica", "p_value"] == pytest.approx(.25)
    assert sensor.loc["before_ica", "p_adjusted"] >= sensor.loc["before_ica", "p_value"]
    assert sensor.loc["matched_after_ica", "difference_uv"] == pytest.approx(.1)
    assert sensor.loc["ica_change", "difference_uv"] == pytest.approx(-.1)
    assert (tables["Tests"]["p_adjusted"] >= tables["Tests"]["p_value"]).all()
    assert set(tables["Map Shape"]["electrode"]) == set(participants[0].channel_names)


def test_distinct_trial_selections_do_not_share_a_sample():
    options, participants = _records()
    last = participants[-1]
    fallback = replace(last.pairs[0], trial_selection="balanced_all_trials")
    participants[-1] = replace(last, pairs=(fallback,))
    tables = build_attention_tables(participants, options)
    primary = tables["Tests"].query("branch == 'before_ica' and method == 'single_trial'")
    held_out = primary[primary["trial_selection"] == "held_out"]
    fallback = primary[primary["trial_selection"] == "balanced_all_trials"]
    assert set(held_out["n"]) == {2}
    assert set(fallback["n"]) == {1}
    assert fallback["p_value"].isna().all()
    assert isinstance(tables["Cue Values"], pd.DataFrame)


def test_capture_uses_balanced_complete_trials_and_reuses_identity_ica():
    sfreq = 256
    channels = ("C3", "C1", "C5", "FC3", "CP3")
    timeline = np.arange(6 * 8 * sfreq) / sfreq
    signal = np.broadcast_to(np.cos(2 * np.pi * 25.47 * timeline) * 1e-6, (len(channels), len(timeline))).copy()
    raw = mne.io.RawArray(signal, mne.create_info(list(channels), sfreq, "eeg"), verbose=False)
    events = np.array([(i * 8 * sfreq, 0, code) for i, code in enumerate((11, 12, 11, 21, 22))])
    protocol = AnalysisProtocol(
        active_triggers=tuple(AnalysisTrigger(code, f"Cue {code}") for code in (11, 12, 21, 22)),
        event_duration_sec=6,
        expected_repetitions_per_trigger=30,
        baseline_event_code=100,
        analyze_baseline=False,
        attention=AttentionOptions(25.47, None, "C3"),
        ocular_ica=True,
    )
    result = collect_attention("P001", protocol, raw, raw, events, channels, ica_status="No components selected")
    hand = result.pairs[0]
    assert hand.available_counts == (2, 1)
    assert hand.selected_counts == (1, 1)
    assert hand.trial_selection == "balanced_all_trials"
    assert hand.before_ica is hand.after_ica
    candidate = result.bands.exact_hz.index(25.47)
    np.testing.assert_allclose(hand.before_ica.exact["single_trial"][:, :, candidate], 1, atol=1e-9)
    local = hand.before_ica.focus["hann", "C3 local", "single_trial"]
    np.testing.assert_allclose(local, 0, atol=1e-9)
