"""Tests for openhrf_to_uff.py on synthetic zea files.

A point scatterer is simulated directly in the zea time convention (sample n of
transmit k at initial_times[k] + n/fs after the first element fired), converted
with openhrf_to_uff and beamformed with the USTB Python DAS. The scatterer must
come out at its true position, and the transmits must add up coherently.

Run from the repository root:

    python -m pytest sandbox/OpenHRF/test_openhrf_to_uff.py
"""

import h5py
import numpy as np
import pytest
from openhrf_to_uff import openhrf_to_uff
from pyuff_ustb.objects import LinearScan
from pyuff_ustb.objects.uff import Uff

from ustb.enums import Dimension
from ustb.midprocess import DAS

C0 = 1540.0
FC = 5e6
FS = 40e6
N_EL = 64
PITCH = 0.3e-3
N_AX = 1400
SCATTERER = np.array([2e-3, 0.0, 15e-3])
WAVELENGTH = C0 / FC


def _pulse(t, iq):
    """Gaussian-modulated pulse; analytic and basebanded at FC if iq."""
    envelope = np.exp(-((t / 0.25e-6) ** 2))
    if iq:
        return envelope.astype(np.complex128)  # analytic * exp(-j w0 t) = envelope
    return envelope * np.cos(2 * np.pi * FC * t)


def _probe_geometry(n_el=N_EL, pitch=PITCH):
    geometry = np.zeros((n_el, 3))
    geometry[:, 0] = (np.arange(n_el) - (n_el - 1) / 2) * pitch
    return geometry


def _write_zea(path, scan, geometry, raw, description="synthetic test"):
    with h5py.File(path, "w") as f:
        f.attrs["description"] = description
        f.attrs["zea_version"] = "0.1.6"
        f["probe/probe_geometry"] = geometry.astype(np.float32)
        f["probe/name"] = "synthetic linear array"
        for key, value in scan.items():
            f[f"tracks/track_0/scan/{key}"] = np.asarray(value, dtype=np.float32)
        f.create_dataset("tracks/track_0/data/raw_data", data=raw.astype(np.float32))


def _receive(sample_times, echo_times, iq):
    """raw [n_ax, n_el] (+ IQ channel) for one transmit, echo_times [n_el]."""
    sig = _pulse(sample_times[:, None] - echo_times[None, :], iq)
    if iq:
        # baseband phase of the echo, referenced to the sample index time n/fs
        sig = sig * np.exp(-2j * np.pi * FC * (echo_times[None, :] - sample_times[:, None]))
        sig = sig * np.exp(-2j * np.pi * FC * (sample_times[:, None] - sample_times[0]))
        return np.stack([sig.real, sig.imag], axis=-1)
    return sig[..., None]


def make_plane_wave_file(path, angles, initial_times, iq=False):
    geometry = _probe_geometry()
    raw = []
    t0_delays = []
    rx_tof = np.linalg.norm(geometry - SCATTERER, axis=1) / C0
    for angle, t_init in zip(angles, initial_times, strict=True):
        v = np.array([np.sin(angle), 0.0, np.cos(angle)])
        proj = geometry @ v / C0
        t0 = proj - proj.min()  # zea: first element fires at 0
        t0_delays.append(t0)
        t_origin = -proj.min()  # the wavefront crosses the origin at this time
        echo = t_origin + SCATTERER @ v / C0 + rx_tof
        sample_times = t_init + np.arange(N_AX) / FS
        raw.append(_receive(sample_times, echo, iq))
    n_tx = len(angles)
    scan = {
        "sampling_frequency": FS,
        "center_frequency": FC,
        "demodulation_frequency": FC,
        "sound_speed": C0,
        "initial_times": initial_times,
        "t0_delays": np.array(t0_delays),
        "tx_apodizations": np.ones((n_tx, N_EL)),
        "focus_distances": np.zeros(n_tx),
        "transmit_origins": np.zeros((n_tx, 3)),
        "polar_angles": angles,
        "azimuth_angles": np.zeros(n_tx),
    }
    _write_zea(path, scan, geometry, np.array(raw)[None])


def make_fsa_file(path, initial_time, iq=True, convention="nv"):
    geometry = _probe_geometry()
    rx_tof = np.linalg.norm(geometry - SCATTERER, axis=1) / C0
    sample_times = initial_time + np.arange(N_AX) / FS
    raw = [_receive(sample_times, rx_tof[e] + rx_tof, iq) for e in range(N_EL)]
    if convention == "nv":  # NV-Raw2Insights-US
        focus, polar = np.zeros(N_EL), np.zeros(N_EL)
    else:  # convert_ustb_to_openh_rf.py STA branch
        focus, polar = np.full(N_EL, -1e-3), np.full(N_EL, np.pi / 2)
    scan = {
        "sampling_frequency": FS,
        "center_frequency": FC,
        "demodulation_frequency": FC,
        "sound_speed": C0,
        "initial_times": np.full(N_EL, initial_time),
        "t0_delays": np.zeros((N_EL, N_EL)),
        "tx_apodizations": np.eye(N_EL),
        "focus_distances": focus,
        "transmit_origins": geometry,
        "polar_angles": polar,
        "azimuth_angles": np.zeros(N_EL),
    }
    _write_zea(path, scan, geometry, np.array(raw)[None])


def _beamform(channel_data, dimension=Dimension.both):
    x_axis = SCATTERER[0] + np.arange(-24, 25) * WAVELENGTH / 8
    z_axis = SCATTERER[2] + np.arange(-24, 25) * WAVELENGTH / 8
    mid = DAS()
    mid.channel_data = channel_data
    mid.scan = LinearScan(x_axis=x_axis, z_axis=z_axis)
    mid.dimension = dimension
    mid.spherical_transmit_delay_model = "spherical"
    data = np.abs(np.asarray(mid.go().data)[:, 0, :, 0])  # [pixel, wave]
    return x_axis, z_axis, data.reshape(len(x_axis), len(z_axis), -1)


