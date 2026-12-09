"""Give the USTB contributions to OpenH-RF (oslo/) the transmit timing of their UFF files.

For every ``oslo/**/*.hdf5`` of ``nvidia/OpenH-RF`` this

1. reads the wave sequence (sources, ``wave.delay``) and ``initial_time`` of the
   original UFF file on Zenodo (record 20261898; metadata only, HTTP range requests),
2. computes the zea transmit fields with the present ``convert_ustb_to_openh_rf.py``
   (timing version 2) and compares them with the published file,
3. with ``--write DIR``: downloads the published file to ``DIR`` if its
   ``initial_times`` differ, and changes two things in it in place:
   ``scan/initial_times`` and the mark "Transmit timing v2." in the description.
   ``raw_data`` and every other field are left as they are.
4. checks the result with ``openhrf_to_uff.py``: the ``wave.delay`` it gives must be
   the ``wave.delay + initial_time`` of the UFF file (for a single-element transmit
   whose ``wave.sound_speed`` is not that of the channel data: with ``|element|/c``
   moved from the former to the latter, see ``convert_ustb_to_openh_rf.py``).

Usage (from the USTB repository root, in the USTB Python environment)::

    python sandbox/OpenHRF/update_oslo_timing.py                 # report only
    python sandbox/OpenHRF/update_oslo_timing.py --write data/OpenH-RF/_pr_oslo_timing

Requirements: h5py hdf5plugin huggingface_hub numpy pyuff-ustb requests
"""

from __future__ import annotations

import argparse
import io
import time
import warnings
from pathlib import Path
from types import SimpleNamespace

import convert_ustb_to_openh_rf as forward
import h5py
import hdf5plugin  # noqa: F401
import numpy as np
import openhrf_to_uff as reverse
import requests
from huggingface_hub import HfApi, HfFileSystem, hf_hub_download

REPO = "nvidia/OpenH-RF"
ZENODO = "https://zenodo.org/records/20261898/files/"
UFF_PATH = {"FieldII_STAI_uniform_fov": "channel_data_speckle"}
FIELDS = ("t0_delays", "tx_apodizations", "focus_distances", "polar_angles", "azimuth_angles")
SCAN = "tracks/track_0/scan"


class RangeFile(io.RawIOBase):
    """Read-only file over HTTP range requests, for h5py."""

    def __init__(self, url, block=2**20):
        self.block, self.pos, self.cache = block, 0, {}
        self.session = requests.Session()
        r = self._get(url, "bytes=0-0")
        self.size = int(r.headers["Content-Range"].split("/")[1])
        self.url = r.url

    def _get(self, url, byte_range):
        for attempt in range(8):
            r = self.session.get(url, headers={"Range": byte_range}, timeout=120)
            if r.status_code != 429:  # Zenodo: too many requests
                break
            time.sleep(float(r.headers.get("Retry-After", 30 * (attempt + 1))))
        r.raise_for_status()
        return r

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = {0: offset, 1: self.pos + offset, 2: self.size + offset}[whence]
        return self.pos

    def _block(self, i):
        if i not in self.cache:
            a, b = i * self.block, min((i + 1) * self.block, self.size) - 1
            self.cache[i] = self._get(self.url, f"bytes={a}-{b}").content
        return self.cache[i]

    def readinto(self, buf):
        n = min(len(buf), self.size - self.pos)
        out = bytearray()
        while len(out) < n:
            i, off = divmod(self.pos + len(out), self.block)
            out += self._block(i)[off : off + n - len(out)]
        buf[:n] = out
        self.pos += n
        return n


def read_uff(name):
    """Stand-in for the pyuff channel data: what _build_transmit_fields reads."""

    def scalar(group, key, default=0.0):
        return float(group[key][()].ravel()[0]) if key in group else default

    with h5py.File(RangeFile(ZENODO + name + ".uff"), "r") as f:
        cd = f[UFF_PATH.get(name, "channel_data")]
        seq = cd["sequence"]
        keys = sorted(k for k in seq if k.startswith("sequence_")) or [None]
        waves = []
        for k in keys:
            w = seq[k] if k else seq
            d, az, el = (scalar(w["source"], n) for n in ("distance", "azimuth", "elevation"))
            with np.errstate(invalid="ignore"):
                source = SimpleNamespace(
                    distance=d,
                    azimuth=az,
                    elevation=el,
                    x=d * np.sin(az) * np.cos(el),
                    y=d * np.sin(el),
                    z=d * np.cos(az) * np.cos(el),
                )
            waves.append(
                SimpleNamespace(
                    delay=scalar(w, "delay"),
                    source=source,
                    sound_speed=scalar(w, "sound_speed", None),
                )
            )
        return SimpleNamespace(
            sequence=waves,
            initial_time=scalar(cd, "initial_time"),
            sound_speed=scalar(cd, "sound_speed"),
        )


