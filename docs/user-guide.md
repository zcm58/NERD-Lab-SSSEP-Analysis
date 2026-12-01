# User guide

[Home](../README.md) · [Installation](installation.md) · [Help](troubleshooting.md)

Open the project in PyCharm, right-click `main.py`, and choose **Run**.
Use **File > Settings** to edit the experiment. Use **View** to choose
**SSSEP Task**, **Process Data**, or **Generate FFT Plots**.

## Run a participant task

TENS stimulation is controlled separately. Set it up before starting the task.

1. Open **File > Settings**. Choose a task log folder outside the project.
2. Check the epoch duration (default 6 seconds), break duration (2 seconds),
   and **epochs per condition** (60, giving 120 overall and 30 per prompt).
   The count must be even.
   Choose whether to **Show countdown timer** and edit participant text if needed,
   then click **Save**. Saved settings return
   when you reopen the app; **Cancel** keeps your previous settings.
3. Connect the BioSemi trigger interface on its fixed `COM3` port and start
   recording. For a practice run without BioSemi, enable **Test mode (no
   BioSemi triggers)** in Settings and confirm **Yes** when starting.
4. Choose **View > SSSEP Task** and click **Start SSSEP Task**. After COM3 opens,
   the participant enters their Participant Number, Age, Sex, Handedness, and
   Colorblind status. The participant then presses **Space** on the fullscreen
   ready screen. A five-second message appears before the first prompt starts.
   Confirmed test mode skips the participant-information survey.
5. Complete **Condition 1: both hands**. When prompted, move the left-hand TENS
   electrodes to the **right ankle**. Press **Space**, then read the confirmation
   and press **Y**. The same five-second waiting message appears before
   **Condition 2: right hand + right ankle** begins.
6. The final thank-you screen closes automatically after five seconds.

Both conditions run every time, in that order. Each randomizes equal numbers of
its two participant prompts, with no more than two identical prompts in a row. The
handover waits for the administrator and has no countdown.

Trigger codes stay locked: `11`/`12` for both hands and `21`/`22` for hand/ankle.
Every attention epoch begins with its cue code and ends with code `100`; both are
recorded in the task log. The participant-information fields are repeated on
each task-log row so the CSV remains self-contained; they are not stored in the
app's saved preferences. Test-mode logs leave those fields blank.
Test mode sends no markers; choosing **No** at its warning returns home.
Its checkbox is remembered, but every test run still asks for confirmation.

Breaks appear between epochs within each condition. Code `100` is synchronized
with the first visible break, handover, or closing frame. The next cue code ends
an ordinary break. Hiding the countdown does not change durations. A marked
handover or closing interval is not automatically a clean analysis baseline.
Process Data lists code `100` in the detected-event audit but excludes these
variable intervals from FFT baseline calculations.

The trigger code write is requested immediately after the participant prompt
frame's Qt buffer swap. Confirm physical screen and BioSemi timing before data collection.
Press **Escape** to abort. Keep the task log with the matching BioSemi
recording; an aborted run still needs review before analysis.

## Export participant demographics

Choose **File > Export Participant Demographics…**, then choose where to save
the CSV. The app reads the task logs in the task log folder set in
**File > Settings**. If that folder is unavailable, choose the folder containing
the task logs when prompted.

Each row contains the participant number, age, sex, handedness, and colorblind
status for one task run, along with the run ID, start time, and source filename.
Repeated participant numbers appear on separate rows. Aborted runs with
demographics are marked as aborted. The export skips test runs and older logs
without demographics.

## Analyze recordings

1. In **File > Settings**, match the epoch duration and per-condition count to
   recordings. Set the optional **TENS Unit Stimulation Frequency (Hz)** FFT
   marker, which defaults to 26 Hz, and save.
2. Open **View > Process Data**. Choose the folder that directly contains the
   BDF files and a results folder outside the project. Use one BDF per
   participant. Its filename supplies the participant ID.
3. Set the exact frequencies to test, the focus electrode, and the group FFT
   figure electrode. The defaults are 25.47 Hz, 26.36 Hz, C3, and Cz. Clear
   the secondary frequency for a one-frequency run.
4. To restrict enrollment by acquisition date, enter **Recordings collected
   after** as `YYYY-MM-DD`. Enter `2026-10-10` for recordings from October 11
   onward. Leave it blank to include all BDF files. The cutoff uses the date
   inside each recording.
5. Under **Hemisphere comparison**, use the mirrored **Left central** and
   **Right central** presets, or select two ROIs you created in **File >
   Settings > Regions of Interest**. Use a separate name for each region and
   assign each electrode to only one side. Clear **Compare left and right
   ROIs** to omit this comparison.
6. Click **Process Data**. When it finishes, click **View Output** and open
   **SSSEP Results.xlsx** from the new run folder.
7. Click **Generate Figures** and choose where to save the PNGs. The button
   uses the workbook from the completed run. After reopening the launcher, pick
   a saved workbook first. Repeated exports add numbered suffixes.

Start with **Read Me** in the workbook. Positive cue differences indicate higher
values for the left-hand cue in family 1 and higher values for the right-hand
cue in family 2. **Tests** reports the scalp-shape, whole-scalp SNR, and regional
tests. **Electrodes**, **Regions**, and **Focus Contrasts** show the directions
and confidence intervals. **Trial Selection** and **ICA Audit** identify
the recordings behind the estimates and show whether a matched ICA comparison
was possible. The PNGs show cue means, scalp differences, frequency specificity,
and before/after ICA sensitivity where those comparisons are available.

**ROI Comparisons** shows each cue’s left- and right-ROI means, the cue
difference within each ROI, and the cue-by-ROI test of whether the left–right
gap changes between cues. The **ROI Coverage** sheet lists recordings missing
one or more requested electrodes. **Generate Figures** includes a hemisphere
figure for each cue family with available paired values.

