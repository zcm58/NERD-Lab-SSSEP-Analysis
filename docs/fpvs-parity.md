# FPVS preprocessing and amplitude FFT parity

## Method and reference

`fpvs_amplitude_epoch_crop_c4_interp_v3` follows the FPVS Toolbox preprocessing
and per-electrode FFT formula at commit
`185d803f0056daebee04e5f28cc6b554c47336ce`, with SSSEP's epoch crop and the
authorized C4 interpolation policy described below. C4 is reconstructed in every
new recording analysis before the final average reference. The Toolbox is a
reference for verification, not a runtime dependency. SSSEP still runs locally
from `main.py` in PyCharm.

The normal Process Data workflow uses
`fpvs_amplitude_epoch_crop_c4_interp_ocular_ica_v4`. It adds the automatic ICA
policy below and retains the same trial-averaged FFT calculation. Direct
programmatic calls default to v3 for numerical parity.

Earlier `fpvs_amplitude_epoch_crop_v2` results remain readable for saved plotting.
Their recorded method is preserved; loading them does not repair their C4 data.
Keep the method and ICA outcome in view when comparing runs.

The reference source files are:

| FPVS source under `src/` | Responsibility |
| --- | --- |
| `Main_App/Shared/load_utils.py` | BDF subset, channel types, montage |
| `Main_App/processing/preprocess.py` | Initial reference through final reference |
| `Main_App/Performance/process_runner.py` | Event detection after preprocessing |
| `Main_App/Shared/post_process.py` | Float64 repetition mean, electrode order, amplitude FFT |

`tests/test_fpvs_reference_parity.py` checks normalized source hashes before
using the reference loader, preprocessor, and FFT expressions. If the source
changes, the test fails rather than silently accepting a different reference.
In the rewritten FPVS history, commit
`42c7c34b54a103145a32f6016b27a3e580ee6809` contains the same four checked sources.

## Exact numerical processing

1. **Load:** Read the first 64 original BDF channel names plus EXG1/EXG2 and
   `Status`, retaining file order. Selected reference channels are EEG;
   unselected EXG1–EXG8 channels are misc. The source recording is never edited.
   SSSEP loads into RAM; FPVS uses a disk-backed float64 array. Identical loaded
   samples are verified through their complete downstream processing.
2. **Montage:** New runs use MNE's `biosemi64` with case-insensitive matching
   and `on_missing="warn"`, before the initial reference. This authorized
   September 2026 change replaces `standard_1005` and can change bad-channel
   interpolation and scalp-map geometry. FFT arithmetic and CSV fields are
   unchanged; `montage_name` records the coordinates used. Existing saved CSVs
   retain their recorded montage when plotted and are never relabeled.
   Optional FPVS comparisons explicitly assign `biosemi64` to the loaded
   reference data before preprocessing, so they compare matching coordinates,
   not the reference loader's original `standard_1005` geometry.
3. **Initial reference:** Subtract the mean of EXG1/EXG2 with `projection=False`,
   drop the selected references, and retain the selected scalp channels plus
   `Status`. If references are missing, FPVS logs the skipped operation.
4. **Filter before resampling:** Default high-pass 0.1 Hz and low-pass 50 Hz;
   FIR, `zero-double`, Hamming window, `firwin`, both transition widths 0.1 Hz,
   and `skip_by_annotation="edge"`. The base length is 8449 points at 256 Hz.
   Above the target rate, length is
   `round((8449 - 1) * original_sfreq / target_sfreq) + 1`, increased by one if
   even, and never below 8449. There is no additional notch filter.
5. **Resample:** Downsample to 256 Hz with `npad="auto"`, `window="hann"`.
   No events array is passed to resampling. Preserve the successfully applied
   filter cutoff metadata. This Hann window belongs to resampling, not the
   later amplitude FFT.
6. **Mark C4, detect and interpolate bad channels:** Mark the recorded C4 signal
   bad before automatic screening. It is excluded from the kurtosis reference
   distribution and the good-electrode set used to reconstruct other bad
   channels. Interpolate C4 and all other marked bads together with the algorithm
   below. This replaces C4's recorded samples while retaining its electrode
   label. The source BDF is never modified.