def read_scan(f):
    scan = {k: v[()].astype(np.float64) for k, v in f[SCAN].items()}
    return scan, f["probe/probe_geometry"][()]


def uff_delays(scan, geometry):
    """wave.delay as openhrf_to_uff.py gives it for a timing version 2 file."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        sequence, types = reverse._sequence(
            scan,
            None,
            geometry.astype(np.float64),
            float(scan["sound_speed"]),
            float(scan["center_frequency"]),
            ustb_correction=False,
        )
    return np.array([w.delay for w in sequence]), types


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--write", help="directory for the updated files (oslo/... below it)")
    parser.add_argument("--only", help="only files whose name contains this")
    args = parser.parse_args()

    api, hf = HfApi(), HfFileSystem()
    paths = sorted(
        t.path
        for t in api.list_repo_tree(REPO, path_in_repo="oslo", repo_type="dataset", recursive=True)
        if t.path.endswith(".hdf5") and (not args.only or args.only in t.path)
    )
    n_changed = 0
    for path in paths:
        name = Path(path).stem
        uff = read_uff(name)
        with (
            hf.open(f"datasets/{REPO}/{path}", "rb", block_size=4 * 2**20) as fh,
            h5py.File(fh, "r") as f,
        ):
            scan, geometry = read_scan(f)
            description = f.attrs["description"]
        assert len(uff.sequence) == scan["t0_delays"].shape[0], f"{name}: number of waves"

        tx = forward._build_transmit_fields(uff, geometry, uff.sound_speed)
        initial_times = (uff.initial_time + tx["wave_delays"] + tx["init_correction"]).astype(
            np.float32
        )
        # everything but initial_times must be as published (the focus and angles of a
        # single-element transmit are dummies: zea uses the one active element)
        beam = (tx["tx_apodizations"] != 0).sum(axis=1) > 1
        other = max(float(np.max(np.abs(tx[k] - scan[k])[beam], initial=0.0)) for k in FIELDS[2:])
        t0_error = float(np.max(np.abs(tx["t0_delays"] - scan["t0_delays"])))
        assert np.array_equal(tx["tx_apodizations"], scan["tx_apodizations"]), name
        assert other < 1e-6 and t0_error < 1e-10, f"{name}: {other} {t0_error}"

        before, types = uff_delays(scan, geometry)
        target = np.array([w.delay for w in uff.sequence]) + uff.initial_time
        # single element: wave.delay holds |e|/c for the sound speed of the wave, and
        # comes back with that of the channel data (see convert_ustb_to_openh_rf.py)
        wave_speed = np.array([w.sound_speed or uff.sound_speed for w in uff.sequence])
        radius = np.linalg.norm(geometry[tx["tx_apodizations"].argmax(axis=1)], axis=1)
        speed_term = radius * (1 / uff.sound_speed - 1 / wave_speed) * (types == "single_element")
        target = target + speed_term
        after, _ = uff_delays({**scan, "initial_times": initial_times.astype(np.float64)}, geometry)
        change = (initial_times - scan["initial_times"]) * 1e9
        changed = bool(np.max(np.abs(change)) > 0.01)
        n_changed += changed
        kinds = ", ".join(f"{np.sum(types == k)} {k}" for k in dict.fromkeys(types))
        print(
            f"{path:78s} {kinds:19s} initial_times change [{change.min():9.2f},{change.max():9.2f}]"
            f" ns | error vs UFF before [{(before - target).min() * 1e9:8.2f},"
            f"{(before - target).max() * 1e9:8.2f}] after [{(after - target).min() * 1e9:6.3f},"
            f"{(after - target).max() * 1e9:6.3f}] ns | t0_delays {t0_error * 1e9:.4f} ns"
            f" | wave sound speed term {np.max(np.abs(speed_term)) * 1e9:.1f} ns"
            f" | {'UPDATE' if changed else 'as published'}",
            flush=True,
        )
        assert np.max(np.abs(after - target)) < 0.01e-9, name

        if args.write and changed:
            out = Path(args.write) / path
            if not out.exists():
                hf_hub_download(REPO, path, repo_type="dataset", local_dir=args.write)
            with h5py.File(out, "r+") as f:
                f[SCAN + "/initial_times"][...] = initial_times
                if forward.TIMING_NOTE not in description:
                    f.attrs["description"] = f"{description} {forward.TIMING_NOTE}"
            with h5py.File(out, "r") as f:  # read back, as openhrf_to_uff.py does
                written, _ = uff_delays(*read_scan(f))
                assert reverse._ustb_timing_version(f) == forward.TIMING_VERSION
            assert np.max(np.abs(written - target)) < 0.01e-9, name
    print(f"{len(paths)} files, {n_changed} with other initial_times")


if __name__ == "__main__":
    main()
