"""Detect probable ocular components without reading trigger codes or cue labels."""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable
import warnings

import mne
import numpy as np
import pandas as pd
from scipy.signal import butter, sosfiltfilt, welch

from sssep_batch.config import STIM_CHANNEL
from sssep_batch.preprocess.channels import get_fft_channels


_TRAINING_HIGHPASS_HZ = 1.0
_COMPONENT_COUNTS = (20, 12)
_MAX_ITERATIONS = 400
_SEED = 97
_CORRELATION_MIN = 0.55
_FRONTAL_ENERGY_MIN = 0.35
_LOW_FREQUENCY_FRACTION_MIN = 0.70
_ANTERIOR = ("Fp1", "Fpz", "Fp2", "AF7", "AF3", "AFz", "AF4", "AF8", "F7", "F8")
_LEFT = ("Fp1", "AF7")
_RIGHT = ("Fp2", "AF8")


@dataclass(frozen=True, slots=True)
class OcularICAOutcome:
    """One recording's ICA disposition and optional cleaned continuous data."""

    status: str
    reason: str
    components: tuple[int, ...] = ()
    cleaned_raw: mne.io.BaseRaw | None = None


def _proxy_indices(names: list[str]) -> tuple[list[int], list[int]]:
    return (
        [names.index(name) for name in _LEFT if name in names],
        [names.index(name) for name in _RIGHT if name in names],
    )


def _proxies(data: np.ndarray, names: list[str]) -> np.ndarray:
    left, right = _proxy_indices(names)
    left_mean = np.mean(data[left], axis=0)
    right_mean = np.mean(data[right], axis=0)
    return np.stack(((left_mean + right_mean) / 2, (left_mean - right_mean) / 2))


def _fit_ica(
    training: mne.io.BaseRaw,
    decim: int,
    component_counts: tuple[int, ...],
    convergence_warning: type[Warning],
    log: Callable[[str], None],
) -> mne.preprocessing.ICA | None:
    """Retry a nonconverged 20-component fit with the fixed 12-component model."""
    for component_count in component_counts:
        ica = mne.preprocessing.ICA(
            n_components=component_count, method="fastica", random_state=_SEED,
            max_iter=_MAX_ITERATIONS, fit_params={"tol": 0.001}, verbose=False,
        )
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            ica.fit(training, picks="eeg", decim=decim, verbose=False)
        converged = ica.n_iter_ < _MAX_ITERATIONS and not any(
            issubclass(warning.category, convergence_warning) for warning in caught
        )
        log(
            f"Ocular FastICA fit used {component_count} components and {ica.n_iter_} "
            f"iterations. Converged={converged}."
        )
        for warning in caught:
            log(f"WARNING: Ocular ICA fit reported {warning.message}")
        if converged:
            return ica
    return None


def _score_components(
    ica: mne.preprocessing.ICA,
    training: mne.io.BaseRaw,
    decim: int,
) -> tuple[tuple[int, ...], pd.DataFrame]:
    names = ica.ch_names
    proxy = _proxies(training.get_data(picks=names)[:, ::decim], names)
    sfreq = float(training.info["sfreq"]) / decim
    filter_sos = butter(4, [1, 10], fs=sfreq, btype="bandpass", output="sos")
    sources = ica.get_sources(training).get_data()[:, ::decim]
    activity = sosfiltfilt(filter_sos, np.concatenate([sources, proxy]), axis=-1)
    if not np.isfinite(activity).all() or np.any(np.std(activity, axis=-1) == 0):
        raise ValueError("The component or proxy scores do not have finite, varying inputs.")
    correlations = np.corrcoef(activity)[:-2, -2:]
    frequency, power = welch(sources, fs=sfreq, nperseg=min(512, sources.shape[-1]), axis=-1)
    low = power[:, (frequency >= 1) & (frequency <= 10)].sum(axis=1)
    wide = power[:, (frequency >= 1) & (frequency <= 45)].sum(axis=1)

    maps = ica.get_components()
    frontal = [names.index(name) for name in _ANTERIOR if name in names]
    energy = (maps ** 2).sum(axis=0)
    if not np.isfinite(maps).all() or np.any(energy <= 0) or np.any(wide <= 0):
        raise ValueError("The component maps or spectra could not be scored.")
    frontal_fraction = (maps[frontal] ** 2).sum(axis=0) / energy
    peak_channels = [names[index] for index in np.argmax(np.abs(maps), axis=0)]
    map_proxies = _proxies(maps, names)

    rows = []
    selected = []
    for direction, proxy_name in enumerate(("vertical", "horizontal")):
        candidates = []
        for component in range(ica.n_components_):
            correlation = float(correlations[component, direction])
            spectral_fraction = float(low[component] / wide[component])
            pattern_ratio = abs(map_proxies[direction, component]) / max(
                1e-20, abs(map_proxies[1 - direction, component])
            )
            eligible = (
                abs(correlation) >= _CORRELATION_MIN
                and spectral_fraction >= _LOW_FREQUENCY_FRACTION_MIN
                and frontal_fraction[component] >= _FRONTAL_ENERGY_MIN
                and peak_channels[component] in _ANTERIOR
                and pattern_ratio >= 1.0
            )
            rows.append({
                "component": component, "proxy": proxy_name, "correlation": correlation,
                "peak_channel": peak_channels[component],
                "frontal_map_energy_fraction": frontal_fraction[component],
                "low_frequency_power_fraction": spectral_fraction,
                "map_proxy_direction_ratio": pattern_ratio, "candidate": eligible,
            })
            if eligible:
                candidates.append((abs(correlation), component))
        if candidates:
            selected.append((proxy_name, max(candidates)[1]))

    for row in rows:
        row["selected"] = (row["proxy"], row["component"]) in selected
    return tuple(sorted({component for _, component in selected})), pd.DataFrame(rows)


