"""Export the standard SSSEP figures from the saved paired-analysis workbook."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from textwrap import fill

import mne
import numpy as np
import pandas as pd

from sssep_batch.analysis.plotting import plt, reserve_plot_path
from sssep_batch.analysis.workbook import read_attention_tables
from sssep_batch.config import MONTAGE_NAME

METHOD_LABELS = {"single_trial": "Single-trial amplitude", "cue_locked": "Cue-locked amplitude"}
SELECTION_LABELS = {"held_out": "Held-out trials", "balanced_all_trials": "Balanced complete trials"}
BRANCH_LABELS = {"before_ica": "Before ICA", "matched_before_ica": "Before ICA", "matched_after_ica": "After ICA"}
CUE_COLORS = ("#126d96", "#af4627")
GROUP_FFT_ELECTRODE = "Group FFT figure electrode"


@dataclass(frozen=True)
class AttentionFiguresResult:
    paths: tuple[Path, ...]
    warnings: tuple[str, ...]


def _cohort_title(data: pd.DataFrame) -> str:
    first = data.iloc[0]
    return (
        f"{first.cue_a} vs {first.cue_b} · "
        f"{SELECTION_LABELS[first.trial_selection]} · {BRANCH_LABELS[first.branch]}"
    )


def _scalp_maps(figure, data: pd.DataFrame, montage, *, normalized: bool = False) -> None:
    frequency = data.iloc[0].frequency_hz
    figure.suptitle(f"{_cohort_title(data)}  |  {frequency:g} Hz", fontweight="bold")
    axes = figure.subplots(len(METHOD_LABELS), 3, squeeze=False)
    cue_columns = ["cue_a_mean", "cue_b_mean"] if normalized else ["cue_a_mean_uv", "cue_b_mean_uv"]
    effect_column = "effect" if normalized else "difference_uv"
    color_label = "L2-normalized SNR" if normalized else "Background-corrected amplitude (µV)"
    valid = data.dropna(subset=[effect_column, *cue_columns])
    valid = valid[valid["electrode"].isin(montage.ch_names)]
    if valid.empty:
        raise ValueError("No finite scalp values have BioSemi64 coordinates.")
    paired_max = max(float(valid[cue_columns].abs().to_numpy().max()), 1e-9)
    effect_max = max(float(valid[effect_column].abs().max()), 1e-9)
    drew = False
    for row, (method, label) in zip(axes, METHOD_LABELS.items(), strict=True):
        values = valid[valid["method"] == method]
        if len(values) < 4:
            for axis in row:
                axis.set_axis_off()
            row[1].text(.5, .5, f"{label}\nScalp map unavailable", ha="center")
            continue
        first = values.iloc[0]
        info = mne.create_info(values["electrode"].tolist(), 256, ch_types="eeg")
        info.set_montage(montage)
        for index, (axis, column, caption) in enumerate(zip(
            row, (*cue_columns, effect_column),
            (first.cue_a, first.cue_b, f"{first.cue_a} − {first.cue_b}"), strict=True,
        )):
            is_difference = index == 2
            limit = effect_max if is_difference else paired_max
            marked = values["p_adjusted"].lt(.05).to_numpy() if is_difference and not normalized else None
            diverging = is_difference or not normalized
            image, _ = mne.viz.plot_topomap(
                values[column].to_numpy(), info, axes=axis, show=False, sensors=True,
                contours=0, cmap="RdBu_r" if diverging else "viridis",
                vlim=(-limit if diverging else 0, limit), mask=marked,
                mask_params={"marker": "o", "markerfacecolor": "white",
                             "markeredgecolor": "black", "markersize": 5},
            )
            axis.set_title(f"{caption}\n{label}, n={first.n}")
            if index != 0:
                figure.colorbar(
                    image, ax=[row[0], axis] if index == 1 else axis, shrink=.73,
                    label=color_label,
                )
        drew = True
    if not drew:
        raise ValueError("At least four mapped electrodes are needed for a scalp map.")
    note = (
        "These maps show the values used in the whole-scalp shape test."
        if normalized else "White markers indicate electrode-wise max-t adjusted p < .05."
    )
    figure.supxlabel(note, fontsize=9)


def _focus_curves(figure, data: pd.DataFrame, targets: tuple[float, ...]) -> None:
    first = data.iloc[0]
    figure.suptitle(f"{_cohort_title(data)}  |  {first.sensor}", fontweight="bold")
    axes = figure.subplots(len(METHOD_LABELS), 2, sharex=True, squeeze=False)
    for row, (method, label) in zip(axes, METHOD_LABELS.items(), strict=True):
        curves = data[data["method"] == method]
        for window, linestyle in (("rectangular", "-"), ("hann", "--")):
            curve = curves[curves["window"] == window].sort_values("frequency_hz")
            if curve.empty:
                continue
            frequency = curve["frequency_hz"]
            for color, cue, column in zip(
                CUE_COLORS, (first.cue_a, first.cue_b), ("cue_a_mean_uv", "cue_b_mean_uv"), strict=True
            ):
                row[0].plot(frequency, curve[column], linestyle, color=color, label=f"{cue} · {window}")
            row[1].plot(frequency, curve["difference_uv"], linestyle, color="#373943", label=window.capitalize())
            if window == "rectangular":
                low, high = curve["ci95_low_uv"], curve["ci95_high_uv"]
                if (low.notna() & high.notna()).any():
                    row[1].fill_between(
                        frequency, low.astype(float), high.astype(float),
                        color="#373943", alpha=.16, label="Pointwise 95% CI",
                    )
                marked = curve["p_adjusted"].lt(.05)
                if marked.any():
                    row[1].scatter(
                        frequency[marked], curve.loc[marked, "difference_uv"],
                        s=13, color="#373943", label="Max-t adjusted p < .05",
                    )
        for axis in row:
            for target in targets:
                axis.axvline(target, color="#797d85", linewidth=.8, linestyle=":")
            axis.set_title(label)
            axis.grid(axis="y", alpha=.2)
        row[0].set_ylabel("Cue mean (µV)")
        row[1].set_ylabel(f"{first.cue_a} − {first.cue_b} (µV)")
        row[1].axhline(0, color="#797d85", linewidth=.8)
    for column in axes.T:
        handles, labels = column[0].get_legend_handles_labels()
        if handles:
            column[0].legend(handles, labels, frameon=False, fontsize=8)
        column[-1].set_xlabel("Frequency (Hz)")


def _effect_points(axis, data: pd.DataFrame, title: str, units: str, label) -> None:
    rows = data.dropna(subset=["effect"]).reset_index(drop=True)
    axis.set_title(title, loc="left", fontweight="bold")
    axis.set_xlabel(units)
    if rows.empty:
        axis.text(.5, .5, "Unavailable", transform=axis.transAxes, ha="center")
        axis.set_yticks([])
        return
    for index, row in rows.iterrows():
        color = "#126d96" if row.branch == "matched_after_ica" else "#5c5450"
        axis.plot(row.effect, index, "o", color=color, markersize=5)
        if pd.notna(row.ci95_low) and pd.notna(row.ci95_high):
            axis.hlines(index, row.ci95_low, row.ci95_high, color=color)
    axis.axvline(0, color="#777c85", linewidth=.8, linestyle=":")
    axis.set_yticks(np.arange(len(rows)), [label(row) for row in rows.itertuples()])
    axis.invert_yaxis()
    axis.grid(axis="x", alpha=.2)


def _pair_effects(figure, tests: pd.DataFrame, regions: pd.DataFrame, frequency: float) -> None:
    figure.suptitle(f"{_cohort_title(tests)}  |  {frequency:g} Hz", fontweight="bold")
    axes = figure.subplots(1, 2)
    _effect_points(
        axes[0], regions, "Regional amplitude", "Cue difference (µV)",
        lambda row: f"{row.roi} · {METHOD_LABELS[row.method]}",
    )
    _effect_points(
        axes[1], tests[tests["endpoint"] == "global_snr_db"], "Whole-scalp SNR", "Cue difference (dB)",
        lambda row: METHOD_LABELS[row.method],
    )
    figure.supxlabel("Horizontal intervals show paired 95% confidence intervals.", fontsize=9)


def _ica_comparison(figure, tests: pd.DataFrame, focal: pd.DataFrame) -> None:
    first = tests.iloc[0]
    figure.suptitle(
        f"{first.cue_a} vs {first.cue_b} · ICA sensitivity  |  {first.frequency_hz:g} Hz",
        fontweight="bold",
    )
    axes = figure.subplots(1, 2)

    def row_label(row):
        return f"{BRANCH_LABELS[row.branch]} · {METHOD_LABELS[row.method]} (n={row.n})"

    _effect_points(
        axes[0], tests[tests["endpoint"] == "global_snr_db"],
        "Whole-scalp SNR", "Cue difference (dB)", row_label,
    )
    _effect_points(
        axes[1], focal, "Focus electrode, target minus nearby frequencies",
        "Cue difference (µV)", row_label,
    )
    figure.supxlabel(
        f"{SELECTION_LABELS[first.trial_selection]} · Same recordings and trials in each ICA comparison",
        fontsize=9,
    )


def _group_fft(figure, data: pd.DataFrame, channel: str) -> None:
    amplitude = f"{channel}_mean_amplitude_uv"
    counts = f"{channel}_n_participants"
    if amplitude not in data or not data[amplitude].notna().any():
        raise ValueError(f"The selected electrode {channel} has no group FFT values.")
    figure.suptitle(f"All-trial group FFT at {channel}", fontweight="bold")
    axes = figure.subplots(2, 1, sharex=True)
    for axis, codes in zip(axes, ((11, 12), (21, 22)), strict=True):
        for color, code in zip(CUE_COLORS, codes, strict=True):
            cue = data[data["trigger_code"].eq(code)].dropna(subset=[amplitude])
            if cue.empty:
                continue
            row = cue.iloc[0]
            axis.plot(cue["frequency_hz"], cue[amplitude], color=color,
                      label=f"{row.trigger_label} (n={int(row[counts])})")
            axis.set_xlim(row.plot_fmin_hz, row.plot_fmax_hz)
        axis.set_ylabel("Amplitude (µV)")
        if axis.lines:
            markers = data[data["trigger_code"].isin(codes)]["target_hz"].dropna().unique()
            for index, marker in enumerate(markers):
                axis.axvline(marker, color="#797d85", linewidth=.8, linestyle=":",
                             label="TENS Unit Stimulation Frequency" if index == 0 else None)
            axis.legend(frameon=False, fontsize=8)
        else:
            axis.text(.5, .5, "No spectrum available", transform=axis.transAxes, ha="center")
        axis.grid(axis="y", alpha=.2)
    axes[-1].set_xlabel("Frequency (Hz)")


def _roi_pair_figure(figure, data: pd.DataFrame) -> None:
    first = data.iloc[0]
    panels = []
    for frequency, rows in data.groupby("frequency_hz", sort=True):
        after = rows[rows["branch"].eq("matched_after_ica")]
        chosen = after if not after.empty else rows[rows["branch"].eq("before_ica")]
        if not chosen.empty:
            panels.append((frequency, chosen))
    figure.suptitle(
        f"{first.roi_pair}\n{first.cue_a} vs {first.cue_b} · {SELECTION_LABELS[first.trial_selection]}",
        fontweight="bold",
    )
    axes = figure.subplots(len(panels), 2, squeeze=False, gridspec_kw={"width_ratios": [1, 1.3]})
    for (frequency, chosen), (means, effects) in zip(panels, axes, strict=True):
        corrected = chosen[chosen["amplitude"].eq("corrected")]
        interaction = corrected[corrected["contrast"].eq("cue_by_roi")].iloc[0]
        means.plot(
            (0, 1), (interaction.cue_a_left_mean_uv, interaction.cue_a_right_mean_uv),
            "o-", color=CUE_COLORS[0], label=interaction.cue_a,
        )
        means.plot(
            (0, 1), (interaction.cue_b_left_mean_uv, interaction.cue_b_right_mean_uv),
            "s--", color=CUE_COLORS[1], label=interaction.cue_b,
        )
        means.set_title(f"{frequency:g} Hz · {BRANCH_LABELS[interaction.branch]} · n={interaction.n}")
        means.set_xticks((0, 1), (fill(first.left_label, 22), fill(first.right_label, 22)))
        means.set_xlim(-.28, 1.28)
        means.set_ylabel("Background-corrected amplitude (µV)")
        means.axhline(0, color="#777c85", linewidth=.7, linestyle=":")
        means.grid(axis="y", alpha=.2)
        means.legend(frameon=False, fontsize=8)
        raw_interaction = chosen[chosen["amplitude"].eq("raw") & chosen["contrast"].eq("cue_by_roi")]
        contrast_labels = {
            "cue_by_roi": "Cue × ROI",
            "left_roi_cue_difference": "Left ROI · cue difference",
            "right_roi_cue_difference": "Right ROI · cue difference",
            "cue_a_left_minus_right": f"{first.cue_a} · left minus right",
            "cue_b_left_minus_right": f"{first.cue_b} · left minus right",
        }

        def describe(row):
            label = contrast_labels[row.contrast]
            if row.amplitude == "raw":
                label += " (raw)"
            if pd.notna(row.p_adjusted):
                label += f" · p={row.p_adjusted:.3g}"
            return label

        _effect_points(
            effects, pd.concat((corrected, raw_interaction)).rename(columns={
                "effect_uv": "effect", "ci95_low_uv": "ci95_low", "ci95_high_uv": "ci95_high",
            }),
            "Paired contrasts", "Difference (µV)", describe,
        )
    figure.supxlabel(
        "Intervals show paired 95% confidence intervals. Displayed p values are Holm-adjusted within each amplitude definition.",
        fontsize=8,
    )


def generate_attention_figures(workbook: Path, destination: Path) -> AttentionFiguresResult:
    """Write the cohort, frequency, scalp, and matched ICA figures without recalculation."""
    tables = read_attention_tables(
        workbook, names=(
            "Read Me", "Tests", "Electrodes", "Regions", "Map Shape",
            "Focus Spectrum", "Focus Contrasts", "Group FFT", "ROI Comparisons",
        )
    )
    tests = tables.get("Tests")
    group_fft = tables.get("Group FFT")
    roi_comparisons = tables.get("ROI Comparisons")
    has_pairs = tests is not None and not tests.empty
    if roi_comparisons is not None and not roi_comparisons.empty:
        roi_comparisons = roi_comparisons.query(
            "method == 'single_trial' and n > 0 and branch in ['matched_after_ica', 'before_ica']"
        )
    has_roi = roi_comparisons is not None and not roi_comparisons.empty
    if not has_pairs and not has_roi and (group_fft is None or group_fft.empty):
        raise ValueError("This workbook contains no group FFT or paired attention results to plot.")
    electrodes = tables.get("Electrodes", pd.DataFrame())
    regions = tables.get("Regions", pd.DataFrame())
    map_shape = tables.get("Map Shape", pd.DataFrame())
    spectrum = tables.get("Focus Spectrum", pd.DataFrame())
    focus_tests = tables.get("Focus Contrasts", pd.DataFrame())
    montage = mne.channels.make_standard_montage(MONTAGE_NAME)
    paths: list[Path] = []
    warnings: list[str] = []

    def save(name, size, draw, *args, **kwargs):
        figure = plt.figure(figsize=size, layout="constrained")
        path = None
        try:
            draw(figure, *args, **kwargs)
            path = reserve_plot_path(destination, name)
            figure.savefig(path, dpi=160)
            paths.append(path)
        except Exception as exc:
            if path is not None:
                try:
                    path.unlink(missing_ok=True)
                except OSError as cleanup:
                    warnings.append(f"Could not remove {path.name} — {cleanup}")
            warnings.append(f"{name} — {exc}")
        finally:
            plt.close(figure)

    if group_fft is not None and not group_fft.empty:
        overview = tables["Read Me"].set_index("Topic")["Details"]
        electrode = overview.get(GROUP_FFT_ELECTRODE, "Cz")
        save(f"All-trial group FFT - {electrode}", (10, 6.4), _group_fft, group_fft, electrode)

    if has_roi:
        for (pair, family, selection), subset in roi_comparisons.groupby(
            ["roi_pair", "family", "trial_selection"], sort=False,
        ):
            rows = subset["frequency_hz"].nunique()
            name = f"ROI - {pair} - Family {family} - {SELECTION_LABELS[selection]}"
            save(name, (12, 1.2 + 3.2 * rows), _roi_pair_figure, subset)

    cohorts = tests.groupby(["family", "trial_selection"], sort=False) if has_pairs else ()
    for (family, selection), cohort in cohorts:
        stem = f"Family {family} - {SELECTION_LABELS[selection]}"
        electrode_cohort = electrodes.query("family == @family and trial_selection == @selection")
        region_cohort = regions.query("family == @family and trial_selection == @selection")
        shape_cohort = map_shape if map_shape.empty else map_shape.query(
            "family == @family and trial_selection == @selection"
        )
        targets = tuple(cohort["frequency_hz"].drop_duplicates())
        baseline = cohort[cohort["branch"] == "before_ica"]
        matched = cohort[cohort["branch"].isin(("matched_before_ica", "matched_after_ica"))]
        focus_cohort = spectrum if spectrum.empty else spectrum.query(
            "family == @family and trial_selection == @selection "
            "and branch in ['before_ica', 'matched_after_ica']"
        )
        if not focus_cohort.empty:
            for (sensor, branch), sensor_curves in focus_cohort.groupby(["sensor", "branch"], sort=False):
                tag = BRANCH_LABELS[branch].lower()
                save(f"{stem} - {sensor} spectrum {tag}", (10, 6.4), _focus_curves, sensor_curves, targets)
        for target in targets:
            prefix = f"{stem} - {target:g} Hz"
            matched_target = matched[matched["frequency_hz"] == target]
            for branch, branch_tests in (
                ("matched_after_ica", matched_target), ("before_ica", baseline),
            ):
                tested = branch_tests.query("frequency_hz == @target and branch == @branch")
                if tested.empty:
                    continue
                tag = BRANCH_LABELS[branch].lower()
                topography = electrode_cohort.query(
                    "frequency_hz == @target and branch == @branch and amplitude == 'corrected'"
                )
                regional = region_cohort.query(
                    "frequency_hz == @target and branch == @branch and amplitude == 'corrected'"
                )
                save(f"{prefix} - Amplitude maps {tag}", (11, 7.4), _scalp_maps, topography, montage)
                save(f"{prefix} - Amplitude and SNR {tag}", (12, 4.6), _pair_effects, tested, regional, target)
                if not shape_cohort.empty:
                    shape = shape_cohort.query("frequency_hz == @target and branch == @branch")
                    if not shape.empty:
                        save(f"{prefix} - Normalized SNR maps {tag}", (11, 7.4), _scalp_maps,
                             shape, montage, normalized=True)
            if matched_target.empty:
                continue
            focal = pd.DataFrame(columns=["effect"])
            if not focus_tests.empty:
                focal = focus_tests.query(
                    "family == @family and trial_selection == @selection and frequency_hz == @target "
                    "and window == 'rectangular' and endpoint == 'target minus close flanks' "
                    "and branch in ['matched_before_ica', 'matched_after_ica']"
                )
                if not focal.empty:
                    sensor = next(
                        (name for name in focal["sensor"] if not name.endswith(" local")),
                        focal.iloc[0].sensor,
                    )
                    focal = focal[focal["sensor"] == sensor]
            save(f"{prefix} - ICA comparison", (12, 4.6), _ica_comparison, matched_target, focal)

    if not paths:
        raise ValueError("No figures could be written.\n" + "\n".join(warnings))
    if not has_pairs and not has_roi:
        warnings.append("The workbook contains no paired attention results.")
    return AttentionFiguresResult(tuple(paths), tuple(warnings))