def _assert_peak_at_scatterer(x_axis, z_axis, image):
    ix, iz = np.unravel_index(np.argmax(image), image.shape)
    assert abs(x_axis[ix] - SCATTERER[0]) < WAVELENGTH / 4
    assert abs(z_axis[iz] - SCATTERER[2]) < WAVELENGTH / 4


def _assert_coherent(channel_data):
    """The compounded peak is (nearly) the sum of the per-transmit peaks."""
    x_axis, z_axis, per_wave = _beamform(channel_data, Dimension.receive)
    _, _, both = _beamform(channel_data, Dimension.both)
    ix, iz = np.unravel_index(np.argmax(both[..., 0]), both.shape[:2])
    assert both[ix, iz, 0] > 0.95 * per_wave[ix, iz, :].sum()


def test_plane_wave_rf(tmp_path):
    path = tmp_path / "pw.hdf5"
    angles = np.deg2rad([-10.0, 0.0, 10.0])
    make_plane_wave_file(path, angles, initial_times=np.array([1e-6, 2e-6, 0.5e-6]))
    channel_data = openhrf_to_uff(str(path))
    assert channel_data.data.shape == (N_AX, N_EL, 3, 1)
    assert channel_data.modulation_frequency == 0
    x_axis, z_axis, image = _beamform(channel_data)
    _assert_peak_at_scatterer(x_axis, z_axis, image[..., 0])
    _assert_coherent(channel_data)


@pytest.mark.parametrize("convention", ["nv", "ustb_forward"])
def test_single_element_iq(tmp_path, convention):
    path = tmp_path / "fsa.hdf5"
    make_fsa_file(path, initial_time=-0.2e-6, iq=True, convention=convention)
    channel_data = openhrf_to_uff(str(path))
    assert np.iscomplexobj(channel_data.data)
    assert channel_data.modulation_frequency == FC
    assert channel_data.N_waves == N_EL
    x_axis, z_axis, image = _beamform(channel_data)
    _assert_peak_at_scatterer(x_axis, z_axis, image[..., 0])
    _assert_coherent(channel_data)


def test_frame_selection(tmp_path):
    path = tmp_path / "pw.hdf5"
    make_plane_wave_file(path, np.array([0.0]), initial_times=np.array([0.0]))
    with h5py.File(path, "a") as f:  # repeat the frame 5 times, scaled by the frame index
        raw = f["tracks/track_0/data/raw_data"][()]
        del f["tracks/track_0/data/raw_data"]
        f["tracks/track_0/data/raw_data"] = np.concatenate([raw * k for k in range(5)])
    channel_data = openhrf_to_uff(str(path), first_frame=2, n_frames=2)
    assert channel_data.data.shape[-1] == 2
    np.testing.assert_allclose(channel_data.data[..., 1], 1.5 * channel_data.data[..., 0])
    with pytest.raises(ValueError):
        openhrf_to_uff(str(path), first_frame=4, n_frames=2)


def test_ulmshare_correction(tmp_path):
    path = tmp_path / "ulmshare.hdf5"
    geometry = _probe_geometry(128, 80e-6)
    proj = geometry[:, 0] * np.sin(0.1) / C0
    scan = {
        "sampling_frequency": FS,
        "center_frequency": 15.625e6,
        "sound_speed": C0,
        "initial_times": [0.0],
        "t0_delays": (proj - proj.min())[None],
        "polar_angles": [0.1],
    }
    _write_zea(path, scan, geometry, np.zeros((1, 1, 16, 128, 2)), "ULMShare mouse brain")

    corrected = openhrf_to_uff(str(path))
    as_stored = openhrf_to_uff(str(path), ulmshare_correction=False)
    np.testing.assert_allclose(np.diff(corrected.probe.x.ravel()), 100e-6, rtol=1e-5)
    np.testing.assert_allclose(np.diff(as_stored.probe.x.ravel()), 80e-6, rtol=1e-5)
    # Plane wave through the origin: delay = initial_times - t_origin, t_origin
    # scaling with the pitch, plus the 2.56 us receive offset
    t_origin = -proj.min()
    np.testing.assert_allclose(as_stored.sequence[0].delay, -t_origin, rtol=1e-5)
    np.testing.assert_allclose(
        corrected.sequence[0].delay, 2.56e-6 - t_origin * 100 / 80, rtol=1e-5
    )


def test_writes_uff(tmp_path):
    path = tmp_path / "fsa.hdf5"
    make_fsa_file(path, initial_time=0.0, iq=True)
    uff_path = str(tmp_path / "fsa.uff")
    channel_data = openhrf_to_uff(str(path), uff_file=uff_path)
    read_back = Uff(uff_path).read("channel_data")
    np.testing.assert_allclose(np.asarray(read_back.data), channel_data.data)
    assert read_back.N_waves == N_EL
    np.testing.assert_allclose(
        [w.delay for w in read_back.sequence], [w.delay for w in channel_data.sequence]
    )
    x_axis, z_axis, image = _beamform(read_back)
    _assert_peak_at_scatterer(x_axis, z_axis, image[..., 0])


def test_rejects_focused_transmits(tmp_path):
    path = tmp_path / "focused.hdf5"
    make_plane_wave_file(path, np.array([0.0]), initial_times=np.array([0.0]))
    with h5py.File(path, "a") as f:
        f["tracks/track_0/scan/focus_distances"][...] = 20e-3
    with pytest.raises(NotImplementedError):
        openhrf_to_uff(str(path))