def _apply_components(
    ica: mne.preprocessing.ICA,
    raw: mne.io.BaseRaw,
    components: tuple[int, ...],
    repaired: tuple[str, ...],
) -> mne.io.BaseRaw:
    """Repair previously interpolated channels using cleaned, measured donors."""
    cleaned = raw.copy()
    ica.apply(cleaned, exclude=list(components), verbose=False)
    if repaired:
        unresolved = list(raw.info["bads"])
        cleaned.info["bads"] = list(dict.fromkeys([*unresolved, *repaired]))
        cleaned.interpolate_bads(reset_bads=False, mode="accurate", verbose=False)
        cleaned.info["bads"] = unresolved
    if STIM_CHANNEL in raw.ch_names and not np.array_equal(
        cleaned.get_data(picks=[STIM_CHANNEL]), raw.get_data(picks=[STIM_CHANNEL]),
    ):
        raise ValueError("The ICA application changed the Status channel.")
    if not np.isfinite(cleaned.get_data(picks=get_fft_channels(cleaned))).all():
        raise ValueError("The ICA application produced nonfinite EEG samples.")
    return cleaned


def apply_ocular_ica(
    raw: mne.io.BaseRaw,
    repaired: tuple[str, ...],
    output_folder: Path,
    log: Callable[[str], None],
) -> OcularICAOutcome:
    """Fit cue-blind ocular ICA before the final average reference."""
    donors = [name for name in get_fft_channels(raw) if name not in repaired]
    if not all(_proxy_indices(donors)):
        return OcularICAOutcome("blocked", "A usable left and right frontal proxy is required.")
    component_counts = tuple(count for count in _COMPONENT_COUNTS if count <= len(donors))
    if not component_counts:
        return OcularICAOutcome("blocked", "Fewer than 12 measured EEG electrodes remain for fitting.")
    sfreq = float(raw.info["sfreq"])
    decim = 2 if sfreq > 180 else 1
    if sfreq / decim <= 90:
        return OcularICAOutcome("blocked", "The sampling rate cannot support the ICA scoring band up to 45 Hz.")
    try:
        from sklearn.exceptions import ConvergenceWarning
    except ImportError as exc:
        return OcularICAOutcome("blocked", f"The scikit-learn dependency could not load: {exc}")

    log(f"Ocular ICA donors ({len(donors)}): {donors}. Repaired electrodes excluded: {list(repaired)}.")
    try:
        training = raw.copy().pick(donors)
        training.filter(_TRAINING_HIGHPASS_HZ, None, verbose=False)
        ica = _fit_ica(training, decim, component_counts, ConvergenceWarning, log)
        if ica is None:
            return OcularICAOutcome("nonconverged", "FastICA reached its convergence limit on each attempted fit.")
        components, scores = _score_components(ica, training, decim)
        del training
    except Exception as exc:
        return OcularICAOutcome("rejected", f"The ICA fit or scoring failed: {type(exc).__name__}: {exc}")

    scores.to_csv(output_folder / "ocular_ica_components.csv", index=False)
    if not components:
        return OcularICAOutcome("no_component_selected", "No component met the ocular selection criteria.")
    try:
        cleaned = _apply_components(ica, raw, components, repaired)
    except Exception as exc:
        return OcularICAOutcome("rejected", f"ICA application failed: {type(exc).__name__}: {exc}")
    return OcularICAOutcome("cleaned", "Selected ocular components were removed.", components, cleaned)
