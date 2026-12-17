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
4. Click **Convert**. A red progress bar marks failed or partially successful
   runs. Check the first error for the filename and the expected naming
   pattern, then see **Results** for each file. **Open in Align** opens a new recording for analysis. A
   photometry analysis needs usable signal streams and event timestamps.

Aurora remembers the controls and last destination between launches. Presets
belong to the local user account and are shared with the CLI on that computer.
Switching presets leaves the destination alone. The input list resets when you
close the app. Older presets keep their settings. Any retired event creator
is reset to **Do not create events**.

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
- **Keep stream channels** starts with A, B and C checked. **A only** unchecks
  B and C in one click. These controls filter three-digit wavelength stores
  such as `x405A`, `x465B` and `x560C`. They leave auxiliary stores and epocs
  alone. You can still exclude individual stream or epoc names. For a single
  animal recorded on A, leave splitting off and choose **A only**.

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
`Cam1` and `Cam2`. Single-fiber mode removes the opposite animal's wavelength
streams. **Dual-fiber recording** retains both signal banks. Channel filters
apply to both output files, so keep A and C checked for a paired recording
when both animals need photometry. Other stores are shared unless excluded.
Split before adding PRL events. An unlabelled `levers` epoc alongside the
other animal's PRL events makes the split ambiguous.

## Task events

Conversion splits first, applies the A/B/C channel filters, creates events,
applies **Use TTL offsets as onsets**, then removes individually excluded
stores. This lets you use a source epoc to create a new event and exclude
the original epoc from the saved recording.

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
- **PRL to self-administration** copies `St1_`, `IL1_`, `CL1_` to `aRw_`,
  `aRL_`, `aLL_` and `St2_`, `IL2_`, `CL2_` to `bRw_`, `bRL_`, `bLL_`,
  respectively. **All available sides** converts every complete group and
  warns about incomplete groups. You can select just A, just B or require
  both groups. When splitting, the first animal gets A TTLs and the second
  gets B TTLs. The second animal's photometry streams are C.
- **Use TTL offsets as onsets** copies offsets into the onset field of
  matching PRL and self-administration cue and lever groups. Original offsets
  stay in place. Derived PRL events use the original onset timestamps.

Existing derived event names are protected. A missing prerequisite or name
collision skips the affected output with a reason. Review a representative
recording against your protocol before processing a new experiment.

## CLI

```bash
photon-cruncher-cli convert /path/to/tank --output-dir converted --format h5

# Keep A streams while creating both sets of self-administration events
photon-cruncher-cli convert /path/to/block --output-dir converted \
  --no-streams-b --no-streams-c --infusion prl-to-sa --sa-ttl-side both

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
