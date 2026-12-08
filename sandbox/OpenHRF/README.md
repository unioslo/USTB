# OpenH-RF Contribution: USTB Datasets

This folder contains the proposal and conversion/packaging tools for
contributing USTB (UltraSound ToolBox) datasets to the
[OpenH-RF](https://github.com/open-h/OpenH-RF) initiative.

## Contents

| File | Description |
|------|-------------|
| `proposal.tex` | 2-page LaTeX proposal for the OpenH-RF RFP |
| `convert_ustb_to_openh_rf.py` | UFF -> zea HDF5 conversion (spec-compliant `zea.File.create`), grouped A-F |
| `make_submission.py` | Builds the submission: root `reconstruct.py`/`pipeline.yaml`/`LICENCE` + per-group data cards |
| `submission_template/` | Canonical `reconstruct.py`, `pipeline.yaml`, `LICENCE` (placed once at the submission root) |
| `validate_submission.py` | Validates every output `.hdf5` against the zea spec (`File.validate` / `File.validate_spec`) |
| `write_eval_reports.py` | Runs the `openh-rf-submission-eval` rubric and writes per-group + top-level reports |
| `export_openhrf_previews.m` | MATLAB: renders the canonical USTB DAS reference B-mode PNGs (catalog-matching) |
| `convert_ustb_to_openh_rf_matlab.m` | Legacy MATLAB prototype (superseded by the Python converter) |
| `generate_labels.m` | MATLAB script: DAS beamforming labels |
| `openhrf_download_subset.py` | Streams a frame range of an OpenH-RF zea file from the Hugging Face Hub into a small, MATLAB-readable (gzip) local file |
| `openhrf_to_uff.m` | MATLAB: OpenH-RF (zea) plane-wave HDF5 -> `uff.channel_data` (the reverse direction) |
| `openhrf_to_uff.py` | Python: OpenH-RF (zea) HDF5 -> USTB `ChannelData` / `.uff`, plane-wave and single-element (FSA/STA) transmits |
| `test_openhrf_to_uff.py` | Tests for `openhrf_to_uff.py` on simulated point-scatterer zea files |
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
ULMShare correction) and also supports **single-element transmits** (full
synthetic aperture / STA), e.g.
[NV-Raw2Insights-US](https://huggingface.co/datasets/nvidia/OpenH-RF/tree/main/nv-raw2insights-us).
Each single-element transmit becomes a spherical `uff.wave` with its source at
the firing element and `wave.delay = |element|/c + initial_times`, so that the
USTB transmit delay is the true `|pixel - element|/c`. Beamform those with
`mid.spherical_transmit_delay_model = "spherical"`; the default "hybrid" model
uses a plane-wave delay within 1 mm of the array.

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
(plane waves with per-transmit `initial_times`, and single-element IQ
transmits in both the NV-Raw2Insights-US and the `convert_ustb_to_openh_rf.py`
layouts) and check that USTB puts it at its true position and compounds the
transmits coherently.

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
