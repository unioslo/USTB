"""Technion bladder (OpenH-RF) phased-array channel data beamformed with USTB.

Streams one frame (about 54 MB) of a Technion bladder sweep from the OpenH-RF
collection on the Hugging Face Hub, converts it to a USTB ``ChannelData`` with
``openhrf_to_uff.py`` and beamforms it with the USTB Python DAS, one image line
per transmit, as a sector scan. Frame 30 of ``a1.hdf5`` is the frame of the
dataset's reference ``assets/bmode.png``, which is shown next to it.

https://huggingface.co/datasets/nvidia/OpenH-RF/tree/main/technion/bladder

In-vivo human bladder, GE Vivid S70 with a 64-element 3Sc-RS phased array:
180 focused transmits, one per image line, steered over +/-45 deg, tissue
harmonic IQ demodulated at 3.44 MHz. The sweeps are about 6 GB each (14 sweeps,
84 GB): this example reads one frame.

The files describe the transmits as plane waves (``focus_distances = inf``) at
the line angles with zero ``t0_delays``; the focused transmit itself is not
stored. openhrf_to_uff therefore returns steered plane waves. That is exact for
scanline beamforming (transmit apodization ``Window.scanline``): along its own
line, both a plane wave and the focused beam reach depth r at r/c. Do not use
these waves for anything that needs the full transmit wavefield (e.g. compounding
or multi-line beamforming).

Requirements (in the USTB Python environment)::

    pip install h5py hdf5plugin huggingface_hub

The ``# %%`` markers split the script into cells for the VS Code Interactive Window.
"""

# %% Imports
import os

import matplotlib.pyplot as plt
import numpy as np
from huggingface_hub import hf_hub_download
from openhrf_download_subset import download_subset
from openhrf_to_uff import openhrf_to_uff
from pyuff_ustb.objects import Point, SectorScan

from ustb.enums import Dimension, Window
from ustb.midprocess import DAS
from ustb.plotting import plot_beamformed_data

try:
    here = os.path.dirname(os.path.abspath(__file__))
except NameError:  # Interactive Window runs from the file's folder
    here = os.getcwd()

# %% Stream one frame
sweep = "a1"
frame = 30  # frame of the dataset's reference assets/bmode.png
data_path = os.path.join(here, "..", "..", "data", "OpenH-RF", "technion", "bladder")
filename = os.path.join(data_path, f"{sweep}_frame_{frame}.hdf5")
download_subset(
    f"hf://nvidia/OpenH-RF/technion/bladder/data/{sweep}.hdf5",
    filename,
    first_frame=frame,
    n_frames=1,
    frames_per_read=1,
)  # skipped if the file already exists

# %% Convert to USTB
channel_data = openhrf_to_uff(filename)
print(
    f"Channel data: {channel_data.N_samples} samples, {channel_data.N_channels} channels, "
    f"{channel_data.N_waves} waves, demodulated at "
    f"{channel_data.modulation_frequency / 1e6:.2f} MHz"
)

# %% Sector scan: one image line per transmit, down to the last sample
azimuth_axis = np.array([float(wave.source.azimuth) for wave in channel_data.sequence])
max_depth = (
    channel_data.N_samples * channel_data.sound_speed / (2 * channel_data.sampling_frequency)
)
scan = SectorScan(
    azimuth_axis=azimuth_axis,
    depth_axis=np.linspace(0, max_depth, 2 * channel_data.N_samples),
    origin=Point(distance=0.0, azimuth=0.0, elevation=0.0),
)

# %% Beamform
mid = DAS()
mid.channel_data = channel_data
mid.scan = scan
mid.dimension = Dimension.both
mid.transmit_apodization.window = Window.scanline
mid.receive_apodization.window = Window.none
b_data = mid.go()

# %% Plot, next to the dataset's reference image
fig, ax = plot_beamformed_data(
    b_data, title=f"Technion bladder {sweep}, frame {frame} (USTB DAS)", dynamic_range=60
)
output_path = os.path.join(here, "output", "technion_bladder_example.png")
os.makedirs(os.path.dirname(output_path), exist_ok=True)
fig.savefig(output_path, dpi=120, bbox_inches="tight")
print(f"Image saved to {output_path}")

reference = hf_hub_download(
    "nvidia/OpenH-RF",
    "technion/bladder/assets/bmode.png",
    repo_type="dataset",
    local_dir=os.path.join(here, "..", "..", "data", "OpenH-RF"),
)
fig_ref, ax_ref = plt.subplots(figsize=(8, 6))
ax_ref.imshow(plt.imread(reference))
ax_ref.set_title(f"Reference: zea pipeline, {sweep} frame {frame} (assets/bmode.png)")
ax_ref.axis("off")
plt.show()
