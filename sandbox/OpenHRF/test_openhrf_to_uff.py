"""Tests for openhrf_to_uff.py on synthetic zea files.

A point scatterer is simulated directly in the zea time convention (sample n of
transmit k at initial_times[k] + n/fs after the first element fired), converted
with openhrf_to_uff and beamformed with the USTB Python DAS. The scatterer must
come out at its true position, and the transmits must add up coherently.

Run from the repository root:

    python -m pytest sandbox/OpenHRF/test_openhrf_to_uff.py
"""

import warnings

import h5py
import numpy as np
import pytest
from convert_ustb_to_openh_rf import TIMING_NOTE, uff_to_zea
from openhrf_to_uff import openhrf_to_uff
from pyuff_ustb.objects import (
    ChannelData,
    LinearScan,
    Point,
    Probe,
    Pulse,
    Wave,
    Wavefront,
)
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


def make_fsa_file(path, initial_time, iq=True, convention="nv", firing_delay=0.0):
    geometry = _probe_geometry()
    rx_tof = np.linalg.norm(geometry - SCATTERER, axis=1) / C0
    sample_times = initial_time + np.arange(N_AX) / FS
    raw = [_receive(sample_times, firing_delay + rx_tof[e] + rx_tof, iq) for e in range(N_EL)]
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
        "t0_delays": np.eye(N_EL) * firing_delay,
        "tx_apodizations": np.eye(N_EL),
        "focus_distances": focus,
        "transmit_origins": geometry,
        "polar_angles": polar,
        "azimuth_angles": np.zeros(N_EL),
    }
    _write_zea(path, scan, geometry, np.array(raw)[None])


def make_virtual_source_file(
    path, focus_distances, polar_angles, initial_times, transmit_origins=None, iq=False, **kwargs
):
    """Focused (focus_distances > 0) or diverging (< 0) transmits, zea convention.

    The virtual source is at transmit_origins + focus_distances * v. The wave is
    simulated with the virtual-source model: it converges on / leaves the source
    as a sphere.
    """
    geometry = _probe_geometry()
    n_tx = len(focus_distances)
    if transmit_origins is None:
        transmit_origins = np.zeros((n_tx, 3))
    rx_tof = np.linalg.norm(geometry - SCATTERER, axis=1) / C0
    raw = []
    t0_delays = []
    for n in range(n_tx):
        v = np.array([np.sin(polar_angles[n]), 0.0, np.cos(polar_angles[n])])
        source = transmit_origins[n] + focus_distances[n] * v
        to_source = np.linalg.norm(geometry - source, axis=1) / C0
        to_scatterer = np.linalg.norm(SCATTERER - source) / C0
        if focus_distances[n] > 0:
            t0 = to_source.max() - to_source  # all elements reach the focus together
            t_focus = to_source.max()
            before_focus = (SCATTERER - source) @ v < 0
            arrival = t_focus - to_scatterer if before_focus else t_focus + to_scatterer
        else:
            t0 = to_source - to_source.min()
            arrival = to_scatterer - to_source.min()
        t0_delays.append(t0)
        sample_times = initial_times[n] + np.arange(N_AX) / FS
        raw.append(_receive(sample_times, arrival + rx_tof, iq))
    scan = {
        "sampling_frequency": FS,
        "center_frequency": FC,
        "demodulation_frequency": FC,
        "sound_speed": C0,
        "initial_times": initial_times,
        "t0_delays": np.array(t0_delays),
        "tx_apodizations": np.ones((n_tx, N_EL)),
        "focus_distances": focus_distances,
        "transmit_origins": transmit_origins,
        "polar_angles": polar_angles,
        "azimuth_angles": np.zeros(n_tx),
    }
    _write_zea(path, scan, geometry, np.array(raw)[None], **kwargs)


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


def test_single_element_firing_delay(tmp_path):
    path = tmp_path / "fsa.hdf5"
    make_fsa_file(path, initial_time=0.1e-6, iq=True, firing_delay=0.4e-6)
    channel_data = openhrf_to_uff(str(path))
    x_axis, z_axis, image = _beamform(channel_data)
    _assert_peak_at_scatterer(x_axis, z_axis, image[..., 0])
    _assert_coherent(channel_data)


