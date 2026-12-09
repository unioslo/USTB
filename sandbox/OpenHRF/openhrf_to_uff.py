"""Convert an OpenH-RF (zea HDF5) acquisition to a USTB ``ChannelData``.

Python counterpart of ``openhrf_to_uff.m``, which needs no MATLAB. It supports

* **plane-wave** acquisitions (PW/CPWC, e.g. ULMShare), with the same time
  mapping and ULMShare geometry correction as ``openhrf_to_uff.m``,
* **single-element transmits** (STAI: synthetic transmit aperture / full
  synthetic aperture, e.g. NV-Raw2Insights-US),
* **focused** transmits (``focus_distances > 0``) and
* **diverging-wave** transmits (DW, ``focus_distances < 0``),

of which ``openhrf_to_uff.m`` only does the first. The type is found per
transmit, so a sequence may mix them.

It is the inverse of ``convert_ustb_to_openh_rf.py``: the USTB contributions to
OpenH-RF (``oslo/`` on the Hub) get the ``wave.delay`` +
``channel_data.initial_time`` of their original UFF files again (in
``wave.delay``, with ``initial_time = 0``); see "USTB contributions" below.

Usage::

    python openhrf_to_uff.py input_zea.hdf5 output.uff [--first-frame 0] [--n-frames 10]
        [--no-ulmshare-correction] [--no-ustb-correction]

or from Python::

    from openhrf_to_uff import openhrf_to_uff
    channel_data = openhrf_to_uff("input_zea.hdf5")

Time convention
---------------
zea stores per-element transmit delays ``t0_delays`` (min 0) and a per-transmit
``initial_times``: sample ``n`` is taken ``initial_times + n/fs`` after the
first element fired. USTB samples a pixel at
``rx + tx - wave.delay - channel_data.initial_time``, and we always set
``channel_data.initial_time = 0``.

* Plane wave: USTB's transmit delay is ``(p . v)/c``, zero where the wavefront
  crosses the origin. With ``t_origin`` the time at which the zea wavefront
  crosses the origin, ``wave.delay = initial_times - t_origin`` (as in
  ``openhrf_to_uff.m`` and ``@verasonics/create_cpw_channeldata.m``).
* Single-element transmit from element ``e``: the physical transmit delay is
  ``|p - e|/c``. USTB models it as a spherical wave with its source at ``e``;
  with the source on the array surface, ``midprocess.das`` computes
  ``(|p - e| + |e|)/c - wave.delay``, so ``wave.delay = |e|/c + initial_times``.
  Use ``mid.spherical_transmit_delay_model = "spherical"`` in the Python DAS:
  the default "hybrid" model replaces this delay with a plane-wave delay for
  pixels within ``pw_margin`` (1 mm) of the array.
* Focused or diverging transmit: the virtual source is at
  ``s = transmit_origins + focus_distances * v``, with ``v`` the beam direction
  from ``polar_angles``/``azimuth_angles``; it becomes the source of a spherical
  ``uff.wave``. USTB's transmit delay is zero at the origin, ``(|s| -/+ |p - s|)/c``
  before/after a focus and ``(|p - s| - |s|)/c`` for a source behind the array,
  so again ``wave.delay = initial_times - t_origin``, with ``t_origin`` the time
  at which the virtual-source wavefront crosses the origin: ``T - |s|/c`` for a
  wave converging on its focus at ``T = t0_delays + |r_e - s|/c``, and
  ``T + |s|/c`` for one that left the source at ``T = t0_delays - |r_e - s|/c``.

``t_origin`` is the mean over the active elements. If the ``t0_delays`` do not
describe the wavefront given by the angles and focus (they differ by more than a
quarter period between elements), a warning is issued: the Technion files store
focused scan lines as plane waves with zero ``t0_delays``.

USTB contributions
------------------
``convert_ustb_to_openh_rf.py`` writes ``initial_times = initial_time +
wave.delay + t_origin`` (``- |element|/c`` for a single element), marked with
"Transmit timing v2" in the file description: such a file gets the delays of its
original UFF file back with the mapping above, and nothing below applies.

The first version of that script (description "USTB dataset ..." without the
mark, as first published on the Hub) used ``t_first`` instead of ``t_origin``:
zea's first arrival at the origin, ``min(t0_delays + |r_e|/c)``. With no element
at the origin (an even number of elements) that is up to ``pitch/(2 c)`` later
than ``t_origin`` (97 ns for the L7-4), by an amount that varies with the
steering angle. For those files ``ustb_correction`` (default on) uses
``t_first`` too, which gives the delays of the original UFF file exactly. The
four motion files (ARFI, SWE) were written without ``t_first`` and are left as
stored.

The single-element (STAI) files of the first version need no correction, with
one exception: the four Verasonics STAI files were written with ``initial_times
= initial_time``, without the ``wave.delay - |element|/c`` of their UFF file
(-1.67 us for ``L7_STA_TheGB`` and ``STAI_UFF_CIRS_phantom``, i.e. 1.3 mm in
depth; -2.33 us for the two experimental dynamic range files). That offset is
not in the file, so it cannot be restored: a warning is issued for these files.

Requirements::

    pip install h5py hdf5plugin numpy pyuff-ustb

``hdf5plugin`` registers the Blosc filter used by the OpenH-RF ``raw_data``.
"""

