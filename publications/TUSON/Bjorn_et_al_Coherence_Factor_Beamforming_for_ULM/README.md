# Coherence Factor beamforming for Ultrasound Localization Microscopy

Code to reproduce the figures and numbers of

> S. A. Bjørn, A. Austeng and O. M. H. Rindal, "Enhanced Ultrasound
> Localization Microscopy through Coherence Factor Adaptive Beamforming"
> (manuscript in preparation),

which is based on Simon Andreas Bjørn's MSc thesis (University of Oslo, 2025).
The scripts compare delay-and-sum (DAS) and coherence factor (CF) beamforming
inside the USTB `+ulm` module (the PALA localizer, tracker and pairing code)
on the two OPULM/PALA datasets that are distributed as raw RF data.

No data is simulated here. Both datasets are downloaded and only processed.

## Data

| Dataset | Source | Put it in |
|---|---|---|
| In silico flow, 20 x 1000 frames | Zenodo [4343435](https://zenodo.org/records/4343435): `PALA_data_InSilicoFlow_RF.zip` and `PALA_data_InSilicoFlow.zip` | `data/PALA_data_InSilicoFlow/` (unzip both) |
| In vivo rat brain, 250 x 800 frames | Zenodo [7883227](https://zenodo.org/records/7883227): `param.mat` and the `RF_xxx_to_yyy.zip` archives | `data/param.mat` and `data/RF/RF_001.hdf5` ... |

`examples/ulm/OPULM_data_preparation_flow.m` and
`examples/ulm/OPLUM_data_preparation_RatBrain.m` download the files (the rat
brain script fetches the first 25 chunks). The scripts in this folder read the
downloaded files directly, one chunk at a time, so the UFF files written by
those examples are not needed.

Paths, beamforming settings, ULM parameters and regions of interest are all in
`ulm_paper_config.m`.

## How to run

```matlab
addpath(<path to USTB>)
cd publications/TUSON/Bjorn_et_al_Coherence_Factor_Beamforming_for_ULM

process_insilico              % about 2 minutes per chunk, 20 chunks
figures_insilico

process_invivo                % about 10 minutes per chunk, 250 chunks
figures_invivo
figure_invivo_svd_placement

% Parameter and noise study, see below
process_insilico_variants     % 22 conditions of 20 chunks
figures_insilico_variants
figures_insilico_noise
sweep_insilico_localization
table_insilico_psf_width
```

The two `process_*` scripts write one result file per chunk to
`data/ULM_coherence_paper/` and skip chunks that are already there, so they can
be stopped and restarted. Set `chunks` first to process a subset, for example
`chunks = 1:5; process_invivo`. The `figures_*` scripts use whatever chunks have
been processed. Figures are written to `data/ULM_coherence_paper/figures/` with
the file names and sub-folders of the manuscript's `figures/` folder.

`process_insilico`, `process_invivo`, `process_insilico_variants` and
`sweep_insilico_localization` can process chunks in parallel
with the Parallel Computing Toolbox: `workers = 10; process_invivo`. One in vivo
chunk needs about 15 GB of RAM. The in vivo results and figures go to a folder
per F-number, `invivo_F1p5` for the default.

Requirements: MATLAB with the Image Processing Toolbox (used by `+ulm`) and the
Signal Processing Toolbox (`butter`, for the in vivo bandpass filter), the
USTB MEX beamformer, and about 32 GB of RAM (lower `frames_per_batch` in the
config if memory is short).

## Which script makes which figure

| Manuscript item | File | Script |
|---|---|---|
| Fig. 3, clutter-filter placement | `invivo/svd/das_SVD.jpg`, `cf_SVD_after.jpg`, `cf_SVD.jpg` | `figure_invivo_svd_placement` |
| Fig. 4, ground truth and regions | `opulm_flow/fig1_Target.pdf` | `figures_insilico` |
| Fig. 5, reconstructed regions | `opulm_flow/2_per_lambda/fig2_horseshoe.pdf`, `fig2_flow.pdf`, `fig2_cross.pdf` | `figures_insilico` |
| Fig. 6, axial separation | `opulm_flow/fig6_gap.pdf` | `figures_insilico` |
| Fig. 7, lateral separation | `opulm_flow/fig7_horizontal_gap.pdf` | `figures_insilico` |
| Fig. 8, TP, FN and FP | `opulm_flow/2_per_lambda/fig3_TP_FP_FN.pdf` | `figures_insilico` |
| Fig. 9, precision, sensitivity, Jaccard | `opulm_flow/2_per_lambda/fig5_Jacc.pdf` | `figures_insilico` |
| Numbers in the simulation results text | `opulm_flow/insilico_statistics.txt` | `figures_insilico` |
| Fig. 10, rat brain DAS against CF | `invivo_F1p5/parameters/compare_generic.png`, `compare_generic1.png` to `3.png` | `figures_invivo` |
| Fig. 11 and metrics table | `invivo_F1p5/parameters/metrics_generic.png`, `invivo_metrics.txt` | `figures_invivo` |

Figs. 1 and 2 of the manuscript are drawings, and the numbered arrows and boxes
in Fig. 10 were added by hand.

## Files

| File | Purpose |
|---|---|
| `ulm_paper_config.m` | all paths and parameters |
| `insilico_load_chunk.m`, `invivo_load_chunk.m` | read one chunk of RF data into `uff.channel_data` |
| `beamform_das_cf.m` | DAS and CF from the same delayed data, in batches of frames |
| `run_ulm.m` | localization and tracking with `ulm.ULM` |
| `ulm_density_image.m` | accumulate tracks into a ULM image |
| `match_histogram.m`, `ulm_image_metrics.m` | histogram matching and the three in vivo indices |
| `add_white_noise.m` | noise on the simulated channel data |
| `add_channel_noise.m`, `insilico_echo_spectrum.m` | white or band-limited noise for the noise study |
| `process_insilico.m`, `process_invivo.m` | the processing pipelines |
| `process_insilico_variants.m`, `figures_insilico_variants.m`, `figures_insilico_noise.m`, `insilico_variant_tag.m` | simulation with several ULM parameter sets, F-numbers and noise levels and types |
| `sweep_insilico_localization.m` | localization window against `NLocalMax` on the simulation |
| `table_insilico_psf_width.m` | width of the bubble response in the DAS and CF images |
| `figures_insilico.m`, `figures_invivo.m`, `figure_invivo_svd_placement.m` | the figures |

## Processing in short

The settings are the ones in the scripts that made the results of the thesis,
https://bitbucket.org/simonabj-dev/ulm (`InSilicoFlow/` and
`InVivoRatBrain/`). `ulm_paper_config.m` names the file each value comes from.

In silico: white Gaussian noise is added to the channel data (10 dB SNR, signal
power measured per 250 frames). The data is beamformed on a lambda/2 grid with
a Hamming receive apodization at F# 0.8. Bubbles are localized with the radial
symmetry method and tracked with the Hungarian tracker, with the same
parameters for both beamformers: `fwhm` [3 3], `NLocalMax` 2 and
`max_linking_distance` 3. These are the values tuned for CF in the thesis. The
thesis used `fwhm` [5 5], `NLocalMax` 4 and `max_linking_distance` 3 for DAS,
which gives DAS a lower Jaccard index than the values used here.

`numberOfParticles` is 45 and `min_length` is 15. Localizations along accepted
tracks are paired with the true positions (lambda/4 for a true positive).
Precision, sensitivity and the Jaccard index are computed per chunk, and the
mean and standard deviation over the chunks are reported. Tracks are
accumulated on a lambda/12 grid.

In vivo: the channel data of each chunk is clutter filtered before
beamforming, with the SVD filter (`cutoff = 5`, removes the first four singular
vectors) and then a second order Butterworth bandpass of 50 to 250 Hz along
slow time. It is beamformed on the lambda/2 grid with a Hamming receive
apodization at F# 1.5. `numberOfParticles` is 350. ULM is run with three
parameter sets:

| | generic, DAS and CF | tuned, DAS | tuned, CF |
|---|---|---|---|
| `fwhm` | [5 5] | [5 5] | [3 3] |
| `NLocalMax` | 7 | 4 | 2 |
| `max_linking_distance` | 2 | 3 | 3 |

The third set, swapped, is the tuned set with the beamformers swapped, so that
each tuned set is available for both beamformers. `figures_invivo` makes four
comparisons from these: generic, small ([3 3], 2, 3 for both), large
([5 5], 4, 3 for both) and tuned. The DAS image of the tuned set is the
histogram-matching reference of the image indices. Tracks from all chunks are
accumulated on a lambda/20 grid (4.9 um).

Image indices, on the density images after cube-root compression, min-max
normalization and histogram matching (256 bins) to the tuned DAS image:

- local contrast: mean of the standard deviation in a 3 x 3 window,
- smoothness: mean Sobel gradient magnitude (higher is less smooth),
- entropy: Shannon entropy in bits, on bins of width 0.005.

The difference images of the regions of interest are made per region: both
crops are normalized, the CF crop is histogram matched to the DAS crop, and the
positive and negative parts of the difference are each scaled to their own
range.

## Parameter and noise study

These scripts back the choice of ULM parameters. They are not needed for the
figures of the manuscript.

- `process_insilico_variants` runs the simulation with three parameter sets,
  each with both beamformers: small ([3 3], 2, 3), large ([5 5], 4, 3) and the
  in vivo generic set ([5 5], 7, 2), written as `fwhm`, `NLocalMax`, linking
  distance. The conditions are in `ulm_paper_config.m`: F# 0.8 and F# 1.5 with
  the 10 dB SNR of the thesis; F# 0.8 without noise and with an SNR of 0, -10
  and -20 dB; band-limited noise at the same four levels; and four more noise
  realizations (seeds) at 10 and -20 dB. Results go to
  `data/ULM_coherence_paper/sim_variants/`.
- `add_channel_noise` adds the noise. White noise is the thesis model and gives
  the same samples as `add_white_noise`. "echo" noise is white noise filtered
  along fast time to the power spectrum of the echoes (transmit and receive),
  and "receive" noise to the square root of it (receive only). The noise is
  scaled after filtering, so the SNR is always the mean signal power over the
  noise power. `insilico_echo_spectrum` estimates the spectrum from chunk 1
  without noise, and the share of the signal and noise power in the -6 dB band
  of the echoes.
- `figures_insilico_variants` writes, to `opulm_flow/variants/`, the images,
  the canal separation, the counts and the Jaccard index per chunk of every
  condition and comparison, and `variants_table.txt` with precision,
  sensitivity and Jaccard index.
- `figures_insilico_noise` writes the noise figures to the same folder:
  `noise_spectrum.pdf` (the spectra), `noise_metrics.pdf` (metrics against the
  SNR, white noise), `noise_colour.pdf` (Jaccard index against the in-band SNR
  for the three noise types), `noise_seeds.pdf` (Jaccard index per chunk and
  seed), and the tables `noise_table.txt` and `noise_seeds.txt`.
- `sweep_insilico_localization` runs windows of 3, 5 and 7 pixels against
  `NLocalMax` 2 to 5 on chunks 1, 6 and 15 at both F-numbers and plots the
  Jaccard index (`opulm_flow/parameters/grid_window_nlocalmax.pdf`).
- `table_insilico_psf_width` measures the -6 dB width of the bubble response
  in the DAS and CF images (`opulm_flow/parameters/psf_width.txt`).
- In vivo, `f_number = 0.8; process_invivo; figures_invivo` runs all sets and
  comparisons at another F-number.

## Where this differs from the thesis scripts

- **Coherence factor normalization.** The coherence factor gets the same
  receive apodization as DAS, so it is divided by the number of elements inside
  the F-number aperture of each pixel. The thesis scripts did not set this, and
  the factor was then divided by all 128 channels and scaled with the aperture
  size, which is depth dependent. The CF numbers therefore differ from the
  thesis. DAS is not affected.
- **Noise realization.** Seeded per chunk here, not seeded in the thesis scripts.
- **Ground truth.** The thesis scripts read the true positions and the target
  image from a file `SimulationTarget.mat`, and the script that wrote it is not
  in the repository. Here the true positions are `ListPos` of the RF files and
  the target image is rendered from `PALA_InSilicoFlow_v3_pos_Tracks_dt.mat`.
- **Figures.** The thesis figures of the in vivo data were made in Julia
  (GLMakie). They are redrawn in MATLAB with the same regions (given in ULM
  pixels), compression and difference image. Histogram matching and the
  entropy bins are rewritten after the Julia packages
  (`ImageContrastAdjustment`, `StatsBase`) and have not been compared number
  by number with them.
- **Vessel separation (Figs. 6 and 7).** The measured gap is the widest run of
  pixels below 5 % of the ground-truth maximum between the two canals. The
  simulated distance is a straight line fitted to the gap measured on the
  ground-truth image.

## Open points

Where the thesis scripts and the manuscript disagree. Marked CHECK in
`ulm_paper_config.m`.

- **In vivo F-number.** F# 1.5 is used, as the thesis and the manuscript say.
  `InVivoRatBrain/Beamforming.m` as committed has F# 0.8 on receive and
  transmit. `f_number = 0.8; process_invivo; figures_invivo` runs that case,
  and its results and figures go to their own folder.
- **In silico `numberOfParticles`.** `InSilicoFlow/Setup.m` has 45, the
  manuscript table 40.
- **In silico localization parameters.** `InSilicoFlow/Localization.m` as
  committed has `fwhm` [3 3], `NLocalMax` 5 (DAS) and 4 (CF) and linking
  distance 2, which `Params.txt` lists for the lambda grid. The values used
  here are the ones `Params.txt` lists for the lambda/2 grid, which are also
  in the manuscript table.
- **In vivo generic set.** `NLocalMax` 7 and `numberOfParticles` 350 are read
  from `Setup.m` and `Main.m`. The thesis table only gives `fwhm` and the
  linking distance.
- **Manuscript text on the image indices.** The manuscript describes a
  15 x 15 window, the squared gradient and entropy in nats. The thesis script
  uses a 3 x 3 window, the gradient magnitude and bits.
- **Bandpass filter.** The 50 to 250 Hz Butterworth filter is not mentioned in
  the manuscript.

Facts read from the datasets that the manuscript text should be checked against:

- The in silico flow data has three plane waves (0 and +/- 4.76 degrees), not five.
- The in silico frame rate is 500 Hz and the in vivo frame rate is 1000 Hz.
- The rat-brain pixel grid shipped with the data is already lambda/2, so it is
  not upsampled.
