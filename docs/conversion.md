# Convert recordings

1. Open **Convert** with Ctrl+5 or ⌘5. **Add tanks or folders** searches
   subfolders for TDT blocks. When a folder contains both blocks and exports,
   it uses the raw blocks. Pick exports separately with **Add MAT/H5 files**.
   **Add from intake** reuses the recordings already open in Aurora.
2. Under **Save converted files**, choose MAT or HDF5. Click **Choose folder…**
   beside **Destination** and pick a location outside the raw TDT blocks.
3. Select the stores to keep and any splitting or TTL options. Use **Save
   preset…** to name these settings. Choose that name later in the dropdown
   or pass it to the CLI. Edits become **Custom** until saved.
4. Click **Convert**. Check the results for skipped files, warnings, and
   failures. **Open in Align** opens a new recording for analysis. A
   photometry analysis needs usable signal streams and event timestamps.

Aurora remembers the controls and last destination between launches. Presets
belong to the local user account and are shared with the CLI on that computer.
Switching presets leaves the destination alone. The input list resets when you
close the app.

## Formats and defaults

- MAT input needs a TDT-style top-level `data` struct readable by SciPy.
  MAT output uses the MATLAB v5 format with stream samples in rows and event
  timestamps in columns.
- For large recordings, choose HDF5. Photon Cruncher reads its own `.h5` and
  `.hdf5` structure with the root schema `photon-cruncher-recording-v1`.
  For example, a signal lives at `/data/streams/x465A/data` and cue onsets at
  `/data/epocs/St1_/onset`. MATLAB v7.3 MAT files and arbitrary third-party
  HDF5 layouts are unsupported.
- Defaults follow `tank2mat.m`. MAT output keeps streams and epocs, including
  camera and Tick events. It removes `Fi1r`, `Fi1d`, `Fi2r`, and `Fi2d`.
  Snippets, scalars, splitting, dual-fiber mode, and TTL changes start off.
  Additional exclusions use exact, comma-separated store names. At least one
  category must remain. TTL operations require epocs.

Source files stay untouched. Existing outputs are skipped. When different
inputs in a batch would produce the same filename, each gets a separate
subfolder. Cancelling stops between steps and keeps completed outputs.
Each recording includes JSON provenance in `data.photonConversion` with the
source path, app version, options, removed stores and warnings. Keep this in
mind when sharing recordings.

## Two-animal recordings

Enable **Split two animals into separate recordings** and choose the filename
convention. The first ID is side A and the second is side C. Leading zeros
are preserved. Use `Empty` for an unused ID, as in `001_PRL_VEH_Empty_NA_NA`.

| Task | Input name | Output names |
| --- | --- | --- |
| PRL or self-administration | `ID1_Task1_Treatment1_ID2_Task2_Treatment2` | `ID1_Task1_Treatment1`, `ID2_Task2_Treatment2` |
| VTO | `ID1_Task1_ID2_Task2` | `ID1_Task1`, `ID2_Task2` |

Each animal keeps its own recognized task events. VTO also separates
`Cam1` and `Cam2`. Single-fiber mode removes the opposite animal's 405, 465
and 560 signals. **Dual-fiber recording** retains both signal banks. Other
stores are shared unless excluded. Check any custom store names before use.
Split before adding PRL events. An unlabelled `levers` epoc alongside the
other animal's PRL events makes the split ambiguous.

## Task events

Conversion splits first, creates the requested events, applies **Use TTL
offsets as onsets**, then removes excluded stores. This lets you derive wheel
events before removing the camera epocs, for example.

- **PRL** uses `St1_`, `CL1_`, `IL1_`, `Pe1_` for A and the corresponding
  `2_` stores for C. On unsplit inputs, auto-detection uses a unique 405
  side in single-fiber mode or a unique active cue side. Choose A or C
  explicitly if both sides are active and ambiguous. Each split output uses
  its own side.
- A pellet from the lever onset through two seconds afterward, inclusive,
  counts as rewarded. Without pellet timestamps all responses are unrewarded.
  Missing or empty cue timestamps skip the affected output. Derived epocs
  include `levers`, plus `cRew`, `cNoRew`, `iRew`, `iNoRew`, `cueCor` and
  `cueInc` suffixed with A or C. Each event gets one code, following the
  current MATLAB helpers. Cue matches use the last strictly preceding cue.
- **Wheel** reads `Cam1` note indices 1–4 as `onWheel`, `offWheel`, `runStart`
  and `runStop`. Run this on a single recording after splitting.
- **WD cup events** reads `<output-stem>_leftCup.csv` and
  `<output-stem>_rightCup.csv` from the timestamp folder. Use columns
  `LeftStart` and `LeftStop` for the left cup, `RightStart` and `RightStop`
  for the right. Times are in seconds.
- **PRL to self-administration** copies `St1_`, `IL1_`, `CL1_` to `aRw_`,
  `aRL_`, `aLL_` respectively. The MATLAB mapping covers side A only.
- **Use TTL offsets as onsets** copies offsets into the onset field of
  matching PRL and self-administration cue and lever groups. Original offsets
  stay in place. Derived PRL events use the original onset timestamps.

Existing derived event names are protected. A missing prerequisite or name
collision skips the affected output with a reason. Review a representative
recording against your protocol before processing a new experiment.

## CLI

```bash
photon-cruncher-cli convert /path/to/tank --output-dir converted --format h5

photon-cruncher-cli convert 001_PRL_VEH_002_PRL_DRUG.mat --output-dir converted \
  --split --task prl --infusion prl

photon-cruncher-cli convert --save-preset "PRL HDF5" --format h5 --infusion prl
photon-cruncher-cli convert /path/to/block --output-dir converted \
  --preset "PRL HDF5" --ttl-side A
photon-cruncher-cli convert --list-presets
photon-cruncher-cli convert --delete-preset "PRL HDF5"
```

The CLI starts from defaults unless you select a preset. Explicit flags
override saved values. Boolean options have negative forms such as
`--no-remove-fi`. Pass space-separated names after `--exclude-streams` and
`--exclude-epocs`. Run `photon-cruncher-cli convert --help` for all options.

The command prints JSON. Use `--summary-json PATH` for an additional new
report file outside the inputs. Exit codes are 0 for success, 1 when every
output was skipped, 2 for invalid options and 3 for runtime errors including
partial failures. Check `converted`, `skipped` and `errors` in the report.