from __future__ import annotations

import argparse
import re
import warnings

import h5py
import numpy as np
from pyuff_ustb.objects import ChannelData, Point, Probe, Pulse, Wave, Wavefront

try:
    import hdf5plugin  # noqa: F401  (registers the Blosc filter used by OpenH-RF raw_data)
except ImportError:  # gzip-compressed subsets (openhrf_download_subset.py) need no plugin
    pass

# ULMShare stores the L22-14v (128 elements) with its 80 um element width as the
# pitch; the pitch is 100 um, and the recording starts 2.56 us (20 lambda) after
# the transmit (Receive.startDepth). See openhrf_to_uff.m and
# https://github.com/open-h/Open-H-RF/issues/59.
ULMSHARE_STORED_PITCH = 80e-6
ULMSHARE_PITCH = 100e-6
ULMSHARE_TIME_OFFSET = 2.56e-6

# USTB contributions (oslo/ on the Hub) written with the first version of
# convert_ustb_to_openh_rf.py, checked against the wave.delay + initial_time of the
# original UFF files (Zenodo record 20261898). All plane-wave, focused and
# diverging-wave files but these four have zea's first arrival at the origin in
# their initial_times (see "USTB contributions" in the module docstring); these
# have initial_times = initial_time + wave.delay.
USTB_WITHOUT_FIRST_ARRIVAL = (
    "ARFI_dataset",
    "SWE_L7_type_I",
    "SWE_L7_type_III",
    "SWE_L7_type_IV",
)
# The Verasonics single-element files were written with initial_times =
# initial_time, without the offset in their wave.delay (lens and centre of the
# pulse, @verasonics/create_sta_channeldata.m): -1.67 us in the first two (the
# image is 1.3 mm too deep), -2.33 us in the last two (1.7 mm). That is not in the
# file, so it cannot be restored here.
USTB_STAI_WITHOUT_WAVE_DELAY = (
    "L7_STA_TheGB",
    "STAI_UFF_CIRS_phantom",
    "experimental_STAI_dynamic_range",
    "experimental_dynamic_range_phantom",
)


def _read_str(value) -> str:
    if isinstance(value, np.ndarray):
        value = value.ravel()[0] if value.size else ""
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    return str(value)


def _origin() -> Point:
    """The (0, 0, 0) origin, a compulsory UFF field that MATLAB fills in by default."""
    return Point(distance=0.0, azimuth=0.0, elevation=0.0)


def _is_ulmshare(f: h5py.File) -> bool:
    """ULMShare data: the source path (openhrf_download_subset.py) or description names it."""
    return any(
        "ulmshare" in _read_str(f.attrs[key]).lower()
        for key in ("openhrf_source", "description")
        if key in f.attrs
    )


def _track_prefix(f: h5py.File) -> str:
    """zea >= 0.1.4 nests data/scan under /tracks/track_0; older files at the root."""
    return "tracks/track_0/" if "tracks/track_0" in f else ""


def _ustb_dataset(f: h5py.File) -> str | None:
    """Dataset name of a USTB contribution (oslo/ on the Hub), None for other files.

    convert_ustb_to_openh_rf.py writes the description "USTB dataset <name>: ...".
    """
    description = _read_str(f.attrs["description"]) if "description" in f.attrs else ""
    match = re.match(r"USTB dataset ([^:\s]+)", description)
    if match:
        return match.group(1)
    credit = _read_str(f["metadata/credit"][()]) if "metadata/credit" in f else ""
    return "" if "UltraSound ToolBox (USTB)" in credit else None


def _ustb_timing_version(f: h5py.File) -> int:
    """Timing version of a USTB contribution: "Transmit timing v<n>" in the description.

    Files of the first version of convert_ustb_to_openh_rf.py have no such mark.
    """
    description = _read_str(f.attrs["description"]) if "description" in f.attrs else ""
    match = re.search(r"Transmit timing v(\d+)", description)
    return int(match.group(1)) if match else 1


