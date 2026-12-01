# AGENTS.md

## Repo Purpose

This repository contains one local SSSEP task-and-analysis application intended
to be run from PyCharm. The current user-facing workflow is:

1. Right-click `main.py`
2. Click `Run 'main'`
3. Use View > SSSEP Task, Process Data, or Generate FFT Plots

Do not redesign this around command-line flags unless the user explicitly asks
for that. Task settings belong in **File > Settings**. The processing-plot
electrode is also selectable directly on **Process Data**, synchronized with
Settings. `config.py` remains the source for analysis defaults and advanced settings.

Use **trigger code** in app text and plot labels. Preserve internal `cue` event
values, task-log fields, and filenames so existing results remain compatible.

## Product Scope

Maintain one simple SSSEP/TENS application with a fullscreen cue/BioSemi trigger
runner, offline BDF processing, paired attention analysis, and plotting from
saved results.

- Condition 1: stimulate both hands; cue attention to the left or right hand;
  test stimulation-frequency amplitude over the contralateral hemisphere.
- Condition 2: stimulate the right hand and right ankle; cue attention to either
  site; test whether the stimulation-frequency scalp peak changes location.

TENS units are controlled externally. This package owns task presentation,
cue-onset BioSemi triggers, BDF processing, consolidated participant/group
per-electrode FFT CSVs, paired cue analysis, participant/group electrode or ROI
plots, and raw FFT amplitude scalp maps. Process Data also writes the authorized
regional, scalp, and focus-electrode comparisons to `SSSEP Results.xlsx`.
Keep the existing ROI mean compatibility fields in exported CSVs and summaries.

Every run completes both hands first, then right hand/right ankle. Freshly
randomize balanced cues within each condition (default 60 epochs each, 30 per
prompt), with at most two identical cues in a row. Timed
breaks (default 2 seconds) separate cues within a condition. Between conditions,
wait for Space on the electrode handover screen, then a fresh Y on its visible
confirmation screen. End every completed attention epoch with fixed code `100`
on the first following break, handover, or thank-you frame; confirmation sends
no marker. Neither admin screen has a countdown. Initial ready-screen Space
starts a five-second lead-in. Close five seconds after the thank-you screen.
The persistent Show countdown timer setting defaults to on and changes visibility
only. Log every epoch-end send on its attention epoch row.
Cue/break text is editable in File > Settings. After COM3 opens, normal runs
require participant number, age, sex, handedness, and colorblind status before
the fullscreen ready screen; these per-run values belong in the task CSV and
must not be saved as preferences. Confirmed test mode skips this survey.
Save preferences across launches
in ignored `.sssep_gui_settings.json`; never save hardware codes or random seeds.
The home shows only its title, Start SSSEP Task button, and settings hint. Use
the View menu instead of workflow tabs. Keep fixed codes `11`/`12` for both hands and `21`/`22`
for hand and ankle, with all four code controls disabled in the GUI. Record any
future timing, code, frequency, or counterbalancing change in
`docs/task-protocol.md` before implementation.

## Repo Layout

- `README.md`, `docs/installation.md`, and `docs/user-guide.md`
  Student starting page, setup, and everyday use. Keep these brief and link to
  technical details rather than repeating them.
- `architecture.md`
  Task-based code map, design rules, and testing steps. Read before code changes.
- `main.py`
  Primary GUI entrypoint. Keep it simple.
- `sssep_bdf_batch_processor.py`
  Compatibility wrapper for the former entrypoint.
- `sssep_batch/`
  Actual implementation package.
- `tests/`
  Synthetic unit tests, isolated GUI lifecycle checks, and optional external
  reference/recording regression checks.
- `.agents/skills/`
  Repo-local repeatable Codex workflows. Use the narrowest matching skill for
  pipeline, GUI, path, or output-format work.
- `requirements.txt`
  Pinned runtime dependencies for the local `.venv`; `requirements-dev.txt`
  adds pytest 9.0.1 and edfio 0.4.16 for tests and generated BDF fixtures.
  Use 64-bit Python 3.13.
- `install.ps1`
  Creates the Python 3.13 `.venv`, installs `requirements.txt`, and verifies
  the PySide6 presentation and pyserial imports. Keep it as the simple Windows
  setup path.
- `docs/fpvs-parity.md`
  FPVS reference, method boundary, and comparison evidence.

## Critical Project Rules

1. Preserve mathematical output unless the user explicitly asks for an analysis
   change.