def test_ustb_single_element(tmp_path):
    """USTB STAI contributions: no correction; the Verasonics ones lack a time offset."""
    path = tmp_path / "fsa.hdf5"
    make_fsa_file(path, initial_time=0.3e-6, iq=True, convention="ustb_forward")
    reference = [w.delay for w in openhrf_to_uff(str(path)).sequence]
    with h5py.File(path, "a") as f:
        f.attrs["description"] = "USTB dataset FieldII_STAI_uniform_fov: STA (simulation)."
    field_ii = openhrf_to_uff(str(path))
    np.testing.assert_allclose([w.delay for w in field_ii.sequence], reference)
    assert not any("USTB correction" in name for name in field_ii.name)
    with h5py.File(path, "a") as f:
        f.attrs["description"] = "USTB dataset L7_STA_TheGB: STA (phantom)."
    with pytest.warns(UserWarning, match="lacks the time offset"):
        verasonics = openhrf_to_uff(str(path))
    np.testing.assert_allclose([w.delay for w in verasonics.sequence], reference)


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


POLAR = np.deg2rad([-12.0, 0.0, 5.0, 14.0])
INITIAL_TIMES = np.array([1e-6, -0.5e-6, 2e-6, 0.3e-6])


@pytest.mark.parametrize(
    "focus_distance",
    [10e-3, 30e-3],
    ids=["scatterer_beyond_focus", "scatterer_before_focus"],
)
@pytest.mark.parametrize("iq", [False, True], ids=["rf", "iq"])
def test_focused(tmp_path, focus_distance, iq):
    path = tmp_path / "focused.hdf5"
    make_virtual_source_file(path, np.full(4, focus_distance), POLAR, INITIAL_TIMES, iq=iq)
    channel_data = openhrf_to_uff(str(path))
    for wave, polar in zip(channel_data.sequence, POLAR, strict=True):
        assert wave.wavefront.value == 1  # spherical
        np.testing.assert_allclose(
            [float(wave.source.x), float(wave.source.z)],
            [focus_distance * np.sin(polar), focus_distance * np.cos(polar)],
            atol=1e-7,
        )
    x_axis, z_axis, image = _beamform(channel_data)
    _assert_peak_at_scatterer(x_axis, z_axis, image[..., 0])
    _assert_coherent(channel_data)


def test_focused_linear_scan(tmp_path):
    """One focused beam per transmit origin along the array (linear-array scan lines)."""
    path = tmp_path / "focused_linear.hdf5"
    origins = np.zeros((4, 3))
    origins[:, 0] = [-3e-3, 0.0, 2e-3, 5e-3]
    make_virtual_source_file(
        path, np.full(4, 25e-3), np.zeros(4), INITIAL_TIMES, transmit_origins=origins
    )
    channel_data = openhrf_to_uff(str(path))
    np.testing.assert_allclose(
        [float(w.source.x) for w in channel_data.sequence], origins[:, 0], atol=1e-7
    )
    np.testing.assert_allclose([float(w.source.z) for w in channel_data.sequence], 25e-3, rtol=1e-6)
    x_axis, z_axis, image = _beamform(channel_data)
    _assert_peak_at_scatterer(x_axis, z_axis, image[..., 0])
    _assert_coherent(channel_data)


@pytest.mark.parametrize("iq", [False, True], ids=["rf", "iq"])
def test_diverging(tmp_path, iq):
    path = tmp_path / "diverging.hdf5"
    make_virtual_source_file(path, np.full(4, -15e-3), POLAR, INITIAL_TIMES, iq=iq)
    channel_data = openhrf_to_uff(str(path))
    for wave, polar in zip(channel_data.sequence, POLAR, strict=True):
        assert wave.wavefront.value == 1  # spherical
        np.testing.assert_allclose(  # virtual source behind the array
            [float(wave.source.x), float(wave.source.z)],
            [-15e-3 * np.sin(polar), -15e-3 * np.cos(polar)],
            atol=1e-7,
        )
    x_axis, z_axis, image = _beamform(channel_data)
    _assert_peak_at_scatterer(x_axis, z_axis, image[..., 0])
    _assert_coherent(channel_data)


