"""Deterministic checks of ocular scoring and failure-safe ICA application."""

from types import SimpleNamespace

import mne
import numpy as np
import pandas as pd
import pytest

from sssep_batch.preprocess import ocular_ica


def make_raw():
    montage = mne.channels.make_standard_montage("biosemi64")
    names = [*montage.ch_names, "Status"]
    sample_rate = 256
    rng = np.random.default_rng(37)
    data = rng.normal(0, 2e-6, size=(len(names), sample_rate * 5))
    data[-1] = 0
    data[-1, 128:132] = 11
    raw = mne.io.RawArray(
        data, mne.create_info(names, sample_rate, ["eeg"] * 64 + ["stim"]), verbose=False,
    )
    raw.set_montage(montage, verbose=False)
    return raw


def test_scores_vertical_and_horizontal_and_keeps_a_fast_frontal_component():
    names = ["Fp1", "AF7", "Fp2", "AF8", "C3", "C4"]
    sfreq = 256
    time = np.arange(sfreq * 8) / sfreq
    sources = np.array([
        np.sin(2 * np.pi * 3 * time),
        np.sin(2 * np.pi * 5 * time),
        np.sin(2 * np.pi * 26 * time),
    ])
    maps = np.array([
        [1, 1, 0.8], [1, 1, 0.8], [1, -1, 0.8], [1, -1, 0.8],
        [0.05, 0.05, 0.05], [0.05, 0.05, 0.05],
    ])
    raw = mne.io.RawArray(maps @ sources, mne.create_info(names, sfreq, "eeg"), verbose=False)
    fit = SimpleNamespace(
        ch_names=names, n_components_=3, get_components=lambda: maps,
        get_sources=lambda training: SimpleNamespace(get_data=lambda: sources),
    )

    excluded, scores = ocular_ica._score_components(fit, raw, decim=2)

    assert excluded == (0, 1)
    assert scores.loc[scores.selected, ["component", "proxy"]].values.tolist() == [
        [0, "vertical"], [1, "horizontal"],
    ]
    assert not scores.loc[scores.component.eq(2), "candidate"].any()


def test_fits_only_measured_eeg_and_keeps_the_uncleaned_raw_untouched(monkeypatch, tmp_path):
    raw = make_raw()
    raw.info["bads"] = ["O1"]
    original = raw.get_data()

    def fake_apply(cleaned, exclude, **kwargs):
        assert exclude == [1]
        assert cleaned is not raw
        cleaned._data[cleaned.ch_names.index("C3")] *= 0.5

    def fake_fit(training, decim, counts, warning_type, log):
        assert not {"C4", "O1", "Status"} & set(training.ch_names)
        assert training.info["highpass"] == 1.0
        assert decim == 2 and counts == (20, 12)
        return SimpleNamespace(apply=fake_apply)

    monkeypatch.setattr(ocular_ica, "_fit_ica", fake_fit)
    monkeypatch.setattr(
        ocular_ica, "_score_components", lambda *_: ((1,), pd.DataFrame({"component": [1]})),
    )

    outcome = ocular_ica.apply_ocular_ica(raw, ("C4",), tmp_path, lambda _: None)

    assert outcome.status == "cleaned"
    assert outcome.components == (1,)
    assert outcome.cleaned_raw.info["bads"] == ["O1"]
    np.testing.assert_array_equal(raw.get_data(), original)
    np.testing.assert_array_equal(outcome.cleaned_raw.get_data(picks=["Status"]), raw.get_data(picks=["Status"]))
    np.testing.assert_array_equal(outcome.cleaned_raw.get_data(picks=["C3"]), raw.get_data(picks=["C3"]) / 2)
    assert not np.array_equal(outcome.cleaned_raw.get_data(picks=["C4"]), raw.get_data(picks=["C4"]))
    assert (tmp_path / "ocular_ica_components.csv").is_file()


@pytest.mark.parametrize("status", ["blocked", "nonconverged", "no_component_selected", "rejected"])
def test_ica_outcomes_preserve_uncleaned_samples(status, monkeypatch, tmp_path):
    raw = make_raw()
    original = raw.get_data()
    repaired = ("AF7", "Fp1") if status == "blocked" else ("C4",)

    def failed_application(cleaned, **kwargs):
        cleaned._data[:] = np.nan
        raise RuntimeError("synthetic failure")

    fit = None if status == "nonconverged" else SimpleNamespace(apply=failed_application)
    components = () if status == "no_component_selected" else (1,)
    monkeypatch.setattr(ocular_ica, "_fit_ica", lambda *_: fit)
    monkeypatch.setattr(
        ocular_ica, "_score_components", lambda *_: (components, pd.DataFrame({"component": [1]})),
    )

    outcome = ocular_ica.apply_ocular_ica(raw, repaired, tmp_path, lambda _: None)

    assert outcome.status == status
    assert outcome.reason
    assert outcome.cleaned_raw is None
    assert outcome.components == ()
    np.testing.assert_array_equal(raw.get_data(), original)