2. Keep `pipeline.py` as an orchestration file. Put low-level logic in the most
   specific submodule instead of growing the pipeline.
3. Keep task/run selections in the launcher and analysis defaults in
   `sssep_batch/config.py`. Keep the BioSemi port fixed at `COM3` and absent
   from the GUI. The explicit, confirmed test-mode checkbox may bypass COM3;
   normal runs may not. Normal runs collect participant information only after
   COM3 connects; test mode does not collect it.
4. Do not add generic utility modules when a more specific home exists.
5. Treat `.bdf` data as external local input, not as repository content.

## Known Pipeline Constraints

Direct callers use `fpvs_amplitude_epoch_crop_c4_interp_v3` by default. Normal
Process Data runs use `fpvs_amplitude_epoch_crop_c4_interp_ocular_ica_v4` and the
paired attention analysis. Both methods share the conventional amplitude FFT.
Preserve these constraints unless a further change is authorized:

- Use the reference-compatible loader and `biosemi64` montage before
  preprocessing, then EXG reference/drop and retention of 64 scalp channels
  plus `Status`.
- Filter at the original sampling rate with the scaled-duration 0.1–50 Hz FIR,
  then downsample to 256 Hz, screen/interpolate bad channels, and apply the
  final average reference. Preserve the reference's explicitly logged
  warning-and-continue paths; do not add silent fallbacks.
- In every recording, mark C4 bad before kurtosis screening and interpolation.
  Exclude its recorded samples from detection statistics and interpolation
  training, reconstruct C4 with the other bad channels before average reference,
  and record the policy/outcome. Forced C4 interpolation remains active when
  automatic kurtosis detection is disabled. Old v2 saved FFTs remain readable.
