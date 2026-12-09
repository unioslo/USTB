# OpenH-RF Contribution: USTB Datasets

This folder contains the proposal and conversion/packaging tools for
contributing USTB (UltraSound ToolBox) datasets to the
[OpenH-RF](https://github.com/open-h/OpenH-RF) initiative.

## Contents

| File | Description |
|------|-------------|
| `proposal.tex` | 2-page LaTeX proposal for the OpenH-RF RFP |
| `convert_ustb_to_openh_rf.py` | UFF -> zea HDF5 conversion (spec-compliant `zea.File.create`), grouped A-F |
| `update_oslo_timing.py` | Checks the transmit timing of the published `oslo/` files against their UFF files on Zenodo; `--write` updates `initial_times` in a local copy |
| `make_submission.py` | Builds the submission: root `reconstruct.py`/`pipeline.yaml`/`LICENCE` + per-group data cards |
| `submission_template/` | Canonical `reconstruct.py`, `pipeline.yaml`, `LICENCE` (placed once at the submission root) |
| `validate_submission.py` | Validates every output `.hdf5` against the zea spec (`File.validate` / `File.validate_spec`) |
| `write_eval_reports.py` | Runs the `openh-rf-submission-eval` rubric and writes per-group + top-level reports |
| `export_openhrf_previews.m` | MATLAB: renders the canonical USTB DAS reference B-mode PNGs (catalog-matching) |
| `convert_ustb_to_openh_rf_matlab.m` | Legacy MATLAB prototype (superseded by the Python converter) |
| `generate_labels.m` | MATLAB script: DAS beamforming labels |
| `openhrf_download_subset.py` | Streams a frame range of an OpenH-RF zea file from the Hugging Face Hub into a small, MATLAB-readable (gzip) local file |
| `openhrf_to_uff.m` | MATLAB: OpenH-RF (zea) plane-wave HDF5 -> `uff.channel_data` (the reverse direction) |
| `openhrf_to_uff.py` | Python: OpenH-RF (zea) HDF5 -> USTB `ChannelData` / `.uff`: plane-wave, single-element (STAI/FSA), focused and diverging-wave transmits |
| `test_openhrf_to_uff.py` | Tests for `openhrf_to_uff.py` on simulated point-scatterer zea files, and of the round trip with `convert_ustb_to_openh_rf.py` |
| `ULMShare_openhrf_to_uff_example.m` | MATLAB example: ULMShare mouse-brain IQ data -> UFF -> DAS B-mode and power Doppler |
| `nv_raw2insights_us_example.py` | Python example: one NV-Raw2Insights-US FSA sample -> USTB DAS, compared with the stored zea DAS image |
| `technion_bladder_example.py` | Python example: one streamed Technion bladder frame -> USTB scanline DAS sector B-mode, next to the dataset's reference image |

## Reading OpenH-RF data into USTB

`openhrf_to_uff.m` converts OpenH-RF plane-wave acquisitions (currently tested on
[ULMShare](https://huggingface.co/datasets/nvidia/OpenH-RF/tree/main/ulmshare))
to `uff.channel_data`. The ULMShare files are 60-370 GB each and their raw data
is Blosc-compressed, so first stream a frame subset to a local file:

```bash
pip install h5py hdf5plugin huggingface_hub numpy
python openhrf_download_subset.py \
    --source hf://nvidia/OpenH-RF/ulmshare/data/mouse_10_acquisition_1_zea.hdf5 \
    --output C:/Data/OpenH-RF/ulmshare/mouse_10_acquisition_1_frames_20000_20399.hdf5 \
    --first-frame 20000 --n-frames 400
```

then in MATLAB:

```matlab
channel_data = openhrf_to_uff('C:/Data/OpenH-RF/ulmshare/mouse_10_acquisition_1_frames_20000_20399.hdf5');
```

The zea transmit timing (`t0_delays` with min 0, `initial_times`) is mapped to
the USTB origin-referenced plane-wave model as
`wave.delay = initial_times - t_origin`, where `t_origin` is the time the zea
wavefront crosses the origin. See `ULMShare_openhrf_to_uff_example.m` for a
full B-mode / power-Doppler example.

### Python (no MATLAB needed)

`openhrf_to_uff.py` does the same conversion in Python (same time mapping and
ULMShare correction) and supports all four transmit types, found per transmit:

| zea transmit | USTB `uff.wave` | `wave.delay` |
|---|---|---|
| plane wave (`focus_distances` 0 or inf) | plane, direction from `polar_angles`/`azimuth_angles` | `initial_times - t_origin` |
| single element (one non-zero `tx_apodizations`), STAI/FSA | spherical, source at the firing element | `initial_times + \|element\|/c - t0` |
| focused (`focus_distances > 0`) | spherical, source at `transmit_origins + focus_distances * v` | `initial_times - t_origin` |
| diverging (`focus_distances < 0`) | spherical, source behind the array, same expression | `initial_times - t_origin` |

`t_origin` is the time at which the wavefront crosses the origin, from the
stored `t0_delays`; USTB's transmit delay is zero there. The single-element
delay makes the USTB transmit delay the true `|pixel - element|/c`, e.g. for
[NV-Raw2Insights-US](https://huggingface.co/datasets/nvidia/OpenH-RF/tree/main/nv-raw2insights-us).
Beamform single-element and focused transmits with
`mid.spherical_transmit_delay_model = "spherical"`; the default "hybrid" model
uses a plane-wave delay within 1 mm of the source depth.

```bash
pip install h5py hdf5plugin huggingface_hub   # in the USTB Python environment
python openhrf_to_uff.py input_zea.hdf5 output.uff [--first-frame 0] [--n-frames 400]
python nv_raw2insights_us_example.py          # downloads one 232 MB sample
python technion_bladder_example.py            # streams one 54 MB frame of a 6 GB sweep
python -m pytest sandbox/OpenHRF/test_openhrf_to_uff.py   # from the repository root
```

```python
from openhrf_to_uff import openhrf_to_uff
channel_data = openhrf_to_uff("input_zea.hdf5")   # pyuff_ustb ChannelData
```

The tests simulate a point scatterer directly in the zea time convention
(plane, focused and diverging waves with per-transmit `initial_times`, RF and
IQ, and single-element transmits in both the NV-Raw2Insights-US and the
`convert_ustb_to_openh_rf.py` layouts) and check that USTB puts it at its true
position and compounds the transmits coherently. They also take USTB waves of
all four types through `convert_ustb_to_openh_rf.py` and back.

#### The USTB contributions and their transmit timing

The USTB contributions are in
[`oslo/`](https://huggingface.co/datasets/nvidia/OpenH-RF/tree/main/oslo) on the
Hub (35 files: plane-wave, focused, diverging-wave and STAI).
`convert_ustb_to_openh_rf.py` writes them with

`initial_times = initial_time + wave.delay + t_origin`

where `t_origin` is the time, counted from the first element firing, at which
USTB's transmit delay model is zero: the wavefront crossing the origin for
plane, focused and diverging waves, and `-|element|/c` for a single element.
Such files have "Transmit timing v2" in their description, and
`openhrf_to_uff.py` gives the `wave.delay` + `initial_time` of the UFF file back
(`test_round_trip_from_ustb`). `update_oslo_timing.py` checks every published
file against its UFF file on Zenodo and, with `--write`, updates
`initial_times` in a local copy (`--only NAME` for some of the files).

The files first published on the Hub (no "Transmit timing v2" in the
description) were written by an earlier version of the script:

| Files | Published `initial_times` |
|---|---|
| 24 plane-wave, focused and diverging-wave files | 20-97 ns late, by an amount that varies with the steering angle: zea's first arrival at the origin was used for `t_origin`, which is up to `pitch/(2c)` later than the wavefront when no element is at the origin. `openhrf_to_uff.py` corrects this exactly (`ustb_correction`, default on) |
| 4 motion files (`ARFI_dataset`, `SWE_L7_type_*`) and 3 Field II STAI files | correct |
| 4 Verasonics STAI files (`L7_STA_TheGB`, `STAI_UFF_CIRS_phantom`, `experimental_STAI_dynamic_range`, `experimental_dynamic_range_phantom`) | 1.67 us late (first two) and 2.33 us (last two): the offset in `wave.delay` (lens and centre of the pulse) was dropped, so the images are 1.3 and 1.7 mm too deep. This is not in the file: `openhrf_to_uff.py` warns and cannot restore it |

Checks of the present converter: for all 35 files the timing it gives equals
that of the UFF file to within 0.001 ns; run end to end on six UFF files
(`L7_CPWC_TheGB`, `L7_FI_TheGB`, `L7_DW_TheGB`, `L7_STA_TheGB`,
`FI_P4_cysts_center`, `PICMUS_numerical_calib_v2`) it gives the published files
with only `initial_times` and the description changed; and `L7_STA_TheGB` beamformed with zea matches the DAS image MATLAB stored in
the UFF file at zero shift (it was 1.36 mm off). For
`experimental_STAI_dynamic_range` the shift against the stored DAS image,
extrapolated to zero depth, is 0.01 mm (10 ns) with the present timing and
1.72 mm (2341 ns) with the published one; that stored image is also stretched
2.3 % in depth, as if made with about 1503 m/s.

For a single element, `wave.delay` holds `|element|/c` for the sound speed of the
wave (`wave.sound_speed`), which in the two experimental dynamic range files
(1540 m/s) is not that of the channel data (1470 m/s). The converter uses the
former: the transmits then all have the same offset, as the recorded data has
(the signal from element i to j equals that from j to i to within 2 ns rms).
Beamformed as it is, the UFF file itself gives the transmits offsets that differ
by up to 0.59 us over the aperture.

The STAI UFF files store their sources as (distance, azimuth = +/-pi/2) in single
precision, which `pyuff_ustb` turns into z = -8e-10 m: the Python DAS then takes
them for diverging waves. `openhrf_to_uff.py` puts the source exactly on the
array, so its STAI output is not affected.

The [Technion bladder](https://huggingface.co/datasets/nvidia/OpenH-RF/tree/main/technion/bladder)
files store their focused, one-line-per-transmit sector scan as plane waves
(`focus_distances = inf`) at the line angles with zero `t0_delays`; the focused
transmit itself is not stored. `openhrf_to_uff.py` returns steered plane waves,
which is exact for scanline beamforming (`transmit_apodization.window =
Window.scanline`, as in `technion_bladder_example.py`) but not for anything
that needs the full transmit wavefield. IQ data is assumed to be demodulated against the sample
time within each transmit (`n/fs`).

## PICMUS policy

PICMUS-sourced acquisitions are **excluded** from this submission, with one
exception: `PICMUS_numerical_calib_v2`. That numerical-calibration acquisition was
created by the USTB group in a follow-up to the PICMUS effort, so it is retained
(and documented as such in the group E data card). The excluded PICMUS files are
the in-vivo carotid (`PICMUS_carotid_cross`, `PICMUS_carotid_long`), the
experimental resolution/contrast (`PICMUS_experiment_*`), and the simulated
resolution/contrast (`PICMUS_simulation_*`) acquisitions.

## Submission layout

The submission is packaged as **6 application sub-datasets** (one data card each):

| Group | Folder | Tier | Acquisitions |
|---|---|---|---|
| A | `A_cardiac` | in-vivo human | 3 |
| B | `B_carotid` | in-vivo human | 3 |
| C | `C_verasonics_phantom` | phantom | 15 |
| D | `D_alpinion_phantom` | phantom | 4 |
| E | `E_simulation` | simulation | 12 (incl. 1 PICMUS calibration) |
| F | `F_motion` | phantom (SWE/ARFI) | 4 |

**Total: 41 eligible channel-capture acquisitions.** Four UFF files referenced in
the proposal (`reference_RTB_data`, `invitro_20`, `insilico_20`,
`insilico_side_100_M45`) contain only beamformed data (no raw channel data) and
are therefore not eligible for OpenH-RF (which requires `/data/raw_data`).

The submission **root** holds a single `reconstruct.py`, `pipeline.yaml` and
`LICENCE` (CC BY 4.0) that cover the whole collection — `reconstruct.py` is
geometry-driven and recurses into every group folder. Each **group folder** holds
its `*.hdf5` (zea), `README.md` (data card), and `*_bmode.png` / `*_zea_bmode.png`
reference reconstructions.

## Quick start

The conversion/reconstruction tooling requires `zea` (>= v0.1.0a3; we used v0.1.0)
and `pyuff-ustb`. We use the OpenH-RF environment (`uv sync` in the OpenH-RF repo)
which pins `zea`, plus `uv pip install pyuff-ustb`.

```bash
# 1. Convert all UFF datasets to zea HDF5, grouped into A-F
python convert_ustb_to_openh_rf.py --input C:/Data/USTB_data \
    --output C:/Data/USTB_data/openh_rf_submission

# 2. Build the root reconstruct.py / pipeline.yaml / LICENCE and per-group data cards
python make_submission.py --output C:/Data/USTB_data/openh_rf_submission

# 3. Render reference B-mode PNGs (one root script reconstructs every group folder)
python C:/Data/USTB_data/openh_rf_submission/reconstruct.py

# 4. (optional) Validate + self-evaluate the submission
python validate_submission.py
python write_eval_reports.py
```

## Dataset source

All datasets are hosted on Zenodo:
- **Record 20261898**: https://zenodo.org/records/20261898
- **License**: MIT (code), CC BY 4.0 (data contribution to OpenH-RF)

## Links

- OpenH-RF: https://github.com/open-h/OpenH-RF
- USTB: https://github.com/unioslo/USTB
- USTB website: https://www.ultrasoundtoolbox.com