Automatic ocular ICA uses frontal scalp activity to identify blinks and eye
movements. The audit records which components were removed and explains when a
recording could only be included before ICA. A cue difference that survives
cleaning can still have a different artifact source.

Every new analysis reconstructs C4 from the other usable scalp electrodes.
The conventional FFT averages same-cue waveforms after discarding the first
second of every complete epoch. The group FFT gives each participant equal
weight. Full participant FFTs remain in `participant_fft_amplitudes.csv` for
custom plots. Each recording keeps its processing report, trigger summary, and
bad-channel results alongside the workbook.

## Plot saved FFT results

Use this after processing when you want another electrode, a later ROI, or a
scalp map. The BDF files are not processed again.

1. Choose **View > Generate FFT Plots**. Results load automatically. If a parent
   results folder is selected, its most recently updated run is loaded. Use
   **Browse** to choose a different run; **Reload Results** refreshes it if needed.
2. In **File > Settings > Regions of Interest**, click **Add ROI**. Select one
   or more electrodes, name the ROI, and click **Use ROI**. Repeat for each
   separate electrode or region. **Edit ROI** and **Remove** change the selected
   list entry. Every entry in this list gets its own FFT plot.
3. In Settings' **Analysis** tab, check **TENS Unit Stimulation Frequency (Hz)**
   (default 26 Hz). Click **Save** to apply and remember the ROI list and settings.
4. Choose **Group average** or one participant. Select a trigger code for one
   plot, or **All conditions** for every available attention trigger code.
5. Click **Create FFT Plot(s)** for the selected ROI/event scope. For scalp
   maps, **Create one paired-condition figure** starts checked when at least two
   cues are available. Choose two different cues under **Condition A** and
   **Condition B**, then click **Create Paired Scalp Map**. Uncheck that option
   to create one selected scalp map or, with **All conditions**, one separate
   scalp map per available cue.

The selection map shows the nose at the top and the participant's left on the
left. You can define ROIs before loading results. For separate C3 and C4 plots,
add two entries containing one electrode each; selecting both electrodes in one
entry creates one averaged ROI. The four example ROIs come
from the FPVS website; choose ROIs for your SSSEP analysis plan. Plotting reports
missing electrodes without changing the saved definition. **Cancel** in Settings
keeps the previous ROI list and frequency, but does not undo an explicit **Save
Custom ROI** in the selector. That button stores a reusable definition; use
**Add ROI** to include it in this plotting list. Replacing a saved definition
asks for confirmation. Removing a plotting entry does not delete its reusable
definition. Reusable definitions stay in `.sssep_rois.json`; the plotting list and frequency
stay in `.sssep_gui_settings.json` with the other app settings.

FFT plots mark the Settings frequency with a dashed line labeled **TENS Unit
Stimulation Frequency**. If that setting is blank, each condition uses its
recorded frequency when available. Without either frequency, FFT plots have no
marker; scalp maps require a frequency in Settings. Changing this setting does
not recalculate or modify saved FFT values.

The saved-results view requires the versioned `participant_fft_amplitudes.csv`
created by this workflow. If an older run reports missing provenance columns,
process its original BDF files once with the current version before plotting.
Older folders whose names begin with `run_` can still be loaded.

Each ROI and condition saves a separate FFT PNG directly in
`<selected run>/saved_fft_plots`. FFT filenames use
`Condition_ROI_FFT_Amplitude.png`, for example
`BothHands_Left_Hand_Central_ROI_FFT_Amplitude.png`. Spaces become underscores;
the full condition name distinguishes the two right-hand prompts. Group or
participant identity remains in each plot's title. With **All conditions**, three ROIs normally
create 12 FFT plots: one per ROI for trigger codes 11, 12, 21, and 22. Scalp maps
use the whole scalp and never multiply by the ROI list. In paired mode, the two
chosen cues appear on one PNG with a shared color scale so their amplitudes can
be compared directly; condition values and available participant cohorts are
aggregated separately and never pooled. For the usual study figures, first pair
`BothHands Left Hand` with `BothHands Right Hand`, then pair `HandAnkle Right
Hand` with `HandAnkle Right Ankle`. Unpaired **All conditions** retains one map
per trigger code. All conditions excludes baselines and conditions missing from
the selected participant.
If one plot fails, the others continue. The results box identifies each ROI,
trigger code, contributing participants, missing electrodes, and any failures.
Click **View New Plot** to open that folder. Repeated filenames get ` (2)`, ` (3)`,
and so on; earlier plots are preserved. No extra CSV/Excel files or per-plot
subfolders are created. Keep the original participant and group FFT CSVs for
future plotting. Older plot folders and exports remain untouched.
If one selected ROI electrode is missing for a participant, the remaining
selected electrodes are averaged; that participant is omitted only when none
remain. The group curve gives each contributing participant equal weight.

Scalp maps use the nearest saved FFT bin and show the actual bin in the results
box. Their filenames keep the participant/group, trigger code(s), actual
FFT-bin frequency information, and `scalp_map` suffix. Missing
participant/electrode values are omitted, so the participant
count can differ by electrode; the original `group_fft_amplitudes.csv` retains
these counts. Labels with no montage coordinates are listed in the results
box and left off the map; their values remain in the original FFT CSVs. No
missing value is replaced with zero.

For the processing method, see [FPVS parity](fpvs-parity.md). For code changes,
see the [code map](../architecture.md).

New processing uses the BioSemi 64 electrode montage for interpolation and scalp
maps. Earlier saved results keep their recorded montage; reprocess the original
BDF files to generate results using the new coordinates.
