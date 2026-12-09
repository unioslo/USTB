"""Convert USTB UFF datasets to the OpenH-RF (zea) HDF5 format.

Reads ``.uff`` files (via ``pyuff-ustb``) and writes spec-compliant ``zea``
HDF5 files using ``zea.File.create``. The output satisfies the OpenH-RF
submission requirements: a ``/data/raw_data`` array of shape
``(n_frames, n_tx, n_ax, n_el, n_ch)``, a fully populated ``/scan`` group
(``t0_delays``, ``focus_distances``, ``polar_angles``, ``transmit_origins`` …),
a ``/probe`` group with ``probe_geometry``, and the ``zea_version`` root
attribute that the OpenH-RF evaluator requires.

The USTB transmit model is geometry-based (each ``uff.wave`` stores a virtual
source plus a wavefront type). zea instead stores explicit per-element
``t0_delays`` together with ``focus_distances`` / ``polar_angles`` /
``transmit_origins`` that select the first/last-arrival wavefront logic. This
script maps between the two with the same ``t0_delays`` as ``zea``'s own
``compute_t0_delays_planewave`` / ``compute_t0_delays_focused`` helpers, and
sets ``initial_times`` so that every pixel is sampled at the same time as in the
USTB beamformer (see ``_build_transmit_fields``). ``openhrf_to_uff.py`` is the
inverse; ``test_openhrf_to_uff.py`` checks the round trip.

Supported transmit types: coherent plane-wave compounding (CPWC), focused
imaging (FI), diverging waves (DW) and synthetic transmit aperture (STA).

Datasets are grouped into application sub-datasets (A-F) for OpenH-RF, and the
PICMUS in-vivo / experiment / simulation acquisitions are excluded
(``PICMUS_numerical_calib_v2`` is kept, with its PICMUS origin documented in the
group E data card).

Usage::

    python convert_ustb_to_openh_rf.py --input C:/Data/USTB_data \
        --output C:/Data/USTB_data/openh_rf_submission

Requirements::

    pip install pyuff-ustb zea numpy
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import numpy as np

os.environ.setdefault("KERAS_BACKEND", "jax")

# ---------------------------------------------------------------------------
# Dataset registry: group -> list of (filename, probe, probe_type, view, notes)
# Groups map to OpenH-RF application sub-datasets A-F.
# The six excluded PICMUS files are simply absent from this list.
# ---------------------------------------------------------------------------
GROUPS: dict[str, dict] = {
    "A_cardiac": {
        "pretty": "In-vivo cardiac (Verasonics P4-2)",
        "tier": "in-vivo-human",
        "datasets": [
            {"filename": "Verasonics_P2-4_parasternal_long_subject_1.uff", "probe": "P4-2", "probe_type": "phased", "view": "parasternal long-axis"},
            {"filename": "Verasonics_P2-4_parasternal_long_small.uff", "probe": "P4-2", "probe_type": "phased", "view": "parasternal long-axis"},
            {"filename": "Verasonics_P2-4_apical_four_chamber_subject_1.uff", "probe": "P4-2", "probe_type": "phased", "view": "apical four-chamber"},
        ],
    },
    "B_carotid": {
        "pretty": "In-vivo carotid (Verasonics L7-4)",
        "tier": "in-vivo-human",
        "datasets": [
            {"filename": "L7_FI_carotid_cross_1.uff", "probe": "L7-4", "probe_type": "linear", "view": "carotid cross-section"},
            {"filename": "L7_FI_carotid_cross_2.uff", "probe": "L7-4", "probe_type": "linear", "view": "carotid cross-section"},
            {"filename": "L7_FI_carotid_cross_sub_2.uff", "probe": "L7-4", "probe_type": "linear", "view": "carotid cross-section"},
        ],
    },
    "C_verasonics_phantom": {
        "pretty": "Phantom (Verasonics L7-4 / P4)",
        "tier": "phantom",
        "datasets": [
            {"filename": "experimental_STAI_dynamic_range.uff", "probe": "L7-4", "probe_type": "linear", "view": "STA dynamic range phantom"},
            {"filename": "experimental_dynamic_range_phantom.uff", "probe": "L7-4", "probe_type": "linear", "view": "dynamic range phantom"},
            {"filename": "STAI_UFF_CIRS_phantom.uff", "probe": "L7-4", "probe_type": "linear", "view": "CIRS phantom (STA)"},
            {"filename": "L7_CPWC_193328.uff", "probe": "L7-4", "probe_type": "linear", "view": "CPWC phantom"},
            {"filename": "L7_FI_IUS2018.uff", "probe": "L7-4", "probe_type": "linear", "view": "focused phantom"},
            {"filename": "L7_FI_Verasonics.uff", "probe": "L7-4", "probe_type": "linear", "view": "focused phantom"},
            {"filename": "L7_FI_Verasonics_CIRS.uff", "probe": "L7-4", "probe_type": "linear", "view": "CIRS phantom (focused)"},
            {"filename": "L7_FI_Verasonics_CIRS_points.uff", "probe": "L7-4", "probe_type": "linear", "view": "CIRS point targets"},
            {"filename": "P4_FI_121444_45mm_focus.uff", "probe": "P4-1", "probe_type": "phased", "view": "focused phased-array phantom"},
            {"filename": "FI_P4_point_scatterers.uff", "probe": "P4-2", "probe_type": "phased", "view": "Verasonics P4-2 focused point scatterers"},
            {"filename": "FI_P4_cysts_center.uff", "probe": "P4-2", "probe_type": "phased", "view": "Verasonics P4-2 focused cyst phantom"},
            {"filename": "L7_CPWC_TheGB.uff", "probe": "L7-4", "probe_type": "linear", "view": "CPWC (Generalized Beamformer)"},
            {"filename": "L7_FI_TheGB.uff", "probe": "L7-4", "probe_type": "linear", "view": "focused (Generalized Beamformer)"},
            {"filename": "L7_DW_TheGB.uff", "probe": "L7-4", "probe_type": "linear", "view": "diverging wave (Generalized Beamformer)"},
            {"filename": "L7_STA_TheGB.uff", "probe": "L7-4", "probe_type": "linear", "view": "synthetic transmit aperture (Generalized Beamformer)"},
            # Note: reference_RTB_data.uff and invitro_20.uff are beamformed-only (no raw
            # channel data) and are therefore not eligible for OpenH-RF.
        ],
    },
    "D_alpinion_phantom": {
        "pretty": "Phantom (Alpinion L3-8)",
        "tier": "phantom",
        "datasets": [
            {"filename": "Alpinion_L3-8_FI_hypoechoic.uff", "probe": "L3-8", "probe_type": "linear", "view": "focused hypoechoic cyst"},
            {"filename": "Alpinion_L3-8_FI_hyperechoic_scatterers.uff", "probe": "L3-8", "probe_type": "linear", "view": "focused hyperechoic scatterers"},
            {"filename": "Alpinion_L3-8_CPWC_hypoechoic.uff", "probe": "L3-8", "probe_type": "linear", "view": "CPWC hypoechoic cyst"},
            {"filename": "Alpinion_L3-8_CPWC_hyperechoic_scatterers.uff", "probe": "L3-8", "probe_type": "linear", "view": "CPWC hyperechoic scatterers"},
        ],
    },
    "E_simulation": {
        "pretty": "Simulation (Field II)",
        "tier": "simulation",
        "datasets": [
            {"filename": "FieldII_CPWC_simulation_v2.uff", "probe": "L7-4", "probe_type": "linear", "view": "CPWC simulation"},
            {"filename": "FieldII_CPWC_point_scatterers_res_v2.uff", "probe": "L7-4", "probe_type": "linear", "view": "CPWC point scatterers"},
            {"filename": "FieldII_STAI_dynamic_range.uff", "probe": "L7-4", "probe_type": "linear", "view": "STA dynamic range"},
            {"filename": "FieldII_STAI_simulated_dynamic_range.uff", "probe": "L7-4", "probe_type": "linear", "view": "STA dynamic range"},
            # Website preview uses /channel_data_speckle; /channel_data is the string-grid target.
            {"filename": "FieldII_STAI_uniform_fov.uff", "probe": "L7-4", "probe_type": "linear", "view": "STA uniform FOV (speckle)", "uff_path": "channel_data_speckle"},
            {"filename": "FieldII_P4_point_scatterers.uff", "probe": "P4-1", "probe_type": "phased", "view": "phased-array point scatterers"},
            {"filename": "FieldII_speckle_DMASsimulation300000pts.uff", "probe": "L7-4", "probe_type": "linear", "view": "dense speckle"},
            {"filename": "speckle_sim_FI_P4_probe_apod_1_speckle_long_many_angles.uff", "probe": "P4-1", "probe_type": "phased", "view": "blocked array (full aperture)"},
            {"filename": "speckle_sim_FI_P4_probe_apod_2_speckle_long_many_angles.uff", "probe": "P4-1", "probe_type": "phased", "view": "blocked array (1/3 aperture)"},
            {"filename": "speckle_sim_FI_P4_probe_apod_3_speckle_long_many_angles.uff", "probe": "P4-1", "probe_type": "phased", "view": "blocked array (1/2 aperture)"},
            # Note: insilico_20.uff and insilico_side_100_M45.uff are beamformed-only (no raw
            # channel data) and are therefore not eligible for OpenH-RF.
            # Kept PICMUS file: numerical calibration only. PICMUS origin documented in data card.
            {"filename": "PICMUS_numerical_calib_v2.uff", "probe": "L7-4", "probe_type": "linear", "view": "numerical calibration (PICMUS-derived)", "picmus_origin": True},
        ],
    },
    "F_motion": {
        "pretty": "Motion estimation (SWE / ARFI, Verasonics L7-4)",
        "tier": "phantom",
        "datasets": [
            {"filename": "ARFI_dataset.uff", "probe": "L7-4", "probe_type": "linear", "view": "ARFI push-track"},
            {"filename": "SWE_L7_type_I.uff", "probe": "L7-4", "probe_type": "linear", "view": "shear wave elastography (type I)"},
            {"filename": "SWE_L7_type_III.uff", "probe": "L7-4", "probe_type": "linear", "view": "shear wave elastography (type III)"},
            {"filename": "SWE_L7_type_IV.uff", "probe": "L7-4", "probe_type": "linear", "view": "shear wave elastography (type IV)"},
        ],
    },
}

# Version of the transmit time mapping (see _build_transmit_fields), written into
# the file description so that openhrf_to_uff.py knows how to read the file back.
# Files without it are version 1: first arrival at the origin as time reference,
# and no wave.delay in the Verasonics single-element files.
TIMING_VERSION = 2
TIMING_NOTE = f"Transmit timing v{TIMING_VERSION}."

# STA detection: a focused/diverging virtual source whose |z| is below this
# threshold is treated as a single-element synthetic-aperture transmit.
STA_Z_THRESHOLD_M = 1.0e-3


def _read_channel_data(filepath: Path, uff_path: str = "channel_data"):
    from pyuff_ustb.objects.uff import Uff

    uff = Uff(str(filepath))
    try:
        return uff.read(uff_path)
    except Exception as exc:  # noqa: BLE001
        print(f"    no {uff_path} ({exc})")
        return None


def _probe_geometry(probe) -> np.ndarray:
    n_el = int(probe.N_elements)
    geom = np.zeros((n_el, 3), dtype=np.float32)
    geom[:, 0] = np.asarray(probe.x, dtype=np.float32).ravel()
    if probe.y is not None:
        geom[:, 1] = np.asarray(probe.y, dtype=np.float32).ravel()
    if probe.z is not None:
        geom[:, 2] = np.asarray(probe.z, dtype=np.float32).ravel()
    return geom


def _beam_direction(polar: float, azimuth: float) -> np.ndarray:
    """zea beam direction v = (sin p cos a, sin p sin a, cos p)."""
    return np.array(
        [np.sin(polar) * np.cos(azimuth), np.sin(polar) * np.sin(azimuth), np.cos(polar)]
    )


def _build_transmit_fields(channel_data, probe_geometry: np.ndarray, sound_speed: float):
    """Map the USTB wave sequence onto zea transmit fields.

    Returns a dict with ``t0_delays`` ``(n_tx, n_el)``, ``tx_apodizations``
    ``(n_tx, n_el)``, ``focus_distances`` ``(n_tx,)``, ``polar_angles``
    ``(n_tx,)``, ``azimuth_angles`` ``(n_tx,)``, ``transmit_origins``
    ``(n_tx, 3)``, ``wave_delays`` ``(n_tx,)`` and ``init_correction``
    ``(n_tx,)``.

    ``t0_delays`` are those of ``zea.beamform.delays.compute_t0_delays_planewave``
    / ``compute_t0_delays_focused`` (the first element fires at t = 0), computed
    here with numpy so that this function needs no zea.

    ``init_correction`` is the time, on that zea clock, of the event at which the
    USTB transmit delay model of ``midprocess.das`` is zero, so that
    ``initial_times = initial_time + wave.delay + init_correction``
    (see ``uff_to_zea``):

    * plane wave: the wavefront crosses the origin, ``-min((r_e . v)/c)``;
    * focused wave (source ``s`` in front of the array): the wave converges on
      ``s`` at ``T = max(|r_e - s|)/c`` and USTB's delay ``(|s| -/+ |p - s|)/c``
      is zero at the origin: ``T - |s|/c``;
    * diverging wave (``s`` behind the array): the wave left ``s`` at
      ``T = -min(|r_e - s|)/c`` and USTB's delay is ``(|p - s| - |s|)/c``:
      ``T + |s|/c``;
    * single element ``e`` (synthetic transmit aperture): the element fires at 0
      and USTB's delay is ``(|p - e| + |e|)/c``: ``-|e|/c``. Here ``c`` is
      ``wave.sound_speed``, the sound speed ``wave.delay`` was made with
      (``@verasonics/create_sta_channeldata.m``: ``wave.delay = (|e| -
      offset)/c``). In ``experimental_STAI_dynamic_range`` and
      ``experimental_dynamic_range_phantom`` that is 1540 m/s while the channel
      data has 1470 m/s; with the latter the transmits would get offsets that
      differ by up to 0.59 us over the aperture, where the recorded data has
      none (the signal from element i to j equals that from j to i to within
      2 ns rms).

    Timing version 1 of this script used zea's first arrival at the origin,
    ``min(t0_delays + |r_e|/c)``, for the first three. With no element at the
    origin that is up to ``pitch/(2 c)`` too late, by an amount that depends on
    the steering angle. It also cancelled ``wave.delay`` for the Verasonics
    single-element files, which put their images 1 to 2 mm too deep.
    """
    sequence = channel_data.sequence
    if not isinstance(sequence, (list, tuple)):
        sequence = [sequence]
    n_tx = len(sequence)
    n_el = probe_geometry.shape[0]
    elements = probe_geometry.astype(np.float64)

    t0_delays = np.zeros((n_tx, n_el), dtype=np.float64)
    tx_apod = np.ones((n_tx, n_el), dtype=np.float32)
    focus_distances = np.zeros(n_tx, dtype=np.float32)
    polar_angles = np.zeros(n_tx, dtype=np.float32)
    azimuth_angles = np.zeros(n_tx, dtype=np.float32)
    transmit_origins = np.zeros((n_tx, 3), dtype=np.float32)
    wave_delays = np.zeros(n_tx, dtype=np.float64)
    init_correction = np.zeros(n_tx, dtype=np.float64)

    for i, wave in enumerate(sequence):
        wave_delays[i] = float(wave.delay) if wave.delay is not None else 0.0
        src = wave.source
        az = float(src.azimuth)
        el = float(src.elevation)
        dist = float(src.distance)

        if not np.isfinite(dist):
            # Plane wave: USTB azimuth/elevation are the steering angles, which
            # map directly to zea polar/azimuth (v = sin(p)cos(a), sin(p)sin(a), cos(p)).
            polar_angles[i] = az
            azimuth_angles[i] = el
            focus_distances[i] = 0.0  # plane wave
            projection = elements @ _beam_direction(az, el) / sound_speed
            t0_delays[i] = projection - projection.min()
            init_correction[i] = -projection.min()
            continue

        sx, sy, sz = float(src.x), float(src.y), float(src.z)
        if abs(sz) < STA_Z_THRESHOLD_M:
            # Synthetic transmit aperture: virtual source sits on the array
            # surface -> single-element transmit. The active element fires at
            # t=0 and all other elements are masked via tx_apodization=0.
            active = int(np.argmin(np.linalg.norm(elements - np.array([sx, sy, sz]), axis=1)))
            tx_apod[i] = 0.0
            tx_apod[i, active] = 1.0
            transmit_origins[i] = probe_geometry[active]
            # fd=0 is interpreted as plane-wave in zea; use a short virtual source next to
            # the element so spherical STA propagation is used (with one active element
            # zea's transmit time is |pixel - element|/c whatever the virtual source).
            focus_distances[i] = -1e-3
            polar_angles[i] = np.pi / 2
            # wave.delay holds |e|/c for the sound speed of the wave, which is not
            # always that of the channel data (see the docstring)
            wave_speed = getattr(wave, "sound_speed", None)
            if wave_speed is None or not np.isfinite(wave_speed) or wave_speed <= 0:
                wave_speed = sound_speed
            init_correction[i] = -np.linalg.norm(elements[active]) / float(wave_speed)
            continue

        # Focused (sz > 0) or diverging (sz < 0) wave with a finite virtual source.
        source = np.array([sx, sy, sz], dtype=np.float64)
        norm = float(np.linalg.norm(source))
        fd_signed = np.sign(sz) * norm
        v = source / fd_signed  # so that origin(0) + fd_signed * v == source
        # Signed in-plane (x-z) steering angle so that left/right beams of a
        # sector scan map to negative/positive polar angles (zea v = (sin p cos a,
        # sin p sin a, cos p); imaging is in the x-z plane so azimuth ~ 0).
        focus_distances[i] = fd_signed
        polar_angles[i] = np.arctan2(v[0], v[2])
        azimuth_angles[i] = np.arctan2(v[1], np.hypot(v[0], v[2]))
        # The stored (float32) focus and angles define the virtual source for zea
        stored = float(focus_distances[i]) * _beam_direction(
            float(polar_angles[i]), float(azimuth_angles[i])
        )
        to_source = np.linalg.norm(elements - stored, axis=1) / sound_speed
        if sz > 0:  # the elements furthest from the focus fire first
            t0_delays[i] = to_source.max() - to_source
            init_correction[i] = to_source.max() - np.linalg.norm(stored) / sound_speed
        else:  # the elements closest to the source fire first
            t0_delays[i] = to_source - to_source.min()
            init_correction[i] = -to_source.min() + np.linalg.norm(stored) / sound_speed

    return {
        "t0_delays": t0_delays.astype(np.float32),
        "tx_apodizations": tx_apod,
        "focus_distances": focus_distances,
        "polar_angles": polar_angles,
        "azimuth_angles": azimuth_angles,
        "transmit_origins": transmit_origins,
        "wave_delays": wave_delays,
        "init_correction": init_correction,
    }


def _reshape_raw(data: np.ndarray):
    """USTB (n_ax, n_el[, n_tx[, n_frames]]) -> zea (n_frames, n_tx, n_ax, n_el, n_ch)."""
    data = np.asarray(data)
    while data.ndim < 4:
        data = data[..., np.newaxis]  # pad trailing wave/frame dims
    # now (n_ax, n_el, n_tx, n_frames)
    data = np.transpose(data, (3, 2, 0, 1))  # (n_frames, n_tx, n_ax, n_el)
    if np.iscomplexobj(data):
        raw = np.stack([data.real, data.imag], axis=-1).astype(np.float32)  # n_ch=2 (IQ)
        is_iq = True
    else:
        raw = data[..., np.newaxis].astype(np.float32)  # n_ch=1 (RF)
        is_iq = False
    return raw, is_iq


def uff_to_zea(channel_data, meta: dict):
    """Build (data, scan, probe, metadata) dicts for ``zea.File.create``."""
    sound_speed = float(channel_data.sound_speed)
    probe_geometry = _probe_geometry(channel_data.probe)

    raw, is_iq = _reshape_raw(channel_data.data)

    center_frequency = 0.0
    if getattr(channel_data, "pulse", None) is not None and channel_data.pulse.center_frequency is not None:
        center_frequency = float(channel_data.pulse.center_frequency)
    modulation_frequency = float(channel_data.modulation_frequency or 0.0)
    if center_frequency <= 0:
        center_frequency = modulation_frequency

    tx = _build_transmit_fields(channel_data, probe_geometry, sound_speed)
    n_tx = tx["t0_delays"].shape[0]

    initial_time = float(channel_data.initial_time or 0.0)
    # USTB computes the data sample for a pixel as
    #   (rx_tof + tx_model - wave_delay - initial_time) * fs
    # while zea uses (rx_tof + tx_arrival - initial_times) * fs, with tx_arrival
    # counted from the moment the first element fires. tx_arrival = tx_model +
    # init_correction (see _build_transmit_fields), so
    #   initial_times = initial_time + wave_delay + init_correction.
    initial_times = (initial_time + tx["wave_delays"] + tx["init_correction"]).astype(np.float32)

    if is_iq:
        demodulation_frequency = modulation_frequency if modulation_frequency > 0 else center_frequency
    else:
        demodulation_frequency = center_frequency  # demodulate RF in the pipeline

    scan = {
        "sampling_frequency": np.float32(channel_data.sampling_frequency),
        "center_frequency": np.float32(center_frequency),
        "demodulation_frequency": np.float32(demodulation_frequency),
        "sound_speed": np.float32(sound_speed),
        "initial_times": initial_times,
        "t0_delays": tx["t0_delays"],
        "tx_apodizations": tx["tx_apodizations"],
        "focus_distances": tx["focus_distances"],
        "transmit_origins": tx["transmit_origins"],
        "polar_angles": tx["polar_angles"],
        "azimuth_angles": tx["azimuth_angles"],
    }

    probe = {
        "name": meta["probe"],
        "type": meta["probe_type"],
        "probe_geometry": probe_geometry,
        "probe_center_frequency": np.float32(center_frequency),
    }
    pr = channel_data.probe
    if getattr(pr, "element_width", None) is not None:
        probe["element_width"] = np.float32(pr.element_width)
    if getattr(pr, "element_height", None) is not None:
        probe["element_height"] = np.float32(pr.element_height)

    metadata = {
        "credit": "UltraSound ToolBox (USTB), University of Oslo. Zenodo record 20261898.",
        "subject": {"type": "human" if meta["tier"] == "in-vivo-human" else meta["tier"]},
        "annotations": {"view": meta["view"]},
    }

    data = {"raw_data": raw}
    return data, scan, probe, metadata, {"n_tx": n_tx, "is_iq": is_iq, "shape": raw.shape}


def convert_one(filepath: Path, out_path: Path, meta: dict) -> bool:
    from zea import File

    uff_path = meta.get("uff_path", "channel_data")
    channel_data = _read_channel_data(filepath, uff_path)
    if channel_data is None:
        print(f"  SKIP (no {uff_path}): {filepath.name}")
        return False

    data, scan, probe, metadata, info = uff_to_zea(channel_data, meta)
    description = f"USTB dataset {filepath.stem}: {meta['view']} ({meta['tier']}). {TIMING_NOTE}"
    if uff_path != "channel_data":
        description += f" Converted from UFF /{uff_path} (original file also contains /channel_data)."

    File.create(
        path=str(out_path),
        data=data,
        scan=scan,
        probe=probe,
        metadata=metadata,
        us_machine="Verasonics Vantage 256 / Alpinion E-Cube 12R / Field II simulation",
        description=description,
        overwrite=True,
    )
    print(f"  OK: {out_path.name}  raw={info['shape']}  {'IQ' if info['is_iq'] else 'RF'}  n_tx={info['n_tx']}")
    return True


def main():
    parser = argparse.ArgumentParser(description="Convert USTB UFF to OpenH-RF zea HDF5")
    parser.add_argument("--input", type=str, default=r"C:\Data\USTB_data", help="Directory with .uff files")
    parser.add_argument("--output", type=str, default=r"C:\Data\USTB_data\openh_rf_submission", help="Output staging directory")
    parser.add_argument("--groups", type=str, default="", help="Comma-separated subset of groups to convert (default: all)")
    parser.add_argument("--only", type=str, default="", help="Convert only the given filename (debug)")
    args = parser.parse_args()

    in_dir = Path(args.input)
    out_root = Path(args.output)
    out_root.mkdir(parents=True, exist_ok=True)

    selected = set(args.groups.split(",")) if args.groups else set(GROUPS)
    ok = miss = fail = 0

    for group, ginfo in GROUPS.items():
        if group not in selected:
            continue
        gdir = out_root / group
        gdir.mkdir(parents=True, exist_ok=True)
        print(f"\n=== {group}: {ginfo['pretty']} ===")
        for meta in ginfo["datasets"]:
            fn = meta["filename"]
            if args.only and fn != args.only:
                continue
            src = in_dir / fn
            if not src.exists():
                print(f"  MISSING: {fn}")
                miss += 1
                continue
            out_path = gdir / (Path(fn).stem + ".hdf5")
            meta_full = {**meta, "tier": ginfo["tier"]}
            try:
                if convert_one(src, out_path, meta_full):
                    ok += 1
                else:
                    fail += 1
            except Exception as exc:  # noqa: BLE001
                print(f"  ERROR ({fn}): {type(exc).__name__}: {exc}")
                fail += 1

    print(f"\n=== Done: {ok} converted, {miss} missing, {fail} failed ===")


if __name__ == "__main__":
    main()