def test_mixed_transmit_types(tmp_path):
    """A plane wave, a focused and a diverging transmit in one sequence."""
    path = tmp_path / "mixed.hdf5"
    make_virtual_source_file(
        path, np.array([30e-3, -15e-3, 10e-3]), POLAR[:3], INITIAL_TIMES[:3], iq=True
    )
    pw_path = tmp_path / "pw.hdf5"
    make_plane_wave_file(pw_path, POLAR[:1], INITIAL_TIMES[:1], iq=True)
    with h5py.File(path, "a") as f, h5py.File(pw_path, "r") as pw:
        f["tracks/track_0/scan/focus_distances"][0] = 0.0
        f["tracks/track_0/scan/t0_delays"][0] = pw["tracks/track_0/scan/t0_delays"][0]
        f["tracks/track_0/data/raw_data"][0, 0] = pw["tracks/track_0/data/raw_data"][0, 0]
    channel_data = openhrf_to_uff(str(path))
    assert [w.wavefront.value for w in channel_data.sequence] == [0, 1, 1]
    assert "1 plane, 1 diverging, 1 focused" in channel_data.name[-1]
    x_axis, z_axis, image = _beamform(channel_data)
    _assert_peak_at_scatterer(x_axis, z_axis, image[..., 0])
    _assert_coherent(channel_data)


def test_plane_wave_direction_out_of_plane(tmp_path):
    """zea (polar, azimuth) -> USTB (azimuth, elevation) for a wave steered out of the x-z plane."""
    path = tmp_path / "pw.hdf5"
    make_plane_wave_file(path, np.array([0.3]), initial_times=np.array([0.0]))
    with h5py.File(path, "a") as f:
        f["tracks/track_0/scan/azimuth_angles"][...] = 0.4
    with pytest.warns(UserWarning, match="t0_delays differ"):  # t0_delays are for azimuth 0
        source = openhrf_to_uff(str(path)).sequence[0].source
    v = [np.sin(0.3) * np.cos(0.4), np.sin(0.3) * np.sin(0.4), np.cos(0.3)]
    ustb_direction = [
        np.sin(source.azimuth) * np.cos(source.elevation),
        np.sin(source.elevation),
        np.cos(source.azimuth) * np.cos(source.elevation),
    ]
    np.testing.assert_allclose(ustb_direction, v, atol=1e-7)


def test_warns_when_t0_delays_do_not_match(tmp_path):
    """Technion layout: steered "plane waves" with zero t0_delays."""
    path = tmp_path / "technion_like.hdf5"
    make_plane_wave_file(path, np.array([0.3]), initial_times=np.array([0.0]))
    with h5py.File(path, "a") as f:
        f["tracks/track_0/scan/t0_delays"][...] = 0.0
    with pytest.warns(UserWarning, match="t0_delays differ"):
        channel_data = openhrf_to_uff(str(path))
    assert channel_data.sequence[0].delay == pytest.approx(0.0, abs=1e-12)


