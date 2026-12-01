# NERD Lab SSSEP Task and Analysis

Run the SSSEP attention task and analyze its BioSemi `.bdf` recordings from one
simple program. The task shows fullscreen body-part prompts and sends trigger
codes to BioSemi. The analysis applies automatic ocular ICA and tests paired cue
differences in amplitude, scalp distribution, and frequency specificity.

TENS stimulation is controlled outside this program.

## Start here

1. **First time?** Follow the [installation guide](docs/installation.md) and double-click **Setup Windows.cmd**.
2. **Running the study or analysis?** Follow the [user guide](docs/user-guide.md).
3. **Something went wrong?** See [troubleshooting](docs/troubleshooting.md).

Once set up, run **SSSEP** in PyCharm or right-click [main.py](main.py) and choose **Run**. The
launcher opens the task home. Use **View** to switch workflows:

- **SSSEP Task** has one **Start SSSEP Task** button. Each experiment
  collects the participant number, age, sex, handedness, and colorblind status,
  then runs both hands first followed by right hand/right ankle after an administrator
  handover and confirmation. Participant prompts are balanced and randomized
  with at most two identical prompts in a row, breaks, and optional countdowns.
  BioSemi markers use fixed `COM3`; confirmed test
  mode skips both participant information and markers.
- **Process Data** processes saved `.bdf` files and writes one **SSSEP Results.xlsx**
  workbook. It defaults to 25.47 and 26.36 Hz with C3 as the focus electrode.
  Compare the default left and right central regions or choose custom
  electrodes through **File > Settings > Regions of Interest**.
  Use **Generate Figures** on the same page to export the standard figures
  from the workbook to a folder you choose.
- **Generate FFT Plots** reopens an earlier FFT CSV to make participant/group
  electrode or ROI plots and scalp maps without processing the BDF files again.
  Define separate electrodes or ROIs through **File > Settings > Regions of
  Interest**. Choose one condition or plot all conditions for every listed ROI
  in one click. Scalp maps can also place two explicitly selected conditions
  side by side on one figure with a shared amplitude scale.

Edit session settings, participant text, and analysis options under **File >
Settings**. Click **Save** to keep changes after closing the app. The default
is 60 epochs per condition, or 120 overall (30 per prompt), with 2-second breaks.
Analysis uses both conditions' fixed codes; match the duration and count to your recordings.

Use one `.bdf` file per participant in an analysis batch. An optional date cutoff
uses the acquisition date in the BDF header. The workbook contains paired tests,
cue values, ICA decisions, and group FFTs. Full participant FFTs remain in
`participant_fft_amplitudes.csv` for custom plotting with **Generate FFT Plots**.
The FFT marker in Settings defaults to **26 Hz** and is independent of the
exact frequencies tested for attention.

## Where things live

| File or folder | What you use it for |
| --- | --- |
| [main.py](main.py) | **Run this file** to open the program. |
| [sssep_bdf_batch_processor.py](sssep_bdf_batch_processor.py) | Compatibility launcher for older PyCharm setups. |
| [sssep_batch/config.py](sssep_batch/config.py) | Advanced analysis settings and launcher defaults. |
| [docs/](docs/) | Setup, user guide, help, and method details. |
| [sssep_batch/](sssep_batch/) | Task and analysis code, grouped by job. |
| [tests/](tests/) | Checks to run after changing code. |

Keep EEG data, task logs, and results **outside this project folder**. Analysis
runs use new result folders so earlier results stay intact.

For code changes, use the [code map and testing steps](architecture.md).
The recording preprocessing and amplitude FFT build on the FPVS Toolbox;
see [method and verification details](docs/fpvs-parity.md).

Standalone scripts for the two exploratory attention comparisons, with separate
25.4/26.4 Hz and full 25–27 Hz raw/background-corrected analyses, are in
[research/](research/README.md).