def _transmit_types(tx_apod, focus_distances):
    """Per transmit: "single_element", "plane", "focused" or "diverging"."""
    n_active = (tx_apod != 0).sum(axis=1)
    if np.any(n_active == 0):
        raise ValueError("transmit without an active element (tx_apodizations all zero)")
    # zea: focus_distances 0 or inf is a plane wave, > 0 focused, < 0 diverging. The
    # focus of a single-element transmit is not used: files give 0 or a dummy value
    types = np.where(focus_distances > 0, "focused", "diverging").astype(object)
    types[~np.isfinite(focus_distances) | (focus_distances == 0)] = "plane"
    types[n_active == 1] = "single_element"
    return types


def _sequence(scan, probe, geometry, c0, fc, ustb_correction):
    """One ``Wave`` per zea transmit, and the transmit type of each.

    For every transmit this finds the offset ``K`` between the time at which the
    wave reaches a pixel, in zea time (0 when the first element fires), and the
    USTB transmit delay model of ``midprocess.das``. The pixel is then sampled at
    ``rx + model + K - initial_times``, so ``wave.delay = initial_times - K``.
    ``K`` comes from the stored ``t0_delays``: the mean over the active elements
    of the offset each of them gives.
    """
    types = _transmit_types(scan["tx_apodizations"], scan["focus_distances"])
    sequence = []
    mismatch = 0.0
    for n, kind in enumerate(types):
        active = scan["tx_apodizations"][n] != 0
        elements = geometry[active]
        t0 = scan["t0_delays"][n, active]
        polar, azimuth = scan["polar_angles"][n], scan["azimuth_angles"][n]
        # zea beam direction
        v = np.array(
            [np.sin(polar) * np.cos(azimuth), np.sin(polar) * np.sin(azimuth), np.cos(polar)]
        )

        if kind == "plane":
            # every active element fires at t0 = K + (r_e . v)/c, and USTB's model
            # (p . v)/c is zero at the origin: K is the time the wavefront crosses it
            offsets = t0 - elements @ v / c0
            k = np.mean(offsets)
            wavefront = Wavefront.plane
            source = Point(
                distance=np.inf,
                azimuth=float(np.arctan2(v[0], v[2])),
                elevation=float(np.arcsin(np.clip(v[1], -1.0, 1.0))),
            )
        else:
            if kind == "single_element":
                position = elements[0]
            else:
                position = scan["transmit_origins"][n] + scan["focus_distances"][n] * v
            to_source = np.linalg.norm(elements - position, axis=1) / c0
            distance = np.linalg.norm(position) / c0
            if kind == "focused":
                # converging on the source at T = t0 + |r_e - s|/c; the wave is at p at
                # T -/+ |p - s|/c before/after it. USTB: (-/+ |p - s| + |s|)/c
                if position[2] <= 0:
                    raise NotImplementedError(
                        f"transmit {n}: focused transmit with its focus at z <= 0"
                    )
                offsets = t0 + to_source
                k = np.mean(offsets) - distance
            else:
                # leaving the source at T = t0 - |r_e - s|/c; the wave is at p at
                # T + |p - s|/c. USTB: (|p - s| - |s|)/c for a source behind the
                # array (z < 0), (|p - s| + |s|)/c for one on or in front of it
                offsets = t0 - to_source
                k = np.mean(offsets) + (distance if position[2] < 0 else -distance)
            wavefront = Wavefront.spherical
            source = Point(xyz=position)
        mismatch = max(mismatch, float(np.ptp(offsets)))

        if ustb_correction and kind != "single_element":
            # convert_ustb_to_openh_rf.py used zea's first arrival at the origin as K
            k = np.min(t0 + np.linalg.norm(elements, axis=1) / c0)

        sequence.append(
            Wave(
                wavefront=wavefront,
                source=source,
                sound_speed=c0,
                delay=float(scan["initial_times"][n] - k),
                probe=probe,
                origin=_origin(),
            )
        )

    if mismatch > 0.25 / fc:
        warnings.warn(
            "openhrf_to_uff: the t0_delays differ by up to "
            f"{mismatch * 1e6:.2f} us from the wavefronts given by focus_distances, "
            "polar_angles and transmit_origins. The waves follow the latter, with the mean "
            "timing of the active elements (Technion stores its focused scan lines as "
            "plane waves with zero t0_delays: fine for scanline beamforming only).",
            stacklevel=3,
        )
    return sequence, types


