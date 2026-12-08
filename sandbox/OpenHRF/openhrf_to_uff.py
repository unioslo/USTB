"""Convert an OpenH-RF (zea HDF5) acquisition to a USTB ``ChannelData``.

Python counterpart of ``openhrf_to_uff.m``, which needs no MATLAB. It supports

* **plane-wave** acquisitions (e.g. ULMShare), with the same time mapping and
  ULMShare geometry correction as ``openhrf_to_uff.m``, and
* **single-element transmits** (synthetic transmit aperture / full synthetic
  aperture, e.g. NV-Raw2Insights-US), which ``openhrf_to_uff.m`` does not.

It is the inverse of ``convert_ustb_to_openh_rf.py``: a UFF file converted to
zea and back gets its original ``wave.delay`` + ``channel_data.initial_time``
again (in ``wave.delay``, with ``initial_time = 0``).

Usage::

    python openhrf_to_uff.py input_zea.hdf5 output.uff [--first-frame 0] [--n-frames 10]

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

Requirements::

    pip install h5py hdf5plugin numpy pyuff-ustb

``hdf5plugin`` registers the Blosc filter used by the OpenH-RF ``raw_data``.
"""

from __future__ import annotations

import argparse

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


def _plane_wave_sequence(scan, probe, geometry, t0_delays, tx_apod, initial_times, c0):
    polar = scan["polar_angles"]
    azimuth = scan["azimuth_angles"]
    sequence = []
    for n in range(len(polar)):
        # zea wavefront direction v = (sin p cos a, sin p sin a, cos p); every
        # active element fires at t0 = t_origin + (r_e . v)/c
        v = np.array(
            [
                np.sin(polar[n]) * np.cos(azimuth[n]),
                np.sin(polar[n]) * np.sin(azimuth[n]),
                np.cos(polar[n]),
            ]
        )
        active = tx_apod[n] != 0
        t_origin = np.mean(t0_delays[n, active] - geometry[active] @ v / c0)
        source = Point(distance=np.inf, azimuth=float(polar[n]), elevation=float(azimuth[n]))
        sequence.append(
            Wave(
                wavefront=Wavefront.plane,
                source=source,
                sound_speed=c0,
                delay=float(initial_times[n] - t_origin),
                probe=probe,
                origin=_origin(),
            )
        )
    return sequence


def _single_element_sequence(probe, geometry, tx_element, initial_times, c0):
    sequence = []
    for n, element in enumerate(tx_element):
        e = geometry[element]
        sequence.append(
            Wave(
                wavefront=Wavefront.spherical,
                source=Point(xyz=e),
                sound_speed=c0,
                delay=float(np.linalg.norm(e) / c0 + initial_times[n]),
                probe=probe,
                origin=_origin(),
            )
        )
    return sequence


def openhrf_to_uff(
    filename: str,
    first_frame: int = 0,
    n_frames: int | None = None,
    uff_file: str | None = None,
    ulmshare_correction: bool = True,
) -> ChannelData:
    """Read an OpenH-RF (zea) file into a ``pyuff_ustb`` ``ChannelData``.

    Args:
        filename: zea ``.hdf5`` file.
        first_frame: first frame to read (0-based).
        n_frames: number of frames to read; default all frames from ``first_frame``.
        uff_file: if given, also write the result to this UFF file as ``/channel_data``.
        ulmshare_correction: correct the ULMShare probe pitch and receive time offset
            (only applied to ULMShare files, see ``openhrf_to_uff.m``).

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

    # Transmit type
    active = tx_apod != 0
    single_element = bool(np.all(active.sum(axis=1) == 1))
    if single_element:
        tx_element = active.argmax(axis=1)
        if not np.allclose(t0_delays[np.arange(n_tx), tx_element], 0.0):
            raise ValueError("single-element transmits with a non-zero firing delay")
    else:
        plane_wave = (np.isinf(focus_distances) | (focus_distances == 0)) & np.all(
            transmit_origins == 0, axis=1
        )
        if not np.all(plane_wave):
            raise NotImplementedError(
                "openhrf_to_uff: only plane-wave and single-element transmits are supported "
                "(found focused/diverging transmits or non-zero transmit_origins)."
            )

    # ULMShare correction (plane waves, see openhrf_to_uff.m)
    pitch = float(np.median(np.linalg.norm(np.diff(geometry, axis=0), axis=1)))
    if (
        ulmshare_correction
        and ulmshare
        and not single_element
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

    if single_element:
        sequence = _single_element_sequence(probe, geometry, tx_element, initial_times, c0)
    else:
        sequence = _plane_wave_sequence(
            scan, probe, geometry, t0_delays, tx_apod, initial_times, c0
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
    args = parser.parse_args()
    channel_data = openhrf_to_uff(
        args.input,
        first_frame=args.first_frame,
        n_frames=args.n_frames,
        uff_file=args.output,
        ulmshare_correction=not args.no_ulmshare_correction,
    )
    print(
        f"Wrote {args.output}: {channel_data.N_samples} samples x {channel_data.N_channels} "
        f"channels x {channel_data.N_waves} waves x {channel_data.N_frames} frames"
    )


if __name__ == "__main__":
    main()