- For v4, fit cue-blind ocular ICA on a 1 Hz high-passed training copy after
  bad-channel handling. Exclude repaired and unresolved electrodes from the
  fit. Remove only selected probable ocular components from the original
  analysis-band data, reinterpolate repaired electrodes from cleaned donors,
  and apply the final average reference. Keep the uncleaned result available
  and report the outcome when ICA is blocked, rejected, or finds no component.
  See [method details](docs/fpvs-parity.md#automatic-ocular-ica).
- Detect `Status` events after preprocessing with the reference MNE options.
  Require complete SSSEP onset windows (6 seconds by default), with no extra
  FIR edge exclusion or EEG zero replacement.
- Before same-cue averaging and FFT calculation, remove 1.0 second from the
  start of every epoch, with no end crop. At the default, analyze samples
  256:1536 at 256 Hz: the final 1280 samples, or 5 seconds. This is an
  SSSEP-specific analysis window, not the FPVS visual-oddball 1.2 Hz marker crop.
- Average trials in float64 per electrode and calculate the reference
  microvolt amplitude FFT, `abs(FFT(mean_epoch_uv)) / N * 2`, retaining its
  DC/Nyquist scaling. Average all epochs for the same cue in the time domain
  before this FFT. No Hann taper, detrending, power, or Welch PSD.
- Treat each BDF as one participant. After the participant FFTs, calculate each
  group cue spectrum by giving every participant amplitude spectrum equal
  weight, regardless of usable epoch count.
- A group plot's optional baseline must use the same selected-electrode
  participant cohort as its cue. Omit the baseline when matching data are
  unavailable.
- Exclude unresolved bad channels before the FFT. PNGs show one launcher-selected
  electrode; if it is unresolved, skip only the affected participant/group
  plot and report the contributing participant count. Existing ROI summary/CSV
  mean fields remain compatibility outputs and report their actual channels.
- Carry both conditions' fixed cue codes, the configured duration, and expected
  repetitions into the batch through `AnalysisProtocol`. Never analyze task
  recordings with unrelated event settings. Task protocol code `100` ends each
  attention epoch and starts a variable break/handover/closing interval; retain
  it in the Status-event audit but do not calculate a baseline FFT from it.
- Keep full per-electrode nonnegative-frequency amplitudes and method metadata
  in the root-run `participant_fft_amplitudes.csv` and
  `group_fft_amplitudes.csv`. These are consolidated CSVs, not Excel workbooks.
  The old power/Welch schema is intentionally retired.
- Keep the paired attention endpoints and workbook separate from the
  conventional FFT calculation. Compare cues within each condition, report
  trial selection and participant counts, and use matched recordings and trial
  samples for ICA sensitivity. Apply an optional collection-date filter to BDF
  header acquisition dates. Include full group FFT spectra in the workbook and
  keep full participant spectra in the companion CSV. Export workbook figures
  separately on request.
- Treat `participant_fft_amplitudes.csv` as the canonical saved plotting source.
  Later ROIs average electrodes within participant before equal-participant
  group averaging. Scalp maps use finite available electrodes at the nearest
  saved FFT bin. Keep per-electrode participant counts in the canonical group
  CSV. Save later plots as PNGs directly in `saved_fft_plots`, without per-plot
  CSV/Excel files or subfolders. Add numbered suffixes rather than overwriting;
  on failure remove only the newly reserved PNG. Preserve earlier exports.
  Report unmapped electrodes in the GUI; keep their values in the canonical CSVs.
- Keep file-level parallelism in `batch.py`. Parallelism is across files, not
  inside a single file.
- Keep native thread limits at `1` per worker to avoid oversubscription during
  parallel batch runs.
- Conventional batches can create one participant and one group selected-electrode
  plot per usable cue. Paired attention batches defer plotting to figure export.
- Name FFT PNGs `Condition_ROI_FFT_Amplitude.png` using the full trigger label
  and ROI/electrode name, with underscores for spaces. Reserve unique numbered
  paths; keep participant/group identity in titles and scalp-map names unchanged.
- Default the TENS frequency to 26 Hz without overwriting saved preferences.
  FFT plots mark the selected frequency with a dashed vertical line labeled
  `TENS Unit Stimulation Frequency`; saved-plot marker overrides never change
  FFT values or source metadata.
- Opening Generate FFT Plots auto-loads the selected source in its worker.
  A parent results folder selects its most recently updated immediate run;
  invalidate stale loaded data/event selections on path changes and report load
  failures. Preserve the ROI list and frequency selected in File > Settings.
- Keep the saved plotting page to Saved results and Data selection. The
  Regions of Interest editor belongs in Settings and supports separate named
  entries containing one or more electrodes. All conditions creates one FFT
  PNG per ROI and available attention trigger code for the selected participant
  or group. Scalp maps are independent of ROI count. Preserve single-event and
  All conditions cue-map export, and provide an explicit two-condition paired
  mode that publishes one side-by-side PNG with a shared amplitude color scale.
  A paired export is all-or-nothing for handled failures: do not leave a
  one-panel or partially written comparison.
  Continue after individual failures and report each result in the results box.
- Keep each batch in a newly created, unique run subfolder. Preserve previous
  runs and the GUI's parent-root saved setting.
- Retain GUI workers until completion and block window close while a batch,
  participant task, saved-data load, saved plot, or figure export is active.
  Keep BDF and plotting work off the UI thread. Run the PySide6 participant
  presenter on the Qt main thread.

## Before Making Structural Changes

Read `README.md` and `architecture.md` first. They contain the intended
workflow, package structure, module responsibilities, and safety checklist.
Keep everyday options first in `config.py`; separate experiment and advanced
processing settings. Rewording or regrouping settings must not change values.

Use repo-local skills when they match the task:

- `$sssep-pipeline-safety` for processing-order, math, event, preprocessing, or
  parallelism changes.
- `$pyside6-gui-cleanup` for launcher, widget, dialog, worker-thread, or
  GUI-status changes.
- `$project-path-audit` for input/output folders, saved GUI settings, `.bdf`
  discovery, generated files, or Windows path handling.
- `$sssep-output-format-review` for CSV, report, plot, summary, or output-field
  changes.

If you change processing code, validate at minimum:

1. Compilation with `.\.venv\Scripts\python.exe -m py_compile` still passes.
2. `.\.venv\Scripts\python.exe -m pytest -q` still passes.
3. The PyCharm entrypoint still runs through `main.py`.
4. Output field names remain stable unless the user asked to revise them.
5. If math was not meant to change, compare results on a known local `.bdf`
   file when available.
6. For FPVS parity, use the pinned source selected by `FPVS_REFERENCE_ROOT`
   and optional recording selected by `SSSEP_TEST_BDF`; report any skipped
   checks. Compare matching methods and settings, not old SSSEP power outputs.

## Scope Discipline

- Prefer surgical changes over wide refactors.
- If you notice unrelated cleanup opportunities, mention them instead of
  folding them into the current task.
- Keep documentation and code consistent when you change entrypoints,
  configuration behavior, testing workflow, or package layout.
