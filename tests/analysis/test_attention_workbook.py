"""Checks for the workbook's sheet limits, typed values, and safe publication."""
import pandas as pd
import pytest
from openpyxl import load_workbook

from sssep_batch.analysis.workbook import read_attention_tables, write_attention_workbook


def test_workbook_streams_fft_and_reloads_split_sheets(tmp_path):
    group = tmp_path / "group_fft.csv"
    group.write_text(
        "trigger_code,frequency_hz,Cz_mean_amplitude_uv,Cz_n_participants,analysis_mean_n_participants\n"
        "11,25.4,0.15,8,8\n11,25.6,,7,8\n12,25.4,0.2,8,8\n",
        encoding="utf-8",
    )
    cue_values = pd.DataFrame({
        "participant_id": ["001", "002", "003"],
        "focus_label": ["C3", "=1+1", "C3 local"],
        "raw_uv": [.2, None, .3],
    })
    output = tmp_path / "attention.xlsx"
    write_attention_workbook(output, {"Cue Values": cue_values}, group_fft_csv=group, row_limit=3)
    workbook = load_workbook(output, read_only=True)
    try:
        assert workbook.sheetnames == ["Read Me", "Cue Values", "Cue Values 2", "Group FFT", "Group FFT 2"]
    finally:
        workbook.close()

    tables = read_attention_tables(output, ("Cue Values", "Group FFT"))
    assert list(tables["Cue Values"]["participant_id"]) == ["001", "002", "003"]
    assert list(tables["Cue Values"]["focus_label"]) == ["C3", "=1+1", "C3 local"]
    assert tables["Group FFT"]["frequency_hz"].tolist() == [25.4, 25.6, 25.4]
    assert tables["Group FFT"]["Cz_n_participants"].tolist() == [8, 7, 8]
    assert tables["Group FFT"]["analysis_mean_n_participants"].dtype.kind in {"i", "u"}
    assert pd.isna(tables["Group FFT"].loc[1, "Cz_mean_amplitude_uv"])


def test_workbook_does_not_replace_an_existing_result(tmp_path):
    output = tmp_path / "attention.xlsx"
    output.write_bytes(b"previous result")

    with pytest.raises(FileExistsError):
        write_attention_workbook(output, {})

    assert output.read_bytes() == b"previous result"


def test_read_me_shows_ica_first_and_labels_full_cohort_as_sensitivity(tmp_path):
    table = pd.DataFrame({
        "family": [1, 1],
        "frequency_hz": [25.47, 25.47],
        "trial_selection": ["held_out", "held_out"],
        "branch": ["before_ica", "matched_after_ica"],
        "method": ["single_trial", "single_trial"],
        "p_adjusted": [.15, .16],
        "n": [57, 48],
    })
    regions = table.iloc[[1]].assign(
        roi="Right central", amplitude="corrected", cue_a="Left hand", cue_b="Right hand",
        cue_a_mean=.2, cue_b_mean=.3, effect=-.1,
    )
    output = tmp_path / "attention.xlsx"
    write_attention_workbook(output, {"Tests": table, "Regions": regions})
    overview = read_attention_tables(output, ("Read Me",))["Read Me"]
    ordered = overview[overview["Topic"].str.startswith("Family 1")]["Details"].tolist()
    assert ordered[0].startswith("After ocular ICA: 48")
    assert "without usable ICA" in ordered[0]
    assert ordered[1].startswith("Full cohort before ocular ICA: 57")
    assert ordered[2] == (
        "Background-corrected amplitude was 0.2 µV for the left hand cue "
        "and 0.3 µV for the right hand cue (paired difference -0.1 µV)."
    )
