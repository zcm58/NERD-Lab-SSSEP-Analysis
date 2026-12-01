"""Write and reopen the attention workbook without holding FFT sheets in memory."""

from __future__ import annotations

import csv
import math
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from collections.abc import Iterable, Mapping, Sequence

import numpy as np
import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

EXCEL_ROWS = 1_048_576
READ_ME = "Read Me"
PARTICIPANT_FFT = "Participant FFT"
GROUP_FFT = "Group FFT"
FFT_METADATA_NUMERIC = {
    "trigger_code", "target_hz", "usable_epochs", "fft_schema_version", "sampling_rate_hz",
    "analysis_window_sec", "epoch_window_sec", "fft_crop_start_sec", "fft_crop_end_sec",
    "plot_fmin_hz", "plot_fmax_hz", "frequency_hz", "participant_count",
}
HEADER_FILL = PatternFill(fill_type="solid", fgColor="165263")
HEADER_FONT = Font(bold=True, color="FFFFFF")
OVERVIEW_ALIGNMENT = Alignment(vertical="center", wrap_text=True)
ROI_SHEETS = ("ROI Comparisons", "ROI Participant Values", "ROI Coverage")


def _read_me(tables: Mapping[str, pd.DataFrame], metadata: Mapping[str, object]) -> Iterable[tuple[str, object]]:
    yield "Workbook", "SSSEP attention analysis"
    yield from metadata.items()
    yield "Cue order, family 1", "Left hand minus right hand while both hands were stimulated."
    yield "Cue order, family 2", "Right hand minus right ankle while both sites were stimulated."
    yield "Amplitude units", "Microvolts unless the test column specifies dB or unit L2."
    yield "Spectral estimates", "Single trial averages the Fourier magnitudes. Cue locked takes the magnitude after averaging trials."
    yield "Background", "Corrected subtracts 12 wide symmetric sidebands. Close corrected subtracts the four close sidebands."
    yield "Inference", "Test rows use participant-paired label swaps and Holm within each five-endpoint set."
    yield "Electrode and frequency tests", "Adjusted p is max-|t| across the tested electrodes or displayed focus frequencies. Dense searches use the uncleaned single-trial branch."
    yield "Focus contrasts", "The dense search adjusts target p across the profile. The two target-minus-flank tests use a separate Holm adjustment in every branch."
    yield "Region tests", "Regional cue differences use Holm within the two regions for each amplitude definition."
    yield "Map Shape", "Each participant's electrode SNR map is divided by its L2 norm before cue maps are averaged. The Tests sheet gives the joint shape test."
    yield "Trials", "Held-out and balanced all-trial recordings are summarized separately. One participant has descriptive values only."
    yield "ICA change", "The paired change is the cue contrast after ICA minus the cue contrast before ICA in the same participants."
    yield "Limits", "Scalp EEG and ocular ICA alone cannot identify the source of a spectral peak."
    if PARTICIPANT_FFT in tables or GROUP_FFT in tables:
        yield "FFT", "The FFT sheets store the all-trial, mean-waveform FFT for the selected processing method."
    roi = tables.get("ROI Comparisons")
    if roi is not None and not roi.empty:
        yield "Custom ROI comparisons", (
            "Electrodes are averaged within each region and participant. A recording needs every "
            "electrode from both regions to contribute. See ROI Coverage for exclusions."
        )
        yield "ROI contrast", (
            "The cue-by-ROI contrast is the left-minus-right difference under cue A minus the "
            "same difference under cue B. Adjusted p values use Holm across the five contrasts "
            "and selected ROI pairs within each analysis panel."
        )
        yield from _roi_overview(roi)

    tests = tables.get("Tests")
    if tests is None or tests.empty:
        yield "Standard attention tests", "No standard scalp, regional, or whole-scalp tests were available."
        return
    shown = tests[tests["method"] == "single_trial"]
    regions = tables.get("Regions")
    focus = tables.get("Focus Contrasts")
    for (family, frequency, selection), rows in shown.groupby(["family", "frequency_hz", "trial_selection"], sort=True):
        label = f"Family {family} · {frequency:g} Hz · {selection.replace('_', ' ')}"
        cleaned = rows[rows["branch"].eq("matched_after_ica")]
        uncleaned = rows[rows["branch"].eq("before_ica")]
        if not cleaned.empty:
            yield label, (
                f"After ocular ICA: {_test_summary(cleaned)} Recordings without usable ICA are excluded here."
            )
            yield f"{label} · sensitivity", f"Full cohort before ocular ICA: {_test_summary(uncleaned)}"
        elif not uncleaned.empty:
            yield label, f"Pre-ICA only: {_test_summary(uncleaned)} No usable paired ICA values were available."
        branch = "matched_after_ica" if not cleaned.empty else "before_ica"
        subset = (
            "family == @family and frequency_hz == @frequency and trial_selection == @selection "
            "and method == 'single_trial' and branch == @branch"
        )
        if regions is not None:
            regional = regions.query(subset + " and amplitude == 'corrected'")
            for row in regional.dropna(subset=["cue_a_mean", "cue_b_mean"]).itertuples():
                yield f"{label} · {row.roi}", _cue_means(row, "Background-corrected")
        if focus is not None:
            centers = focus.query(subset + " and window == 'rectangular' and endpoint == 'target'")
            for row in centers.dropna(subset=["cue_a_mean", "cue_b_mean"]).itertuples():
                yield f"{label} · {row.sensor}", _cue_means(row, "Raw")