@pytest.mark.parametrize("focus_distance", [0.0, 30e-3, -15e-3], ids=["pw", "focused", "dw"])
def test_ustb_correction(tmp_path, focus_distance):
    """USTB contributions: initial_times = wave.delay + zea's first arrival at the origin."""
    path = tmp_path / "ustb.hdf5"
    wave_delays = np.array([0.1e-6, -0.2e-6, 0.3e-6, 0.0])
    geometry = _probe_geometry()
    if focus_distance == 0:
        make_plane_wave_file(path, POLAR, np.zeros(4))
    else:
        make_virtual_source_file(path, np.full(4, focus_distance), POLAR, np.zeros(4))
    with h5py.File(path, "a") as f:
        f.attrs["description"] = "USTB dataset synthetic: test (phantom)."
        t0_delays = f["tracks/track_0/scan/t0_delays"][()]
        first_arrival = (t0_delays + np.linalg.norm(geometry, axis=1) / C0).min(axis=1)
        f["tracks/track_0/scan/initial_times"][...] = wave_delays + first_arrival

    corrected = openhrf_to_uff(str(path))
    np.testing.assert_allclose([w.delay for w in corrected.sequence], wave_delays, atol=1e-10)
    assert "USTB correction applied" in corrected.name[-1]
    # The motion files were written without the first arrival: left as stored
    with h5py.File(path, "a") as f:
        f.attrs["description"] = "USTB dataset SWE_L7_type_I: shear wave elastography (phantom)."
    motion = openhrf_to_uff(str(path))
    assert not any("USTB correction" in name for name in motion.name)
    # As stored, the delays are later by about half a pitch of travel time (no
    # element at the origin: the first arrival there is later than the wavefront)
    as_stored = openhrf_to_uff(str(path), ustb_correction=False)
    difference = np.array([w.delay for w in as_stored.sequence]) - wave_delays
    assert np.all(difference > 0) and np.all(difference < 0.6 * PITCH / C0)


def _ustb_channel_data(sources, wave_delays, initial_time):
    """USTB channel data with one wave per source (a steering angle for a plane wave)."""
    geometry = np.zeros((7, N_EL))
    geometry[0:3] = _probe_geometry().T
    geometry[5] = PITCH
    probe = Probe(geometry=geometry)
    sequence = []
    for source, delay in zip(sources, wave_delays, strict=True):
        plane = np.ndim(source) == 0
        sequence.append(
            Wave(
                wavefront=Wavefront.plane if plane else Wavefront.spherical,
                source=Point(distance=np.inf, azimuth=float(source), elevation=0.0)
                if plane
                else Point(xyz=np.asarray(source, dtype=float)),
                sound_speed=C0,
                delay=float(delay),
                probe=probe,
            )
        )
    rng = np.random.default_rng(0)
    return ChannelData(
        data=rng.standard_normal((50, N_EL, len(sequence), 2)).astype(np.float32),
        probe=probe,
        sequence=sequence,
        sampling_frequency=FS,
        initial_time=initial_time,
        sound_speed=C0,
        modulation_frequency=0.0,
        pulse=Pulse(center_frequency=FC),
    )


def _round_trip(tmp_path, channel_data, dataset="synthetic"):
    """UFF -> OpenH-RF (convert_ustb_to_openh_rf.py) -> UFF (openhrf_to_uff.py)."""
    meta = {"probe": "synthetic", "probe_type": "linear", "tier": "phantom", "view": "test"}
    data, scan, probe, _, _ = uff_to_zea(channel_data, meta)
    path = tmp_path / "round_trip.hdf5"
    description = f"USTB dataset {dataset}: test (phantom). {TIMING_NOTE}"
    _write_zea(path, scan, probe["probe_geometry"], data["raw_data"], description)
    return openhrf_to_uff(str(path)), scan


ELEMENTS = _probe_geometry()
ROUND_TRIP_SOURCES = {
    "plane": list(POLAR),
    "focused": [[-6e-3, 0, 30e-3], [0, 0, 20e-3], [4e-3, 0, 30e-3], [15e-3, 0, 25e-3]],
    "diverging": [[-3e-3, 0, -15e-3], [0, 0, -10e-3], [2e-3, 0, -15e-3], [12e-3, 0, -8e-3]],
    "single_element": [ELEMENTS[0], ELEMENTS[20], ELEMENTS[31], ELEMENTS[63]],
}