7. **Final reference:** In v4, run the ocular ICA policy below before the final
   reference. Then create and apply the average EEG reference projection.
   All retained good EEG electrodes contribute to this reference.
8. **Events and complete SSSEP epochs:** Find events on the final grid with
   `shortest_event=1` and MNE's other defaults, including its default transition
   rule. No custom trigger mask is added. If Status extraction raises, use
   MNE's default annotation mapping, as the active FPVS runner does. Retain
   complete SSSEP onset windows. As in FPVS, construct MNE `EpochsArray` over
   all retained channels with `baseline=None` and its default projection
   behavior, then select good EEG electrodes. This epoch projection can alter
   the last floating-point bits even after the continuous reference projection
   was applied; it is necessary for exact numerical parity. Do not add an FIR
   edge margin or replace EEG NaNs/infinities with zeros. Require each entire
   configured epoch before retaining it.
9. **SSSEP FFT window:** Remove the first 1.0 second of every retained
   epoch, with no end crop. At the 6-second default and 256 Hz, extract 1536
   samples, retain the stop-exclusive slice `256:1536`, and pass 1280 samples (5
   seconds) to the cue average and FFT. Apply the same crop to cue and baseline
   epochs.
10. **Participant cue average and FFT:** For one participant's cropped
   same-cue epochs shaped trials × electrodes × samples:

   ```python
   avg_data = np.mean(epochs.astype(np.float64), axis=0)
   avg_data_uv = avg_data * 1e6
   num_times = avg_data.shape[1]
   num_fft_bins = num_times // 2 + 1
   frequencies = np.fft.rfftfreq(num_times, d=1.0 / sfreq)
   fft_full_spectrum = np.fft.fft(avg_data_uv, axis=1)
   amplitudes_uv = np.abs(fft_full_spectrum[:, :num_fft_bins]) / num_times * 2
   ```

   The arithmetic order is deliberate. Do not substitute power, Welch, a
   tapered FFT, FFT padding, channel averaging before the FFT, or a differently
   ordered scaling expression. FPVS also doubles DC and Nyquist; this method
   preserves that convention. The preprocessing and formula stay
   FPVS-aligned; the samples supplied to the formula use the SSSEP window in
   step 9.

Group output is a later SSSEP reporting step. It gives each participant's
already-computed amplitude spectrum equal weight; usable epoch count does not
change a participant's weight. Participant time-domain signals are never
averaged together across people.

## Bad-channel policy and FPVS interpolation

The user-authorized 2026-10-30 revision sets `FORCED_BAD_CHANNELS = ("C4",)` in
`config.py` for every SSSEP recording. This policy addresses severe C4 artifacts
that passed kurtosis screening and contaminated interpolation and the final
average reference. It changes analysis outputs and is an intentional addition
to the reference method, independent of the automatic kurtosis threshold.
Disabling automatic screening therefore does not disable C4 reconstruction.
Missing C4 or failed reconstruction is logged; an unresolved C4 remains marked
bad and is excluded from reference and FFT calculations.

FPVS calculates SciPy excess kurtosis on the continuous, filtered, resampled
signal for each currently good EEG channel (`fisher=True`, `bias=False`). It
replaces nonfinite **kurtosis statistics** with `np.nan_to_num`; it does not
replace nonfinite EEG samples.

Sort those statistics and remove `floor(channel_count * 0.10)` values from each
tail when estimating the mean and population standard deviation. Compute a
z-score for every eligible electrode against that trimmed distribution. Mark
electrodes with `abs(z) > 5` by default, provided the trimmed standard deviation
is greater than `1e-9`. Append them to any already marked bad electrodes.

When a montage is available, FPVS calls:

```python
raw.interpolate_bads(reset_bads=True, mode="accurate", verbose=False)
```