def _cue_means(row, quantity: str) -> str:
    return (
        f"{quantity} amplitude was {row.cue_a_mean:.4g} µV for the {row.cue_a.lower()} cue "
        f"and {row.cue_b_mean:.4g} µV for the {row.cue_b.lower()} cue "
        f"(paired difference {row.effect:+.4g} µV)."
    )


def _roi_overview(table: pd.DataFrame) -> Iterable[tuple[str, str]]:
    shown = table.query(
        "method == 'single_trial' and amplitude == 'corrected' and contrast == 'cue_by_roi'"
    )
    keys = ["roi_pair", "family", "frequency_hz", "trial_selection"]
    for (pair, family, hz, selection), rows in shown.groupby(keys, sort=False):
        topic = f"{pair} · Family {family} · {hz:g} Hz · {selection.replace('_', ' ')}"
        eligible = rows[rows["n"].gt(0)]
        after = eligible[eligible["branch"].eq("matched_after_ica")]
        chosen = after if not after.empty else eligible[eligible["branch"].eq("before_ica")]
        if chosen.empty:
            yield topic, "No paired recordings had every electrode in both regions."
            continue
        row = chosen.iloc[0]
        branch = "After ocular ICA" if row.branch == "matched_after_ica" else "Before ocular ICA"
        text = (
            f"{branch}, n={row.n}. For {row.cue_a.lower()}, left {row.cue_a_left_mean_uv:.4g} µV "
            f"and right {row.cue_a_right_mean_uv:.4g} µV. For {row.cue_b.lower()}, "
            f"left {row.cue_b_left_mean_uv:.4g} µV and right {row.cue_b_right_mean_uv:.4g} µV."
        )
        if pd.notna(row.p_adjusted):
            text += f" Cue-by-ROI difference {row.effect_uv:+.4g} µV, adjusted p={row.p_adjusted:.4g}."
        yield topic, text


def _test_summary(rows: pd.DataFrame) -> str:
    if rows.empty:
        return "No paired recordings."
    message = f"{int(rows['n'].max())} paired recordings."
    probability = rows["p_adjusted"].min()
    if pd.notna(probability):
        return f"{message} Smallest adjusted p among the five endpoints is {probability:.4g}."
    return f"{message} Values are descriptive."


def _literal(cell, value):
    # openpyxl otherwise interprets supplied strings starting with "=" as formulas.
    cell.value = value
    if isinstance(value, str) and value.startswith("="):
        cell.data_type = "s"
    return cell


def _value(sheet, value):
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (tuple, list, dict)):
        return str(value)
    if isinstance(value, str) and value.startswith("="):
        return _literal(WriteOnlyCell(sheet), value)
    return value


def _sheet(workbook, title: str, headers: Sequence[str]):
    worksheet = workbook.create_sheet(title)
    worksheet.freeze_panes = "A2"
    worksheet.sheet_properties.tabColor = "165263" if title == READ_ME else "AAC5CB"
    for index, label in enumerate(headers, 1):
        width = min(35, max(13, len(label) + 3))
        if title == READ_ME:
            width = 51 if label == "Topic" else 112
        elif label in {"explanation", "ica_status", "ica_reason", "missing_left_channels", "missing_right_channels"}:
            width = 58
        worksheet.column_dimensions[get_column_letter(index)].width = width
    top = []
    for value in headers:
        cell = _literal(WriteOnlyCell(worksheet), value)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center", wrap_text=False)
        top.append(cell)
    worksheet.append(top)
    return worksheet


def _write_rows(workbook, title, header, rows, *, row_limit):
    if not 2 <= row_limit <= EXCEL_ROWS:
        raise ValueError("A worksheet row limit must make room for a header and at least one data row.")
    section, count = 1, 1
    worksheet = _sheet(workbook, title, header)
    for row in rows:
        if count == row_limit:
            worksheet.auto_filter.ref = f"A1:{get_column_letter(len(header))}{count}"
            section += 1
            worksheet = _sheet(workbook, f"{title} {section}", header)
            count = 1
        if title == READ_ME:
            preview_words = max(math.ceil(len(str(row[0])) / 43), math.ceil(len(str(row[1])) / 102))
            worksheet.row_dimensions[count + 1].height = 16 * max(1, preview_words)
            cells = [_literal(WriteOnlyCell(worksheet), value) for value in row]
            for cell in cells:
                cell.alignment = OVERVIEW_ALIGNMENT
        else:
            cells = [_value(worksheet, value) for value in row]
        worksheet.append(cells)
        count += 1
    worksheet.auto_filter.ref = f"A1:{get_column_letter(len(header))}{count}"