@pytest.mark.parametrize("kind", list(ROUND_TRIP_SOURCES))
def test_round_trip_from_ustb(tmp_path, kind):
    """convert_ustb_to_openh_rf.py and openhrf_to_uff.py are each other's inverse.

    The pixel is sampled at rx + tx - wave.delay - initial_time in USTB, so the
    waves must come back with the same source and with wave.delay + initial_time
    in wave.delay (openhrf_to_uff sets initial_time = 0).
    """
    sources = ROUND_TRIP_SOURCES[kind]
    wave_delays = np.array([0.1e-6, -0.2e-6, 0.3e-6, 0.0])
    initial_time = 0.8e-6
    original = _ustb_channel_data(sources, wave_delays, initial_time)
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # no mismatch between t0_delays and the wavefront
        converted, scan = _round_trip(tmp_path, original)

    assert converted.initial_time == 0.0
    np.testing.assert_allclose(
        [w.delay for w in converted.sequence], wave_delays + initial_time, atol=1e-11
    )
    for wave, source in zip(converted.sequence, sources, strict=True):
        if kind == "plane":
            assert wave.wavefront == Wavefront.plane
            assert float(wave.source.azimuth) == pytest.approx(source, abs=1e-7)
        else:
            assert wave.wavefront == Wavefront.spherical
            np.testing.assert_allclose(
                [float(wave.source.x), float(wave.source.y), float(wave.source.z)],
                source,
                atol=1e-8,
            )
    np.testing.assert_array_equal(converted.data, original.data)
    assert f"Transmits: 4 {kind.replace('_', '-')}" in converted.name
    assert not any("USTB correction" in name for name in converted.name)
    # zea convention: the first element fires at 0
    np.testing.assert_allclose(scan["t0_delays"].min(axis=1), 0.0, atol=1e-12)


def test_round_trip_image(tmp_path):
    """A scatterer simulated in the zea convention, read into USTB and written back.

    The file written by convert_ustb_to_openh_rf.py must have the initial_times
    and t0_delays of the simulation again.
    """
    path = tmp_path / "pw.hdf5"
    make_plane_wave_file(path, POLAR, initial_times=INITIAL_TIMES)
    channel_data = openhrf_to_uff(str(path))
    with h5py.File(path, "r") as f:
        simulated = {k: v[()] for k, v in f["tracks/track_0/scan"].items()}
    _, scan = _round_trip(tmp_path, channel_data)
    np.testing.assert_allclose(scan["initial_times"], simulated["initial_times"], atol=1e-11)
    np.testing.assert_allclose(scan["t0_delays"], simulated["t0_delays"], atol=1e-11)
    np.testing.assert_allclose(scan["polar_angles"], simulated["polar_angles"], atol=1e-7)


def test_timing_version_2_needs_no_correction(tmp_path):
    """Files of the present convert_ustb_to_openh_rf.py are exact as stored."""
    path = tmp_path / "sta.hdf5"
    make_fsa_file(path, initial_time=0.3e-6, iq=True, convention="ustb_forward")
    reference = [w.delay for w in openhrf_to_uff(str(path)).sequence]
    with h5py.File(path, "a") as f:
        f.attrs["description"] = f"USTB dataset L7_STA_TheGB: STA (phantom). {TIMING_NOTE}"
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # no "lacks the time offset" warning
        channel_data = openhrf_to_uff(str(path))
    np.testing.assert_allclose([w.delay for w in channel_data.sequence], reference)


def test_round_trip_single_element_wave_sound_speed(tmp_path):
    """wave.delay holds |e|/c for the sound speed of the wave (Verasonics import).

    experimental_STAI_dynamic_range has wave.sound_speed = 1540 and channel data
    sound_speed = 1470. Every transmit is recorded with the same time offset, so
    initial_times must be one value, and the waves come back with |e|/c for the
    sound speed of the channel data.
    """
    sources = ROUND_TRIP_SOURCES["single_element"]
    radius = np.linalg.norm(sources, axis=1)
    wave_speed, offset = 1.05 * C0, -2.3e-6
    original = _ustb_channel_data(sources, radius / wave_speed + offset, initial_time=2e-6)
    for wave in original.sequence:
        wave.sound_speed = wave_speed
    converted, scan = _round_trip(tmp_path, original)
    np.testing.assert_allclose(scan["initial_times"], 2e-6 + offset, atol=1e-12)
    np.testing.assert_allclose(
        [w.delay for w in converted.sequence], radius / C0 + offset + 2e-6, atol=1e-11
    )