For EEG in MNE 1.9.0 this uses spherical splines and all eligible retained good
EEG electrodes, not a nearest-neighbor average and not the 16-channel SSSEP
plotting ROI. Successful interpolation resets the bad list. A missing montage
or interpolation failure is logged; unresolved bads remain excluded from the
final reference and Epochs FFT. In the unmodified reference, a threshold of `0`
or `None` skips automatic detection and interpolation, including previously
marked bads. SSSEP preserves that behavior when no forced channel is present;
its explicit C4 policy still requests reconstruction when automatic screening
is disabled. `bad_channel_metrics.csv` records `bad_by_policy` separately from
`bad_by_kurtosis`, with `interpolated` reporting successful reconstruction.

No automatic participant exclusion or broader FPVS QC workflow has been added.

## Automatic ocular ICA

The v4 policy fits MNE FastICA on a continuous EEG copy high-passed at 1 Hz.
At 256 Hz the fit uses every second sample. Repaired and unresolved electrodes
are excluded, including reconstructed C4. The fit uses seed 97, 20 components
and at most 400 iterations. A nonconverged 20-component fit is retried with
12 components when enough measured EEG channels are available.

The available Fp1/AF7 and Fp2/AF8 electrodes form left and right frontal proxies.
Their mean and half difference score vertical and horizontal activity. Eligible
components have an absolute 1–10 Hz proxy correlation of at least 0.55, at least
70% of their 1–45 Hz power in 1–10 Hz, and an anterior map peak with at least
35% of squared loadings over the anterior electrodes. The map proxy must be
stronger in the matched direction. Select at most the strongest eligible
component per proxy. The fit and selection use continuous data across cues.
The training high-pass follows the ICA preparation described in
[Winkler et al. (2015)](https://pubmed.ncbi.nlm.nih.gov/26737196/), and the
scalp proxies follow the approach described in the
[MNE ICA tutorial](https://mne.tools/1.9/auto_tutorials/preprocessing/40_artifact_correction_ica.html#using-a-simulated-channel-to-select-ica-components).

Apply selected exclusions to a copy of the original analysis-band recording,
then reinterpolate repaired channels from the cleaned measured channels and
apply the usual average reference. BioSemi Status samples and the original BDF
are preserved. A valid fit with no selected component leaves the analyzed EEG
unchanged. A blocked, nonconverged, or rejected fit uses the uncleaned recording
and reports why. The v4 method identifies the requested policy. The per-recording
report and CSV identify whether components were actually removed, and the
component score table records the decision when scoring completed.

## Paired attention analysis

Process Data computes separate exact-frequency amplitude, regional, whole-scalp,
and focus-electrode comparisons for the two cue families. Equal participant
weight applies to paired effects. Supported standard recordings reserve four
balanced 32-second windows per condition, leaving 22 complete trials per cue.
Other trial layouts use documented, equal cue counts. The ICA sensitivity uses
the same cue samples and electrodes for eligible before/after comparisons.
Unavailable ICA measurements remain identifiable in the workbook.

With the optional hemisphere comparison, each participant must have all
requested electrodes in both ROIs. Average the electrode amplitudes within
each ROI and weight participants equally. The primary ROI analysis subtracts
the mean of the same 12 wide spectral flanks. Raw target amplitude is a
sensitivity analysis. The five paired contrasts are the cue effect within
each ROI, the left-minus-right effect within each cue, and the change in that
left-minus-right effect between cues. Apply Holm correction across contrasts
and selected pairs separately by cue family, frequency, estimate, ICA branch,
trial-selection cohort, and amplitude definition. The central presets contain
C1/C3/C5/CP1/CP3/CP5 on the left and C2/C4/C6/CP2/CP4/CP6 on the right.

The separate attention calculation compares mean trial magnitudes and cue-locked
amplitudes. It includes rectangular and Hann focus spectra and the voltage-domain
local C3 comparison when applicable. These estimates and figures do not replace
the conventional amplitude FFT or the saved plotting CSVs. The date filter uses
the acquisition date in each BDF header.

## SSSEP-specific boundaries

Parity means identical preprocessing and per-electrode amplitude FFT
calculation for identical input data, settings, electrode labels, and samples
supplied to the FFT. These experiment-specific choices remain:

- C4 reconstruction is applied in every new analysis under v3 and v4.
  Reference comparisons must use the same bad-channel selection, or explicitly
  disable the SSSEP policy to isolate the shared FPVS calculations. The FFT
  arithmetic and equal-participant group weighting are unchanged by this rule.
- Both SSSEP conditions supply fixed trigger codes (`11`/`12` and `21`/`22`);
  cue duration remains editable in File > Settings. The default full window is 6
  seconds, or 1536 samples at 256 Hz. Other durations use
  `round(duration * sampling_rate)` samples, with a stop-exclusive slice and no
  extra endpoint. Event indices account for MNE's `raw.first_samp`.
- SSSEP removes the first 1.0 second before averaging and FFT, with no end crop.
  This onset crop defines the final analysis window. It is separate
  from FPVS's visual-oddball marker-55 crop, which aligns 1.2 Hz stimulation
  cycles. The FPVS marker crop and its 1.2 Hz exact-bin restrictions do not
  apply here. The reference test executes FPVS's FFT assignments after
  supplying the cropped SSSEP samples; it does not claim an unchanged FPVS
  experiment.
- FFT bin spacing is the reciprocal of the analyzed duration: 0.2 Hz for the
  default final 5-second window. The optional
  stimulation frequency shown in the launcher defaults to 26 Hz and adds dashed
  FFT markers labeled `TENS Unit Stimulation Frequency`
  and SSSEP summary values. Leaving it blank leaves those target summaries
  unavailable while preserving the full per-electrode FFT.
- Recognized complete 64-channel sets are ordered exactly as FPVS's default
  BioSemi name list. Smaller or unfamiliar sets keep their actual labels.
  SSSEP deliberately does not copy FPVS's fallback that relabels an unfamiliar
  64-channel set with default names.
- When a protocol supplies a separately measured baseline, local amplitude SNR
  and Gap/Break comparisons occur after the FFT. The current participant task
  treats code `100` as an epoch-end/break delimiter and disables that baseline
  FFT. These comparisons are not FPVS's neighboring-bin SNR, BCA, or Z-score
  exports. Existing summary values and CSV mean columns use the configured ROI,
  with actual contributing channels recorded. PNGs display one electrode selected
  in the launcher.
- Each BDF is treated as one participant. A batch must therefore contain one
  BDF per participant. Group spectra average participant amplitude spectra
  equally and remain downstream of the FPVS parity boundary.

For parity, FPVS's logged warning-and-continue behavior is preserved for
reference/filter/resampling/interpolation failures. Successful completion
does not establish that every requested step succeeded: review the report,
warnings, final sampling rate, and channel lists. A recording with no usable
active epochs is reported as failed.

## Outputs and migration

- Every batch creates a fresh `YYYY-MM-DD @ HHhMM` folder. A same-minute
  collision adds ` (2)`, ` (3)`, and so on. Older reports, errors, and plots
  cannot leak into a rerun. The GUI keeps the chosen parent folder as its
  default; View Output opens the completed run.
- `participant_fft_amplitudes.csv` consolidates all participants, cues, the
  baseline, retained EEG electrodes, and the full nonnegative spectrum
  (0–128 Hz with default settings). The baseline is stored once per participant
  rather than repeated in every cue table. The reusable table also records its
  export-schema version, FPVS reference commit, montage, actual sampling rate,
  analysis-window duration, and plot-frequency range.
- `group_fft_amplitudes.csv` contains equal-participant group means and the
  contributing participant count for each electrode. Both exports are CSV
  files that can be opened in Excel.
- The group CSV's baseline row uses all available participant baselines. A cue
  plot instead uses a cue-matched baseline cohort and omits the baseline line
  if any cue contributor lacks matching selected-electrode data.
- Conventional plot-enabled batches put one selected-electrode amplitude PNG
  per usable cue under each participant's `plots/`. `group_plots/` contains the
  group equivalents.
  FFT PNGs use `Condition_ROI_FFT_Amplitude.png`, with the full condition label
  and selected electrode as the ROI; spaces become underscores and repeated
  names receive numbered suffixes. If the selected electrode
  is unavailable, only the affected plot is skipped; spectra and participant
  counts remain available.
- Paired attention batches write `SSSEP Results.xlsx` with results, recording
  and trial audits, and full group FFT spectra. Full participant spectra stay in
  `participant_fft_amplitudes.csv` in the same run folder. Use **Generate Figures**
  to export figures from the workbook after processing.
- **View > Generate FFT Plots** reloads `participant_fft_amplitudes.csv` after the
  parity-checked FFT is complete. Electrode/ROI curves and raw-amplitude scalp
  maps are downstream displays: they do not alter preprocessing or FFT values.
  Later ROI group curves average electrodes within participant first. A scalp
  map uses the nearest saved FFT bin, reports that actual bin, and does not fill
  missing electrodes with zero. The paired option adopts the FPVS Scalp Maps
  two-column/shared-scale comparison pattern: two explicitly selected SSSEP cue
  conditions can be rendered side by side with one shared amplitude scale. Their
  values and participant cohorts remain separate. SSSEP retains its own PNG-only,
  numbered-output contract. Later plot exports save only PNGs directly in
  `saved_fft_plots`, with numbered filenames for repeated plots. No per-plot
  CSV/Excel copies or subfolders are created. The canonical FFT CSVs retain all
  values, provenance, and per-electrode participant counts; the GUI reports
  labels omitted for missing montage coordinates.
- New summary fields use explicit `*_amplitude_uv` names. Amplitude ratios use
  `20 * log10(ratio)`. Missing active/baseline measurements remain unavailable.
- Old power and Welch outputs are retired. Do not combine them with the new
  amplitudes. Rerun recordings under the same new settings for comparisons.
- The v3 method name identifies mandatory C4 reconstruction. The v4 method
  additionally identifies automatic ocular ICA. Saved v2, v3, and v4 FFT CSVs
  keep their original methods and amplitudes when reopened. New runs use fresh
  folders and preserve earlier results.

## Verification and reproducibility

The numerical parity environment uses Python 3.13.5 on Windows with
MNE 1.9.0, NumPy 2.3.1, SciPy 1.16.0, pandas 2.3.0, matplotlib 3.10.3, and
PySide6 6.9.1. A clean Python 3.13.5 installation accepted every pin in
`requirements.txt`, including pyserial 3.5. Different versions or platforms
are not assumed to be bitwise identical.

The automated checks include direct FPVS source comparisons, consolidated
participant/group output checks, and isolated Qt launcher checks. The optional
participant-recording test skips when no external BDF is selected. PySide6
presentation and COM3 marker timing still require the hardware check described
below.

From the repository root in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
$env:FPVS_REFERENCE_ROOT = "C:\Projects\FPVS Toolbox Repo"
.\.venv\Scripts\python.exe -m pytest -q
```

The source comparison directly exercises the reference loader/preprocessor
on deterministic 67-channel BDFs at 256, 512, and 2048 Hz. The original four
cases cover clean data, automatic bad-channel detection/interpolation, a
pre-marked bad channel, and disabled interpolation; they disable SSSEP's forced
policy to compare with unmodified FPVS. A fifth case compares SSSEP's forced C4
policy with C4 manually marked bad in the reference before preprocessing. Both
sides use matching `biosemi64` coordinates as described above. Assertions
require exact array equality
for final continuous samples, events, epochs, and participant FFT amplitudes.
No numerical tolerance is used for those source-parity comparisons. Separate
end-to-end tests check the consolidated participant and group CSV values.

Other tests exercise BDF calibration and digital triggers, two real process
workers, complete amplitude outputs/PNGs, fresh rerun folders, per-electrode
phase preservation, FFT DC/Nyquist scaling, and real SSSEP Qt runner lifetime.

The original source-parity verification used synthetic recordings. These tests
establish the shared numerical contract but cannot validate a study's
recording labels, trigger protocol, or artifacts. An additional real-recording
smoke test is available:

```powershell
$env:SSSEP_TEST_BDF = "C:\Data\SSSEP\recording.bdf"
.\.venv\Scripts\python.exe -m pytest -q tests/test_regression_external_bdf.py
```

This external smoke test checks successful processing and output structure;
it is not a second independent FPVS comparison. Neither reference source nor
participant BDFs are bundled with SSSEP.
