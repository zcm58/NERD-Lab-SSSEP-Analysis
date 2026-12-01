"""Settings for analysis runs. Start with section 1 below.

After editing, save this file. Wait for any running batch to finish, close the
launcher, then run main.py again to apply your changes.
Do not run this settings file directly.
"""

# ---------------------------------------------------------------------------
# 1. Everyday options
# ---------------------------------------------------------------------------

# Number of .bdf files processed at the same time, not workers within one file.
# Start with 3; use 1 to process one file at a time and reduce memory use.
# On typical 16 GB computers, do not go above 3 unless memory use and stability
# have been checked. Each worker holds a recording and intermediate results.
BATCH_WORKERS = 3

# True saves diagnostic amplitude PNGs for compatibility batches.
# GUI attention runs export their figures separately.
SAVE_PLOTS = True
# Default electrode selected in File > Settings. Each run can choose
# another electrode without editing this file.
PLOT_CHANNEL = "Cz"

# True saves consolidated participant and group per-electrode FFT tables
# for compatibility batches. GUI attention runs always save them.
# Event summary CSVs are always written, even when this is False.
SAVE_CSV_SUMMARIES = True

# Optional starting folders, used only when no saved launcher folders exist.
# Normally, leave these blank and choose folders in the launcher.
INPUT_FOLDER = ""
OUTPUT_ROOT = ""


# ---------------------------------------------------------------------------
# 2. Experiment settings - change only with researcher direction
# ---------------------------------------------------------------------------
# These describe the experiment and how its results are summarized. Keep them
# consistent across recordings that will be compared.

# Trigger codes mark the prompt that appeared at that instant. These fixed codes
# match the disabled fields in File > Settings. GUI analysis uses both
# conditions' codes so presentation and analysis stay synchronized.
ACTIVE_EVENT_CODES = [11, 12, 21, 22]

# Reserved code for Gap/Break handling. The participant task sends it as each
# epoch-end/break-onset delimiter and disables baseline FFT calculation. Legacy
# protocols with a separately measured, full-length baseline may still analyze it.
# Keep its label in TRIGGER_LABELS; it does not need a stimulation frequency.
BASELINE_EVENT_CODE = 100

# Human-readable names for each trigger code. The first word is retained in the
# legacy `condition` CSV column; the remaining words are retained in the legacy
# `finger` column even when the named body site is an ankle.
TRIGGER_LABELS = {
    11: "BothHands Left Hand",
    12: "BothHands Right Hand",
    21: "HandAnkle Right Hand",
    22: "HandAnkle Right Ankle",
    100: "Gap/Break",
}

# Default TENS stimulation frequency in hertz (Hz). TENS is controlled externally;
# use File > Settings to match the unit, or leave blank if the frequency is unknown.
STIMULATION_FREQUENCY_HZ = 26.0
# Editable starting frequencies for the paired, single-trial attention analysis.
# These are spectral measurement centers, separate from the TENS display marker.
ATTENTION_PRIMARY_HZ = 25.47
ATTENTION_SECONDARY_HZ = 26.36
ATTENTION_FOCUS_CHANNEL = "C3"
TRIGGER_HZ_MAP = {
    11: STIMULATION_FREQUENCY_HZ,
    12: STIMULATION_FREQUENCY_HZ,
    21: STIMULATION_FREQUENCY_HZ,
    22: STIMULATION_FREQUENCY_HZ,
}

# Optional extra reference lines drawn on every diagnostic plot.
FIXED_HZ_LINES = []

# Timing of each recorded epoch and the samples retained for its FFT, in seconds.
PRE_EVENT_SEC = 0.0
EVENT_DURATION_SEC = 6.0
INCLUDE_POST_STIMULUS = False
POST_EVENT_SEC_IF_INCLUDED = 2.5
# The default 6-second epoch contributes its final 5 seconds, with no end crop.
FFT_CROP_START_SEC = 1.0
FFT_CROP_END_SEC = 0.0
# Expected usable repetitions per active trigger; differences are flagged.
EXPECTED_REPETITIONS_PER_TRIGGER = 30

# Electrodes included in the region of interest (ROI) for SSSEP summaries and
# compatibility mean columns in the participant FFT CSV. PNGs use PLOT_CHANNEL.
# The FFT retains every good scalp electrode after the final average reference.
ANALYSIS_CHANNELS = [
    "Pz", "P2", "P4", "P6",
    "CPz", "CP2", "CP4", "CP6",
    "Cz", "C2", "C4", "C6",
    "FCz", "FC2", "FC4", "FC6",
]

# Plot AND peak-search limits in Hz, so changing these can change summary values.
# Consolidated per-electrode FFT CSVs retain every nonnegative FFT bin.
# These limits may extend beyond the filter cutoffs (for example, 0 to 128 Hz).
FMIN = 3.0
FMAX = 50.0
# Frequency bands for local SSSEP amplitude summaries, not FPVS neighboring-bin
# SNR. Change these only as part of the analysis plan.
TARGET_BAND_HALF_WIDTH_HZ = 0.20
LOCAL_NOISE_HALF_WIDTH_HZ = 1.00
LOCAL_NOISE_EXCLUSION_HALF_WIDTH_HZ = 0.20


# ---------------------------------------------------------------------------
# 3. Advanced processing settings - preserve the FPVS method
# ---------------------------------------------------------------------------
# Leave these unchanged for routine runs. Changes can affect results or break
# comparability with the reference method. See docs/fpvs-parity.md.

# BioSemi recording layout and reference electrodes.
SCALP_CHANNEL_COUNT = 64
REFERENCE_CHANNELS = ("EXG1", "EXG2")
STIM_CHANNEL = "Status"
# BioSemi 64 coordinates for interpolation and newly exported scalp maps.
MONTAGE_NAME = "biosemi64"

# Sampling rate after downsampling, in Hz. Use 0 or None to disable this step.
DOWNSAMPLE_RATE = 256

# Filter cutoffs in Hz. LOWCUT: 0/None disables the high-pass;
# HIGHCUT: None disables the low-pass.
LOWCUT = 0.1
HIGHCUT = 50.0

# FIR filter details matched to the FPVS reference.
FIR_LOW_TRANS_BW = 0.1
FIR_HIGH_TRANS_BW = 0.1
FIR_FILTER_LENGTH_POINTS = 8449
FIR_PHASE = "zero-double"
FIR_WINDOW = "hamming"
FIR_DESIGN = "firwin"

# Bad-channel screening settings.
# Discard C4's recorded samples in every SSSEP file and reconstruct it from
# good BioSemi64 electrodes before the final average reference. This policy
# remains active when automatic kurtosis detection is disabled.
FORCED_BAD_CHANNELS = ("C4",)
KURTOSIS_REJECT_Z = 5.0
KURTOSIS_TRIM_PROPORTION = 0.10

# Small-number guard used when calculating amplitude ratios.
EPS = 1e-20

# Reference for the implemented preprocessing and per-electrode FFT formula.
FPVS_REFERENCE_COMMIT = "185d803f0056daebee04e5f28cc6b554c47336ce"
PROCESSING_METHOD = "fpvs_amplitude_epoch_crop_c4_interp_v3"
OCULAR_ICA_PROCESSING_METHOD = "fpvs_amplitude_epoch_crop_c4_interp_ocular_ica_v4"