def _fft_values(row, header):
    parsed = []
    for name, value in zip(header, row, strict=True):
        if value == "":
            value = None
        elif name in FFT_METADATA_NUMERIC or name.endswith(("_amplitude_uv", "_participant_count", "_n_participants")):
            value = float(value)
            if name in {"trigger_code", "usable_epochs", "fft_schema_version", "participant_count"} \
               or name.endswith(("_participant_count", "_n_participants")):
                value = int(value)
        parsed.append(value)
    return parsed


def _write_fft(workbook, sheet_name, source, *, row_limit):
    with Path(source).open("r", newline="", encoding="utf-8-sig") as file:
        values = csv.reader(file)
        header = next(values, None)
        if not header or len(header) != len(set(header)):
            raise ValueError(f"The FFT source has an empty or duplicate header: {source}")
        _write_rows(
            workbook, sheet_name, header, (_fft_values(row, header) for row in values if row), row_limit=row_limit,
        )


def write_attention_workbook(
    path: str | Path,
    tables: Mapping[str, pd.DataFrame],
    *,
    participant_fft_csv: str | Path | None = None,
    group_fft_csv: str | Path | None = None,
    metadata: Mapping[str, object] | None = None,
    row_limit: int = EXCEL_ROWS,
) -> Path:
    """Publish a new workbook atomically. Each split worksheet keeps its header."""
    output = Path(path)
    if output.suffix.lower() != ".xlsx":
        raise ValueError("The attention workbook path must use the .xlsx extension.")
    if output.exists():
        raise FileExistsError(f"The attention workbook already exists: {output}")
    sources = {
        name: source for name, source in ((PARTICIPANT_FFT, participant_fft_csv), (GROUP_FFT, group_fft_csv))
        if source is not None
    }
    if set(tables) & ({READ_ME} | sources.keys()):
        raise ValueError("Attention tables must use separate names from the overview and separately supplied FFT files.")
    workbook = Workbook(write_only=True)
    overview = dict.fromkeys(sources)
    overview.update(tables)
    _write_rows(workbook, READ_ME, ("Topic", "Details"), _read_me(overview, metadata or {}), row_limit=EXCEL_ROWS)
    sheet_order = [name for name in ROI_SHEETS if name in tables]
    sheet_order.extend(name for name in tables if name not in ROI_SHEETS)
    for name in sheet_order:
        table = tables[name]
        if len(table.columns):
            if len(name) > 25 or len(set(table.columns)) != len(table.columns):
                raise ValueError(f"Invalid attention table name or duplicate header: {name}")
            _write_rows(workbook, name, list(table.columns), table.itertuples(index=False, name=None), row_limit=row_limit)
    for name, source in sources.items():
        _write_fft(workbook, name, source, row_limit=row_limit)

    with NamedTemporaryFile(dir=output.parent, prefix=".sssep_attention_", suffix=".xlsx", delete=False) as temporary:
        staged = Path(temporary.name)
    reserved = False
    try:
        workbook.save(staged)
        # Reserve the destination without overwriting results from another writer.
        with output.open("xb"):
            pass
        reserved = True
        os.replace(staged, output)
    except BaseException:
        if reserved:
            output.unlink(missing_ok=True)
        raise
    finally:
        staged.unlink(missing_ok=True)
    return output


def _sheet_groups(names: Sequence[str]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    available = set(names)
    for name in names:
        part = re.fullmatch(r"(.+) ([2-9]|[1-9]\d+)", name)
        key = part[1] if part and part[1] in available else name
        grouped.setdefault(key, []).append(name)
    return grouped


def read_attention_tables(
    path: str | Path, names: Iterable[str] | None = None,
) -> dict[str, pd.DataFrame]:
    """Load requested named tables for later figures, joining split sheets in order."""
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        groups = _sheet_groups(workbook.sheetnames)
        if READ_ME not in groups:
            raise ValueError("This workbook does not contain an SSSEP attention overview.")
        wanted = set(names) if names is not None else set(groups)
        result = {}
        for name, partitions in groups.items():
            if name not in wanted:
                continue
            header = None
            records = []
            for part in partitions:
                rows = workbook[part].iter_rows(values_only=True)
                current_header = next(rows, None)
                if header is None:
                    header = current_header
                if current_header != header:
                    raise ValueError(f"Workbook sheet {part!r} has an inconsistent table header.")
                records.extend(rows)
            result[name] = pd.DataFrame(records, columns=header)
        return result
    finally:
        workbook.close()
