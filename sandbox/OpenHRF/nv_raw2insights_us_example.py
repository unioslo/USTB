"""NV-Raw2Insights-US (OpenH-RF) full-synthetic-aperture data beamformed with USTB.

Downloads one sample (232 MB) of the NV-Raw2Insights-US dataset from the
OpenH-RF collection on the Hugging Face Hub, converts it to a USTB
``ChannelData`` with ``openhrf_to_uff.py`` and beamforms it with the USTB
Python DAS on the grid of the DAS image stored in the file, which it is
compared with.

https://huggingface.co/datasets/nvidia/OpenH-RF/tree/main/nv-raw2insights-us

Each sample is a k-Wave simulation of a 180-element linear array (single-element
transmits, all elements receiving, baseband IQ at 13.3 MHz) over a phantom with
cysts. The whole dataset is 923 samples, 214 GB: this example reads only one.

Requirements (in the USTB Python environment)::

    pip install h5py hdf5plugin huggingface_hub

The ``# %%`` markers split the script into cells for the VS Code Interactive Window.
"""

# %% Imports
import os

import h5py
import matplotlib.pyplot as plt
import numpy as np
from huggingface_hub import hf_hub_download
from openhrf_to_uff import openhrf_to_uff
from pyuff_ustb.objects import LinearScan

from ustb.enums import Dimension, Window
from ustb.midprocess import DAS

try:
    here = os.path.dirname(os.path.abspath(__file__))
except NameError:  # Interactive Window runs from the file's folder
    here = os.getcwd()

# %% Download one sample
data_path = os.path.join(here, "..", "..", "data", "OpenH-RF")
sample = "nv_r2i_us_train_0000.hdf5"
filename = hf_hub_download(
    "nvidia/OpenH-RF",
    f"nv-raw2insights-us/data/{sample}",
    repo_type="dataset",
    local_dir=data_path,
)

# %% Convert to USTB
channel_data = openhrf_to_uff(filename)
print(
    f"Channel data: {channel_data.N_samples} samples, {channel_data.N_channels} channels, "
    f"{channel_data.N_waves} waves, {channel_data.N_frames} frame(s), "
    f"demodulated at {channel_data.modulation_frequency / 1e6:.2f} MHz"
)

# %% Reference images stored in the file, and their grid
with h5py.File(filename, "r") as f:
    coordinates = f["tracks/track_0/data/image/coordinates"][()]  # [z, x, xyz]
    zea_das = f["tracks/track_0/data/image/values"][0]
    zea_corrected = f["tracks/track_0/data/bmode_focused/values"][0]
x_axis = coordinates[0, :, 0].astype(np.float64)
z_axis = coordinates[:, 0, 2].astype(np.float64)

# %% Beamform: synthetic transmit and receive aperture, f-number 1.5
mid = DAS()
mid.channel_data = channel_data
mid.scan = LinearScan(x_axis=x_axis, z_axis=z_axis)
mid.dimension = Dimension.both
# The transmit sources sit on the array: use the spherical delay everywhere
# (the default "hybrid" model uses a plane-wave delay within 1 mm of the array)
mid.spherical_transmit_delay_model = "spherical"
for apodization in (mid.receive_apodization, mid.transmit_apodization):
    apodization.window = Window.tukey25
    apodization.f_number = np.array([1.5, 1.5])
b_data = mid.go()

envelope = np.abs(np.asarray(b_data.data)[:, 0, 0, 0]).reshape(len(x_axis), len(z_axis)).T
ustb_db = 20 * np.log10(envelope / envelope.max() + 1e-12)
correlation = np.corrcoef(np.clip(ustb_db, -60, 0).ravel(), zea_das.ravel().astype(float))[0, 1]
print(f"Correlation with the zea DAS image stored in the file: {correlation:.2f}")

# %% Plot
extent = [x_axis[0] * 1e3, x_axis[-1] * 1e3, z_axis[-1] * 1e3, z_axis[0] * 1e3]
fig, axes = plt.subplots(1, 3, figsize=(16, 6), constrained_layout=True)
panels = [
    (ustb_db, "USTB DAS (tukey25, f# 1.5)", (-60, 0)),
    (zea_das, "zea DAS (stored in the file)", (0, 255)),
    (zea_corrected, "Aberration-corrected (stored in the file)", (0, 255)),
]
for ax, (image, title, clim) in zip(axes, panels, strict=True):
    ax.imshow(image, cmap="gray", extent=extent, vmin=clim[0], vmax=clim[1])
    ax.set_title(title)
    ax.set_xlabel("x [mm]")
axes[0].set_ylabel("z [mm]")
fig.suptitle(f"NV-Raw2Insights-US {sample}")
output_path = os.path.join(here, "output", "nv_raw2insights_us_example.png")
os.makedirs(os.path.dirname(output_path), exist_ok=True)
fig.savefig(output_path, dpi=110)
print(f"Image saved to {output_path}")
plt.show()