def openhrf_to_uff(
    filename: str,
    first_frame: int = 0,
    n_frames: int | None = None,
    uff_file: str | None = None,
    ulmshare_correction: bool = True,
    ustb_correction: bool = True,
) -> ChannelData:
    """Read an OpenH-RF (zea) file into a ``pyuff_ustb`` ``ChannelData``.

    Args:
        filename: zea ``.hdf5`` file.
        first_frame: first frame to read (0-based).
        n_frames: number of frames to read; default all frames from ``first_frame``.
        uff_file: if given, also write the result to this UFF file as ``/channel_data``.
        ulmshare_correction: correct the ULMShare probe pitch and receive time offset
            (only applied to ULMShare files, see ``openhrf_to_uff.m``).
        ustb_correction: give the USTB contributions (``oslo/``) written with the first
            version of ``convert_ustb_to_openh_rf.py`` the ``wave.delay`` of their
            original UFF files (only applied to those files, see the module docstring).

    Returns:
        ``ChannelData`` with data ``[time x channel x wave x frame]``, complex for IQ data.
    """
    with h5py.File(filename, "r") as f:
        track = _track_prefix(f)
        s = f[track + "scan"]

        def scan_field(name, default):
            return s[name][()].astype(np.float64) if name in s else default

        fs = float(s["sampling_frequency"][()])
        c0 = float(s["sound_speed"][()])
        fc = float(s["center_frequency"][()])
        fdemod = float(scan_field("demodulation_frequency", fc))
        t0_delays = s["t0_delays"][()].astype(np.float64)  # [n_tx, n_el]
        n_tx, n_el = t0_delays.shape
        tx_apod = scan_field("tx_apodizations", np.ones((n_tx, n_el)))
        initial_times = scan_field("initial_times", np.zeros(n_tx))
        transmit_origins = scan_field("transmit_origins", np.zeros((n_tx, 3)))
        focus_distances = scan_field("focus_distances", np.full(n_tx, np.inf))
        scan = {
            "polar_angles": scan_field("polar_angles", np.zeros(n_tx)),
            "azimuth_angles": scan_field("azimuth_angles", np.zeros(n_tx)),
        }

        geometry = f["probe/probe_geometry"][()].astype(np.float64)  # [n_el, 3]
        assert geometry.shape == (n_el, 3), "probe_geometry does not match t0_delays"
        element_width = float(f["probe/element_width"][()]) if "probe/element_width" in f else None
        element_height = (
            float(f["probe/element_height"][()]) if "probe/element_height" in f else 0.0
        )
        probe_name = _read_str(f["probe/name"][()]) if "probe/name" in f else ""

        raw = f[track + "data/raw_data"]  # [n_frames, n_tx, n_ax, n_el, n_ch]
        n_frames_file = raw.shape[0]
        if n_frames is None:
            n_frames = n_frames_file - first_frame
        if not (0 <= first_frame and n_frames >= 1 and first_frame + n_frames <= n_frames_file):
            raise ValueError(
                f"frames {first_frame}..{first_frame + n_frames - 1} outside [0, {n_frames_file})"
            )
        assert raw.shape[1] == n_tx and raw.shape[3] == n_el, (
            "raw_data does not match the probe/scan dimensions"
        )
        raw = raw[first_frame : first_frame + n_frames]

        names = ["OpenH-RF dataset converted with openhrf_to_uff.py"]
        if "description" in f.attrs:
            names.append(_read_str(f.attrs["description"]))
        if "openhrf_source" in f.attrs:
            source_first = int(f.attrs.get("openhrf_first_frame", 0))
            names.append(
                f"Source: {_read_str(f.attrs['openhrf_source'])}, frames "
                f"{source_first + first_frame}-{source_first + first_frame + n_frames - 1} "
                "of the source file (0-based)"
            )
        reference = _read_str(f["metadata/credit"][()]) if "metadata/credit" in f else None
        prf = (
            float(_read_str(f["custom/frame_rate_hz"][()])) if "custom/frame_rate_hz" in f else None
        )
        machine = _read_str(f.attrs["us_machine"]) if "us_machine" in f.attrs else None
        ulmshare = _is_ulmshare(f)
        ustb_dataset = _ustb_dataset(f)
        if ustb_dataset is not None and _ustb_timing_version(f) > 1:
            ustb_dataset = None  # exact as stored: nothing to correct

    # ULMShare correction (plane waves, see openhrf_to_uff.m)
    types = _transmit_types(tx_apod, focus_distances)
    pitch = float(np.median(np.linalg.norm(np.diff(geometry, axis=0), axis=1)))
    if (
        ulmshare_correction
        and ulmshare
        and np.all(types == "plane")
        and n_el == 128
        and abs(pitch - ULMSHARE_STORED_PITCH) < 1e-7
    ):
        scale = ULMSHARE_PITCH / pitch
        geometry[:, 0] *= scale
        t0_delays = t0_delays * scale  # plane wave: proportional to the element position
        initial_times = initial_times + ULMSHARE_TIME_OFFSET
        pitch = ULMSHARE_PITCH
        names.append(
            "ULMShare correction applied: 100 um pitch (stored 80 um is the element width), "
            "transmit delays scaled to it, +2.56 us (20 lambda) receive time offset"
        )

    # Probe: UFF geometry is [7 x n_el] = x, y, z, theta, phi, width, height
    probe_geometry = np.zeros((7, n_el))
    probe_geometry[0:3] = geometry.T
    probe_geometry[5] = element_width if element_width is not None else pitch
    probe_geometry[6] = element_height
    probe = Probe(geometry=probe_geometry, name=probe_name, origin=_origin())

    scan.update(
        t0_delays=t0_delays,
        tx_apodizations=tx_apod,
        initial_times=initial_times,
        transmit_origins=transmit_origins,
        focus_distances=focus_distances,
    )
    ustb_correction = (
        ustb_correction
        and ustb_dataset is not None
        and ustb_dataset not in USTB_WITHOUT_FIRST_ARRIVAL
    )
    if ustb_dataset in USTB_STAI_WITHOUT_WAVE_DELAY:
        warnings.warn(
            f"openhrf_to_uff: the OpenH-RF file of {ustb_dataset} lacks the time offset of "
            "its original UFF file (wave.delay - |element|/c, -1.7 to -2.3 us): the image "
            "comes out 1.3 to 1.7 mm too deep. Use a file with 'Transmit timing v2' in its "
            "description, or the UFF file from Zenodo.",
            stacklevel=2,
        )
    sequence, types = _sequence(scan, probe, geometry, c0, fc, ustb_correction)
    counts = ", ".join(f"{np.sum(types == kind)} {kind}" for kind in dict.fromkeys(types))
    names.append(f"Transmits: {counts.replace('_', '-')}")
    if ustb_correction and np.any(types != "single_element"):
        names.append(
            "USTB correction applied: wave.delay referred to zea's first arrival at the "
            "origin, as written by the first version of convert_ustb_to_openh_rf.py"
        )

    # [n_frames, n_tx, n_ax, n_el, n_ch] -> [n_ax, n_el, n_tx, n_frames]
    if raw.shape[-1] == 2:
        data = raw[..., 0] + 1j * raw[..., 1]
        data = data.astype(np.complex64)
        modulation_frequency = fdemod
    else:
        data = raw[..., 0].astype(np.float32)
        modulation_frequency = 0.0
    data = np.ascontiguousarray(np.transpose(data, (2, 3, 1, 0)))

    channel_data = ChannelData(
        data=data,
        probe=probe,
        sequence=sequence,
        sampling_frequency=fs,
        initial_time=0.0,
        sound_speed=c0,
        modulation_frequency=modulation_frequency,
        pulse=Pulse(center_frequency=fc),
        name=names,
    )
    if reference:
        channel_data.reference = [reference]
    if prf is not None:
        channel_data.PRF = prf
    if machine:
        channel_data.info = [f"Ultrasound system: {machine}"]

    if uff_file:
        # zea has no pulse bandwidth/phase/waveform or per-wave apodization object;
        # leave them out of the file rather than invent them (readers use their defaults)
        channel_data.write(
            uff_file, "channel_data", overwrite=True, ignore_missing_compulsory_fields=True
        )
    return channel_data


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("input", help="OpenH-RF (zea) .hdf5 file")
    parser.add_argument("output", help="Output .uff file (written as /channel_data)")
    parser.add_argument("--first-frame", type=int, default=0, help="First frame (0-based)")
    parser.add_argument("--n-frames", type=int, default=None, help="Number of frames")
    parser.add_argument(
        "--no-ulmshare-correction",
        action="store_true",
        help="Keep the ULMShare geometry as stored",
    )
    parser.add_argument(
        "--no-ustb-correction",
        action="store_true",
        help="Keep the transmit timing of the USTB contributions (oslo/) as stored",
    )
    args = parser.parse_args()
    channel_data = openhrf_to_uff(
        args.input,
        first_frame=args.first_frame,
        n_frames=args.n_frames,
        uff_file=args.output,
        ulmshare_correction=not args.no_ulmshare_correction,
        ustb_correction=not args.no_ustb_correction,
    )
    print(
        f"Wrote {args.output}: {channel_data.N_samples} samples x {channel_data.N_channels} "
        f"channels x {channel_data.N_waves} waves x {channel_data.N_frames} frames"
    )


if __name__ == "__main__":
    main()
