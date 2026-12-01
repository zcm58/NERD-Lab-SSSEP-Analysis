"""Custom attention ROIs use participant-paired hemisphere and cue contrasts."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from sssep_batch.analysis.attention import (
    METHODS, AttentionParticipant, CueSpectra, PairedCueCapture, attention_bands, build_attention_tables,
)
from sssep_batch.models import AttentionOptions, AttentionRoiPair


CHANNELS = ("C1", "C3", "C2", "C4", "Cz")
SENSORIMOTOR = AttentionRoiPair("Sensorimotor", ("C1", "C3"), ("C2", "C4"), "Central left", "Central right")


def _record(options, participant_id, factor, *, missing=(), ica=True):
    bands = attention_bands(options)
    channels = tuple(channel for channel in CHANNELS if channel not in missing)
    background = np.ones((2, len(channels), len(bands.exact_hz)))
    change = np.zeros_like(background)
    target = bands.exact_hz.index(options.primary_hz)
    for channel in channels:
        index = channels.index(channel)
        increment = {
            "C1": (1, .5), "C3": (3, .5), "C2": (.25, 1), "C4": (.25, 1), "Cz": (0, 0),
        }[channel]
        change[:, index, target] = np.asarray(increment) * factor
        if channel in SENSORIMOTOR.left_channels:
            background[0, index] += .5
    before = CueSpectra({method: background + change for method in METHODS}, {})
    after = CueSpectra({method: background + change / 2 for method in METHODS}, {}) if ica else None
    pairs = tuple(
        PairedCueCapture(number, (30, 30), (22, 22), "held_out", "", (1, 2, 3, 4), before, after)
        for number in (1, 2)
    )
    return AttentionParticipant(participant_id, channels, 256, 5, bands, pairs, "cleaned" if ica else "blocked")


def test_custom_rois_use_the_same_complete_participants_in_every_paired_contrast():
    options = AttentionOptions(25.47, None, "C3", roi_pairs=(SENSORIMOTOR,))
    records = [
        _record(options, "P001", 1),
        _record(options, "P002", 2, missing=("Cz",)),
        _record(options, "P003", 10, missing=("C3",)),
        _record(options, "P004", 3, ica=False),
    ]
    tables = build_attention_tables(records, options)
    legacy = build_attention_tables(records, replace(options, roi_pairs=()))
    for key, value in legacy.items():
        pd.testing.assert_frame_equal(tables[key], value)

    comparisons = tables["ROI Comparisons"]
    corrected = comparisons.query("family == 1 and method == 'single_trial' and amplitude == 'corrected'")
    before = corrected.query("branch == 'before_ica'").set_index("contrast")
    assert before["n"].unique().tolist() == [3]
    assert before["n_missing_channels"].unique().tolist() == [1]
    assert before.loc["cue_by_roi", "effect_uv"] == pytest.approx(4.5)
    assert before.loc["left_roi_cue_difference", "effect_uv"] == pytest.approx(3)
    assert before.loc["right_roi_cue_difference", "effect_uv"] == pytest.approx(-1.5)
    assert before.loc["cue_a_left_minus_right", "effect_uv"] == pytest.approx(3.5)
    assert before.loc["cue_b_left_minus_right", "effect_uv"] == pytest.approx(-1)
    assert before["cue_a_left_mean_uv"].unique().tolist() == [4]
    assert before["left_label"].unique().tolist() == ["Central left"]
    assert set(comparisons.loc[comparisons.family == 2, "cue_b"]) == {"Right ankle"}

    interaction = corrected.query("contrast == 'cue_by_roi'").set_index("branch")
    assert interaction.loc["matched_before_ica", "effect_uv"] == pytest.approx(3.375)
    assert interaction.loc["matched_after_ica", "effect_uv"] == pytest.approx(1.6875)
    assert interaction.loc["ica_change", "effect_uv"] == pytest.approx(-1.6875)
    raw = comparisons.query(
        "family == 1 and method == 'single_trial' and amplitude == 'raw' "
        "and branch == 'before_ica' and contrast == 'cue_by_roi'"
    )
    assert raw.iloc[0].effect_uv == pytest.approx(5)
    participant_values = tables["ROI Participant Values"].query(
        "family == 1 and method == 'single_trial' and branch == 'matched_after_ica' and amplitude == 'corrected'"
    )
    assert participant_values["participant_id"].tolist() == ["P001", "P002"]
    assert participant_values["cue_a_left_uv"].tolist() == pytest.approx([1, 2])

    coverage = tables["ROI Coverage"].query("family == 1").set_index("participant_id")
    assert coverage.loc["P003", "missing_left_channels"] == "C3"
    assert not coverage.loc["P003", "complete_rois"]
    assert not coverage.loc["P004", "matched_ica_available"]


def test_holm_covers_all_selected_roi_pairs_and_unavailable_rois_are_audited():
    unavailable = AttentionRoiPair("Unrecorded", ("F7",), ("F8",))
    options = AttentionOptions(25.47, None, "C3", roi_pairs=(SENSORIMOTOR, unavailable))
    records = [_record(options, f"P{index:03d}", index, ica=False) for index in range(1, 9)]
    tables = build_attention_tables(records, options)
    summary = tables["ROI Comparisons"].query("family == 1 and method == 'single_trial' and amplitude == 'corrected'")
    interaction = summary.query("contrast == 'cue_by_roi'").set_index("roi_pair")
    threshold = 1 / 128
    assert interaction.loc[SENSORIMOTOR.name, "p_value"] == pytest.approx(threshold)
    assert interaction.loc[SENSORIMOTOR.name, "p_adjusted"] == pytest.approx(10 * threshold)
    assert interaction.loc[unavailable.name, "n"] == 0
    assert interaction.loc[unavailable.name, "n_missing_channels"] == 8
    assert pd.isna(interaction.loc[unavailable.name, "effect_uv"])
    assert tables["ROI Coverage"].query("roi_pair == 'Unrecorded'").shape[0] == 16


def test_roi_export_works_with_one_descriptive_recording_and_uses_custom_labels(tmp_path):
    from sssep_batch.analysis.attention_figures import generate_attention_figures
    from sssep_batch.analysis.workbook import read_attention_tables, write_attention_workbook

    options = AttentionOptions(25.47, None, "C3", roi_pairs=(SENSORIMOTOR,))
    group = build_attention_tables([_record(options, "P001", 1)], options)
    workbook = tmp_path / "results.xlsx"
    tables = {name: table for name, table in group.items() if name.startswith("ROI ")}
    write_attention_workbook(workbook, tables)
    overview = read_attention_tables(workbook, names=("Read Me",))["Read Me"]
    region_summary = overview[overview["Topic"].str.startswith(SENSORIMOTOR.name)]
    assert len(region_summary) == 2
    assert region_summary.iloc[0].Details.startswith("After ocular ICA, n=1.")
    assert "left hand" in region_summary.iloc[0].Details
    output = generate_attention_figures(workbook, tmp_path)
    assert not output.warnings
    assert len(output.paths) == 2
    assert all(path.stat().st_size > 0 for path in output.paths)


def test_batch_rejects_roi_typos_and_model_rejects_shared_electrodes():
    from sssep_batch.batch import BatchValidationError, validate_attention_roi_channels

    with pytest.raises(ValueError, match="must not share electrodes"):
        AttentionRoiPair("overlap", ("C1", "Cz"), ("cz", "C2"))
    validate_attention_roi_channels((SENSORIMOTOR,))
    with pytest.raises(BatchValidationError, match="unrecognized BioSemi electrode labels: typo"):
        validate_attention_roi_channels((AttentionRoiPair("example", ("C1",), ("typo",)),))
