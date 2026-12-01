"""Participant-paired inference and tables for exact-frequency SSSEP attention."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from scipy.stats import t

from sssep_batch.analysis.attention import CLOSE_OFFSETS, FAMILIES, METHODS, WIDE_OFFSETS, attention_bands, sidebands

if TYPE_CHECKING:
    from sssep_batch.analysis.attention import AttentionParticipant, PairedCueCapture, CueSpectra
    from sssep_batch.models import AttentionOptions

TABLE_NAMES = (
    "Tests", "Electrodes", "Regions", "Map Shape", "Focus Spectrum", "Focus Contrasts",
    "Participant Endpoints", "Cue Values", "Trial Selection", "ICA Audit",
)
ROI_CONTRASTS = (
    "cue_by_roi", "left_roi_cue_difference", "right_roi_cue_difference",
    "cue_a_left_minus_right", "cue_b_left_minus_right",
)
ROI_VALUES = ("cue_a_left", "cue_a_right", "cue_b_left", "cue_b_right")
ROI_COVERAGE_COLUMNS = (
    "participant_id", "roi_pair", "left_label", "right_label", "left_channels", "right_channels",
    "family", "trial_selection", "complete_rois", "missing_left_channels",
    "missing_right_channels", "before_ica_available", "matched_ica_available",
)
N_RANDOM = 199_999
SEED = 16122026


@dataclass(frozen=True)
class _Group:
    branch: str
    records: list[tuple[AttentionParticipant, PairedCueCapture]]
    prior: list[CueSpectra]
    after: list[CueSpectra] | None = None


@lru_cache(maxsize=3)
def _signs(n: int) -> tuple[np.ndarray, int]:
    if n <= 16:
        patterns = np.arange(2 ** (n - 1), dtype=np.uint32)[:, None]
        bits = (patterns >> np.arange(n - 1, dtype=np.uint32)) & 1
        return np.column_stack((np.ones(len(bits)), 2 * bits.astype(np.int8) - 1)), 0
    rng = np.random.default_rng(SEED)
    return (2 * rng.integers(0, 2, (N_RANDOM, n), dtype=np.int8) - 1).astype(float), 1


def _holm(values: list[float]) -> np.ndarray:
    p = np.asarray(values, dtype=float)
    finite = np.isfinite(p)
    comparable = np.where(finite, p, 1.0)
    order = np.argsort(comparable, kind="stable")
    adjusted = np.empty(len(p))
    adjusted[order] = np.minimum(1, np.maximum.accumulate(comparable[order] * np.arange(len(p), 0, -1)))
    adjusted[~finite] = np.nan
    return adjusted


def _scalar_stats(values: np.ndarray, *, max_t: bool = False, infer: bool = True) -> pd.DataFrame:
    # Input is participant × cue × endpoint. Missing endpoints remain missing.
    n, _, endpoints = values.shape
    d = values[:, 0] - values[:, 1]
    observed = d.mean(axis=0)
    low = np.full(endpoints, np.nan)
    high = low.copy()
    p = low.copy()
    p_adj = low.copy()
    valid = np.isfinite(values).all(axis=(0, 1))
    if n > 1 and valid.any():
        eligible = d[:, valid]
        sums_sq = n * np.sum(eligible ** 2, axis=0)
        center = observed[valid]
        margin = t.ppf(.975, n - 1) * eligible.std(axis=0, ddof=1) / np.sqrt(n)
        low[valid], high[valid] = center - margin, center + margin
    if n > 1 and valid.any() and infer:
        signs, plus_one = _signs(n)
        counts = np.zeros(len(center), dtype=np.int64)
        max_counts = np.zeros_like(counts)

        def abs_t(sums):
            denominator = np.sqrt(np.maximum(sums_sq - sums ** 2, 0))
            return np.sqrt(n - 1) * np.abs(sums) / np.maximum(denominator, np.finfo(float).eps)

        observed_t = abs_t(eligible.sum(axis=0))
        for start in range(0, len(signs), 8192):
            sums = signs[start:start + 8192] @ eligible
            counts += (np.abs(sums) / n >= np.abs(center) - 1e-14).sum(axis=0)
            if max_t:
                max_counts += (abs_t(sums).max(axis=1, keepdims=True) >= observed_t - 1e-14).sum(axis=0)
        denominator = len(signs) + plus_one
        p[valid] = (counts + plus_one) / denominator
        if max_t:
            p_adj[valid] = (max_counts + plus_one) / denominator
    return pd.DataFrame({
        "cue_a_mean": values[:, 0].mean(axis=0), "cue_b_mean": values[:, 1].mean(axis=0),
        "effect": observed, "ci95_low": low, "ci95_high": high, "p_value": p, "p_adjusted": p_adj,
        "n_positive": np.count_nonzero(d > 0, axis=0),
    })


def _shape_stats(maps: np.ndarray) -> tuple[float, float]:
    if maps.shape[-1] < 2 or not np.isfinite(maps).all():
        return np.nan, np.nan
    difference = maps[:, 0] - maps[:, 1]
    effect = float(np.linalg.norm(difference.mean(axis=0)))
    if len(difference) == 1:
        return effect, np.nan
    signs, plus_one = _signs(len(difference))
    hits = 0
    for start in range(0, len(signs), 8192):
        randomized = np.linalg.norm(signs[start:start + 8192] @ (difference / len(difference)), axis=1)
        hits += int(np.count_nonzero(randomized >= effect - 1e-14))
    return effect, (hits + plus_one) / (len(signs) + plus_one)


def _wide_mean(values: np.ndarray, frequencies, target):
    return values[..., _indices(frequencies, target, WIDE_OFFSETS)].mean(axis=-1)


def _indices(frequencies, center, offsets):
    return [frequencies.index(hz) for hz in sidebands(center, offsets)]


def _regions(channels, family):
    _, _, labels, named = FAMILIES[family]
    return [(label, required, [channels.index(ch) for ch in required] if set(required).issubset(channels) else None)
            for label, required in zip(labels, named, strict=True)]


def _cues(exact, frequencies, center, regions):
    raw = exact[..., frequencies.index(center)]
    wide = _wide_mean(exact, frequencies, center)
    close = exact[..., _indices(frequencies, center, CLOSE_OFFSETS)].mean(axis=-1)
    wide_corrected = raw - wide
    close_corrected = raw - close
    with np.errstate(divide="ignore", invalid="ignore"):
        sensor_snr = raw / wide
        shape = sensor_snr / np.linalg.norm(sensor_snr, axis=-1, keepdims=True)
        noise_power = np.mean(exact[..., _indices(frequencies, center, WIDE_OFFSETS)] ** 2, axis=(-2, -1))
        global_snr = 10 * np.log10(np.mean(raw ** 2, axis=-1) / noise_power)
    roi_values = [
        wide_corrected[..., index].mean(axis=-1) if index is not None else np.full(raw.shape[:2], np.nan)
        for _, _, index in regions
    ]
    features = {
        "normalized_snr_map": shape,
        "global_snr_db": global_snr,
        "roi_interaction_corrected_uv": roi_values[0] - roi_values[1],
        "roi_a_corrected_uv": roi_values[0],
        "roi_b_corrected_uv": roi_values[1],
    }
    amplitudes = {
        "raw": raw, "corrected": wide_corrected, "close_corrected": close_corrected,
        "wide_background": wide, "close_background": close,
    }
    return features, amplitudes


def _group_cases(records):
    yield _Group("before_ica", records, [pair.before_ica for _, pair in records])
    matched = [(participant, pair) for participant, pair in records if pair.after_ica is not None]
    if matched:
        before = [pair.before_ica for _, pair in matched]
        after = [pair.after_ica for _, pair in matched]
        yield _Group("matched_before_ica", matched, before)
        yield _Group("matched_after_ica", matched, after)
        yield _Group("ica_change", matched, before, after)


def _stack_exact(group, method, channels, spectra):
    return np.stack([
        source.exact[method][:, [participant.channel_names.index(ch) for ch in channels]]
        for (participant, _), source in zip(group.records, spectra, strict=True)
    ])


def _amps_stats_rows(values, names, attrs, *, infer=True):
    stats = _scalar_stats(values, max_t=True, infer=infer)
    return stats.rename(columns={
        "cue_a_mean": "cue_a_mean_uv", "cue_b_mean": "cue_b_mean_uv", "effect": "difference_uv",
        "ci95_low": "ci95_low_uv", "ci95_high": "ci95_high_uv",
    }).assign(**attrs, **names)


def _exact_tables(groups, chunks, family, selection, bands):
    codes, cue_names, _, _ = FAMILIES[family]
    for group in groups:
        common = set.intersection(*(set(participant.channel_names) for participant, _ in group.records))
        channels = [ch for ch in group.records[0][0].channel_names if ch in common]
        if not channels:
            continue
        regions = _regions(channels, family)
        n = len(group.records)
        for method in METHODS:
            exact = _stack_exact(group, method, channels, group.prior)
            after = _stack_exact(group, method, channels, group.after) if group.after else None
            for center in bands.targets:
                stats, amplitude = _cues(exact, bands.exact_hz, center, regions)
                if after is not None:
                    post_stats, post_amp = _cues(after, bands.exact_hz, center, regions)
                    stats = {key: post_stats[key] - value for key, value in stats.items()}
                    amplitude = {key: post_amp[key] - value for key, value in amplitude.items()}
                meta = dict(family=family, method=method, branch=group.branch, trial_selection=selection,
                            frequency_hz=center, n=n, cue_a=cue_names[0], cue_b=cue_names[1], n_sensors=len(channels))
                shape, probability = _shape_stats(stats["normalized_snr_map"])
                scalars = [name for name in stats if name != "normalized_snr_map"]
                values = np.stack([stats[name] for name in scalars], axis=-1)
                tests = _scalar_stats(values).assign(endpoint=scalars, unit=["dB", "µV", "µV", "µV"])
                shape_row = pd.DataFrame([{
                    "endpoint": "normalized_snr_map", "unit": "unit L2", "effect": shape, "p_value": probability,
                }])
                tests = pd.concat((shape_row, tests), ignore_index=True)
                tests["p_adjusted"] = _holm(tests["p_value"])
                chunks["Tests"].append(tests.assign(**meta))
                map_means = stats["normalized_snr_map"].mean(axis=0)
                chunks["Map Shape"].append(pd.DataFrame({
                    "electrode": channels,
                    "cue_a_mean": map_means[0],
                    "cue_b_mean": map_means[1],
                    "effect": map_means[0] - map_means[1],
                    **meta,
                }))

                participants = [record.participant_id for record, _ in group.records]
                for name in scalars:
                    value = stats[name]
                    chunks["Participant Endpoints"].append(pd.DataFrame({
                        "participant_id": participants, "endpoint": name,
                        "cue_a_value": value[:, 0], "cue_b_value": value[:, 1], "difference": value[:, 0] - value[:, 1],
                        **meta,
                    }))
                for measurement in ("raw", "corrected", "close_corrected"):
                    value = amplitude[measurement]
                    chunks["Electrodes"].append(_amps_stats_rows(value, {"electrode": channels}, dict(meta, amplitude=measurement)))
                    region_rows = [
                        value[..., indices].mean(axis=-1) if indices is not None else np.full((n, 2), np.nan)
                        for _, _, indices in regions
                    ]
                    frame = _scalar_stats(np.stack(region_rows, axis=-1))
                    frame["p_adjusted"] = _holm(frame["p_value"])
                    chunks["Regions"].append(frame.assign(
                        roi=[name for name, _, _ in regions],
                        electrodes=[";".join(required) for _, required, _ in regions],
                        roi_complete=[index is not None for _, _, index in regions],
                        amplitude=measurement, **meta,
                    ))
                # The paired summaries above always retain their common channel set.
                # Provide values with the actual per-cue direction so figures can use those same pairs.
                flattened = {key + "_uv": x.reshape(-1) for key, x in amplitude.items()}
                chunks["Cue Values"].append(pd.DataFrame({
                    "participant_id": np.repeat(participants, 2 * len(channels)),
                    "trigger_code": np.tile(np.repeat(codes, len(channels)), n),
                    "cue": np.tile(np.repeat(cue_names, len(channels)), n),
                    "electrode": np.tile(channels, 2 * n), **flattened, **meta,
                }))


def _focus_tables(groups, chunks, family, selection, bands):
    _, cue_names, _, _ = FAMILIES[family]
    freq = bands.focus_hz
    for group in groups:
        keys = set().union(*(record.focus for record in group.prior))
        for window, sensor, method in sorted(keys):
            key = window, sensor, method
            used = [i for i, record in enumerate(group.prior) if key in record.focus and (
                not group.after or key in group.after[i].focus
            )]
            if not used:
                continue
            values = np.stack([group.prior[i].focus[key] for i in used])
            if group.after:
                values = np.stack([group.after[i].focus[key] for i in used]) - values
            meta = dict(family=family, method=method, branch=group.branch, trial_selection=selection, sensor=sensor,
                        window=window, cue_a=cue_names[0], cue_b=cue_names[1], n=len(values))
            # Other branches retain their curve and targeted contrasts without repeating a dense search.
            scan = method == "single_trial" and group.branch == "before_ica"
            profile = _amps_stats_rows(values, {"frequency_hz": list(freq)}, meta, infer=scan)
            chunks["Focus Spectrum"].append(profile)
            for center in bands.targets:
                peak_pos = freq.index(center)
                peak = values[..., peak_pos]
                close = values[..., _indices(freq, center, CLOSE_OFFSETS)].mean(axis=-1)
                wide = _wide_mean(values, freq, center)
                contrasts = _scalar_stats(np.stack((peak, close, wide, peak - close, peak - wide), axis=-1))
                contrasts["p_adjusted"] = np.r_[
                    profile.loc[peak_pos, "p_adjusted"], np.nan, np.nan, _holm(contrasts["p_value"].iloc[3:]),
                ]
                chunks["Focus Contrasts"].append(contrasts.assign(
                    endpoint=["target", "close flanks", "wide flanks", "target minus close flanks", "target minus wide flanks"],
                    frequency_hz=center, **meta,
                ))


def _roi_metadata(roi):
    return dict(
        roi_pair=roi.name, left_label=roi.left_label, right_label=roi.right_label,
        left_channels=";".join(roi.left_channels), right_channels=";".join(roi.right_channels),
    )


def _roi_coverage(records, roi_pairs):
    rows = []
    for record in records:
        channels = set(record.channel_names)
        for roi in roi_pairs:
            missing_left = [channel for channel in roi.left_channels if channel not in channels]
            missing_right = [channel for channel in roi.right_channels if channel not in channels]
            for pair in record.pairs:
                rows.append(dict(
                    participant_id=record.participant_id, family=pair.family,
                    trial_selection=pair.trial_selection, complete_rois=not (missing_left or missing_right),
                    missing_left_channels=";".join(missing_left), missing_right_channels=";".join(missing_right),
                    before_ica_available=pair.before_ica is not None, matched_ica_available=pair.after_ica is not None,
                    **_roi_metadata(roi),
                ))
    return pd.DataFrame(rows, columns=ROI_COVERAGE_COLUMNS)


def _roi_group_spectra(group, roi, method, n_frequencies):
    """Select a custom pair without requiring unrelated sensors across the group."""
    requested = (roi.left_channels, roi.right_channels)
    required = set(roi.left_channels) | set(roi.right_channels)
    participant_ids = []
    spectra = []
    for index, (record, _) in enumerate(group.records):
        if not required.issubset(record.channel_names):
            continue
        participant_ids.append(record.participant_id)
        indices = [[record.channel_names.index(channel) for channel in labels] for labels in requested]
        data = group.prior[index].exact[method]
        if group.after is not None:
            data = group.after[index].exact[method] - data
        spectra.append(np.stack([data[:, positions].mean(axis=1) for positions in indices], axis=1))
    if not spectra:
        return participant_ids, np.empty((0, 2, 2, n_frequencies))
    return participant_ids, np.stack(spectra)


def _roi_contrasts(values):
    """Compute paired effects from a participant × cue × hemisphere array."""
    if not len(values):
        return pd.DataFrame({
            "contrast": ROI_CONTRASTS, "effect_uv": np.nan, "ci95_low_uv": np.nan,
            "ci95_high_uv": np.nan, "p_value": np.nan, "p_adjusted": np.nan, "n_positive": np.nan,
            **{f"{name}_mean_uv": np.nan for name in ROI_VALUES},
        })
    a_left, a_right, b_left, b_right = values.reshape(-1, 4).T
    positive = np.column_stack((a_left - a_right, a_left, a_right, a_left, b_left))
    negative = np.column_stack((b_left - b_right, b_left, b_right, a_right, b_right))
    frame = _scalar_stats(np.stack((positive, negative), axis=1))
    return frame.drop(columns=["cue_a_mean", "cue_b_mean"]).rename(columns={
        "effect": "effect_uv", "ci95_low": "ci95_low_uv", "ci95_high": "ci95_high_uv",
    }).assign(contrast=ROI_CONTRASTS, **{
        f"{name}_mean_uv": mean for name, mean in zip(ROI_VALUES, values.mean(axis=0).ravel(), strict=True)
    })


def _roi_tables(groups, chunks, family, selection, bands, roi_pairs):
    _, cue_names, _, _ = FAMILIES[family]
    n_frequencies = len(bands.exact_hz)
    for group in groups:
        for method in METHODS:
            spectra = [_roi_group_spectra(group, roi, method, n_frequencies) for roi in roi_pairs]
            for center in bands.targets:
                target = bands.exact_hz.index(center)
                panels = {"corrected": [], "raw": []}
                for roi, (participant_ids, roi_spectra) in zip(roi_pairs, spectra, strict=True):
                    raw = roi_spectra[..., target]
                    corrected = raw - _wide_mean(roi_spectra, bands.exact_hz, center)
                    meta = dict(
                        family=family, method=method, branch=group.branch, trial_selection=selection,
                        frequency_hz=center, cue_a=cue_names[0], cue_b=cue_names[1], **_roi_metadata(roi),
                    )
                    for amplitude, values in (("corrected", corrected), ("raw", raw)):
                        panel = dict(amplitude=amplitude, **meta)
                        n = len(participant_ids)
                        panels[amplitude].append(_roi_contrasts(values).assign(
                            n=n, n_missing_channels=len(group.records) - n, **panel,
                        ))
                        if n:
                            chunks["ROI Participant Values"].append(pd.DataFrame({
                                "participant_id": participant_ids, **panel,
                                **{f"{name}_uv": values.reshape(-1, 4)[:, v] for v, name in enumerate(ROI_VALUES)},
                            }))
                for frames in panels.values():
                    comparisons = pd.concat(frames, ignore_index=True)
                    comparisons["p_adjusted"] = _holm(comparisons["p_value"])
                    chunks["ROI Comparisons"].append(comparisons)


def build_tables(participants: list[AttentionParticipant], options: AttentionOptions) -> dict[str, pd.DataFrame]:
    chunks = {name: [] for name in TABLE_NAMES}
    if options.roi_pairs:
        chunks.update({"ROI Comparisons": [], "ROI Participant Values": []})
    bands = attention_bands(options)
    records = sorted(participants, key=lambda x: x.participant_id)
    if len({record.participant_id for record in records}) != len(records):
        raise ValueError("Attention requires unique participant IDs.")
    groups = {}
    reviews, audit = [], []
    for record in records:
        if record.bands != bands:
            raise ValueError(f"{record.participant_id} is incompatible with the selected attention frequencies.")
        audit.append({
            "participant_id": record.participant_id, "ica_status": record.ica_status,
            "paired_ica_available": any(pair.after_ica is not None for pair in record.pairs),
            "analysis_window_sec": record.analysis_window_sec,
        })
        for pair in record.pairs:
            reviews.append({
                "participant_id": record.participant_id, "family": pair.family, "trial_selection": pair.trial_selection,
                "cue_a_complete_trials": pair.available_counts[0], "cue_b_complete_trials": pair.available_counts[1],
                "cue_a_selected_trials": pair.selected_counts[0], "cue_b_selected_trials": pair.selected_counts[1],
                "reserved_onset_samples": ";".join(map(str, pair.reserved_onsets)), "sampling_rate_hz": record.sampling_rate_hz,
                "explanation": pair.note,
            })
            if pair.before_ica is not None:
                groups.setdefault((pair.family, pair.trial_selection), []).append((record, pair))
    for (family, selection), paired in sorted(groups.items()):
        cases = list(_group_cases(paired))
        _exact_tables(cases, chunks, family, selection, bands)
        _focus_tables(cases, chunks, family, selection, bands)
        if options.roi_pairs:
            _roi_tables(cases, chunks, family, selection, bands, options.roi_pairs)
    tables = {name: pd.concat(tables, ignore_index=True) for name, tables in chunks.items() if tables}
    tables["Trial Selection"] = pd.DataFrame(reviews, columns=(
        "participant_id", "family", "trial_selection", "cue_a_complete_trials", "cue_b_complete_trials",
        "cue_a_selected_trials", "cue_b_selected_trials", "reserved_onset_samples", "sampling_rate_hz", "explanation",
    ))
    tables["ICA Audit"] = pd.DataFrame(audit, columns=("participant_id", "ica_status", "paired_ica_available", "analysis_window_sec"))
    if options.roi_pairs:
        tables["ROI Coverage"] = _roi_coverage(records, options.roi_pairs)
    return tables
