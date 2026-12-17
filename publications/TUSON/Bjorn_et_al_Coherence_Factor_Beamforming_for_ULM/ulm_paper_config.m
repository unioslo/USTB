function cfg = ulm_paper_config(invivo_f_number)
%ULM_PAPER_CONFIG  All paths and parameters used to produce the figures of
%   Bjorn et al., "Enhanced Ultrasound Localization Microscopy through
%   Coherence Factor Adaptive Beamforming".
%
%   Every script in this folder reads its settings from here, so a
%   parameter is changed in one place only. The values are the ones in the
%   scripts that made the results of Simon A. Bjorn's MSc thesis (UiO,
%   2025), https://bitbucket.org/simonabj-dev/ulm, folders InSilicoFlow and
%   InVivoRatBrain. The file each value is read from is given in the
%   comment. Where the thesis scripts and the manuscript disagree it is
%   marked CHECK.
%
%   The one deliberate difference from the thesis scripts is the
%   normalization of the coherence factor, see beamform_das_cf.
%
%   cfg = ulm_paper_config(invivo_f_number) sets another in vivo F-number.
%   The in vivo results and figures of each F-number go to their own folder.
if nargin < 1, invivo_f_number = 1.5; end

%% Paths
cfg.data_path    = fullfile(ustb_path(), 'data');
cfg.results_path = fullfile(cfg.data_path, 'ULM_coherence_paper');
cfg.figure_path  = fullfile(cfg.results_path, 'figures');

%% Settings shared by both datasets
cfg.frames_per_batch = 50;                 % frames beamformed at a time (memory)

cfg.ulm.algorithm       = ulm.algorithm.radial; % radial symmetry localizer
cfg.ulm.min_length      = 15;   % minimum track length [frames]
cfg.ulm.max_gap_closing = 0;

%% OPULM / PALA in silico flow (Zenodo record 4343435)
% InSilicoFlow/Setup.m, Beamforming.m, Localization.m and Params.txt
cfg.insilico.pala_path = fullfile(cfg.data_path, 'PALA_data_InSilicoFlow');
cfg.insilico.chunks    = 1:20;  % 20 chunks of 1000 frames
cfg.insilico.upscale   = 2;     % native scan is lambda x lambda
cfg.insilico.framerate = 500;
cfg.insilico.snr_db      = 10;  % SNR after adding white noise to the channel data
cfg.insilico.noise_block = 250; % frames per noise block; the signal power is
                                % measured per block (subchunk_size in Beamforming.m)

cfg.insilico.beamforming.f_number          = 0.8;
cfg.insilico.beamforming.window            = uff.window.hamming;
cfg.insilico.beamforming.transmit_window   = uff.window.none;
cfg.insilico.beamforming.transmit_f_number = 1;

cfg.insilico.resolution        = 6;  % ULM pixels per B-mode pixel: lambda/12 on the lambda/2 grid
cfg.insilico.numberOfParticles = 45; % Setup.m. CHECK: the manuscript table says 40.

% Localization and tracking, the same for both beamformers. These are the
% values tuned for CF in "scan 2" of Params.txt. They also give DAS a higher
% Jaccard index than the values tuned for DAS in the thesis, which are kept
% in ulm_thesis_das for process_insilico_variants.m.
% CHECK: Localization.m as committed has the "scan 1" values
% (fwhm [3 3], NLocalMax 5 for DAS and 4 for CF, linking distance 2).
cfg.insilico.ulm.das = struct('fwhm', [3 3], 'NLocalMax', 2, 'max_linking_distance', 3);
cfg.insilico.ulm.cf  = cfg.insilico.ulm.das;
cfg.insilico.ulm_thesis_das = struct('fwhm', [5 5], 'NLocalMax', 4, 'max_linking_distance', 3);

% Regions of interest of the simulated scene, [x_min x_max z_min z_max] in mm
cfg.insilico.roi.horseshoe      = [-4.89 -3.62 3.59 4.75];
cfg.insilico.roi.flow           = [-4.70 -0.78 4.95 7.30];
cfg.insilico.roi.cross          = [ 5.45  6.34 8.98 9.50];
cfg.insilico.roi.vertical_gap   = [-5.00  0.69 9.15 9.40];
cfg.insilico.roi.horizontal_gap = [ 5.73  6.02 2.80 8.47];
cfg.insilico.gap_threshold      = 0.05; % fraction of the target maximum

%% OPULM / PALA in vivo rat brain (Zenodo record 7883227)
% InVivoRatBrain/Setup.m, Beamforming.m and Main.m
cfg.invivo.rf_path    = fullfile(cfg.data_path, 'RF');        % RF_001.hdf5 ...
cfg.invivo.param_file = fullfile(cfg.data_path, 'param.mat');
cfg.invivo.chunks     = 1:250;  % 250 chunks of 800 frames; missing files are skipped
cfg.invivo.upscale    = 1;      % the PALA rat-brain scan is already lambda/2
cfg.invivo.framerate  = 1000;

% Clutter filter on the channel data, before beamforming: SVD filter and
% then a second order Butterworth bandpass along slow time.
cfg.invivo.svd_cutoff = 5;          % keep singular vectors 5:end (removes the first 4)
cfg.invivo.bandpass   = [50 250];   % [Hz], empty to skip
cfg.invivo.bandpass_order = 2;

% F# 1.5, as the thesis and the manuscript say. The same value is used on
% transmit, as in Beamforming.m.
% CHECK: Beamforming.m as committed has F# 0.8 on receive and transmit.
cfg.invivo.beamforming.f_number          = invivo_f_number;
cfg.invivo.beamforming.window            = uff.window.hamming;
cfg.invivo.beamforming.transmit_window   = uff.window.flat;
cfg.invivo.beamforming.transmit_f_number = invivo_f_number;

tag = ['invivo_F' strrep(num2str(invivo_f_number), '.', 'p')];
cfg.invivo.results_path = fullfile(cfg.results_path, tag);
cfg.invivo.figure_path  = fullfile(cfg.figure_path, tag);

cfg.invivo.resolution        = 10;  % ULM pixels per B-mode pixel: lambda/20 (4.928 um)
cfg.invivo.numberOfParticles = 350; % Main.m

% Parameter sets. process_invivo runs all of them, figures_invivo compares
% any DAS image with any CF image.
%   generic  the same for both beamformers (Setup.m; fwhm and linking
%            distance as in the manuscript table).
%   tuned    the per-beamformer values tuned on the simulation in the
%            thesis (Main.m). Its DAS image is the histogram-matching
%            reference of the image indices.
%   swapped  the tuned values with the beamformers swapped, so that each
%            tuned set is available for both beamformers.
cfg.invivo.ulm.generic.das = struct('fwhm', [5 5], 'NLocalMax', 7, 'max_linking_distance', 2);
cfg.invivo.ulm.generic.cf  = struct('fwhm', [5 5], 'NLocalMax', 7, 'max_linking_distance', 2);
cfg.invivo.ulm.tuned.das   = struct('fwhm', [5 5], 'NLocalMax', 4, 'max_linking_distance', 3);
cfg.invivo.ulm.tuned.cf    = struct('fwhm', [3 3], 'NLocalMax', 2, 'max_linking_distance', 3);
cfg.invivo.ulm.swapped.das = cfg.invivo.ulm.tuned.cf;
cfg.invivo.ulm.swapped.cf  = cfg.invivo.ulm.tuned.das;

% Comparisons made by figures_invivo: name, parameter set of the DAS image,
% parameter set of the CF image.
cfg.invivo.comparisons = [ ...
    "generic" "generic" "generic"    % fwhm [5 5], NLocalMax 7, linking 2 for both
    "small"   "swapped" "tuned"      % fwhm [3 3], NLocalMax 2, linking 3 for both
    "large"   "tuned"   "swapped"    % fwhm [5 5], NLocalMax 4, linking 3 for both
    "tuned"   "tuned"   "tuned"];    % each beamformer with the values tuned for it

% Regions of interest, [x_first x_last z_first z_last] in ULM pixels
% (view11, view12 and view13 of Analysis/img_compare.jl)
cfg.invivo.roi.b = [1003 1477 1294 1627]; % deep central
cfg.invivo.roi.c = [1465 1927  784 1116]; % mid-field
cfg.invivo.roi.d = [ 589 1239   63  520]; % superficial cortex

% Heuristic image indices (Analysis/metrics.jl)
cfg.metrics.window = 3;    % local standard deviation window [ULM pixels]
cfg.metrics.bins   = 256;  % histogram bins of the histogram matching

%% Parameter and noise study on the in silico flow
% process_insilico_variants.m and figures_insilico_variants.m
cfg.insilico.variants.results_path = fullfile(cfg.results_path, 'sim_variants');
% Parameter sets, each run with both beamformers
cfg.insilico.variants.sets.small   = cfg.insilico.ulm.das;        % fwhm [3 3], NLocalMax 2, linking 3
cfg.insilico.variants.sets.large   = cfg.insilico.ulm_thesis_das; % fwhm [5 5], NLocalMax 4, linking 3
cfg.insilico.variants.sets.generic = cfg.invivo.ulm.generic.das;  % fwhm [5 5], NLocalMax 7, linking 2
% Conditions: receive F-number, SNR of the channel data [dB] (Inf: no noise),
% kind of noise and noise seed. The noise is "white" (the thesis), "echo"
% (the spectrum of the echoes) or "receive" (the receiver response only), see
% insilico_echo_spectrum. Seed k uses rng(chunk + 100*(k - 1)), so seed 1 is
% the noise of process_insilico.
c = @(f_number, snr_db, noise, seed) struct('f_number', f_number, 'snr_db', snr_db, 'noise', noise, 'seed', seed);
cfg.insilico.variants.conditions = [ ...
    c(0.8, 10, "white", 1), c(1.5, 10, "white", 1), ...                        % F-number
    c(0.8, 0, "white", 1), c(0.8, -10, "white", 1), c(0.8, -20, "white", 1), ... % noise level
    c(0.8, Inf, "white", 1), ...                                               % no noise
    c(0.8, 10, "echo", 1), c(0.8, 0, "echo", 1), c(0.8, -10, "echo", 1), c(0.8, -20, "echo", 1), ...
    c(0.8, 10, "receive", 1), c(0.8, 0, "receive", 1), c(0.8, -10, "receive", 1), c(0.8, -20, "receive", 1), ...
    arrayfun(@(k) c(0.8, 10, "white", k), 2:5), arrayfun(@(k) c(0.8, -20, "white", k), 2:5)]; % noise seeds
% Comparisons: name, parameter set of the DAS image, parameter set of the CF image
cfg.insilico.variants.pairings = [ ...
    "small"   "small"   "small"
    "large"   "large"   "large"
    "generic" "generic" "generic"
    "tuned"   "large"   "small"];    % each beamformer with the values tuned for it in the thesis

%% Display
cfg.display.gamma = 1/3;   % power compression of ULM density images (as PALA)

if ~exist(cfg.results_path, 'dir'), mkdir(cfg.results_path); end
if ~exist(cfg.figure_path, 'dir'),  mkdir(cfg.figure_path);  end
if ~exist(cfg.invivo.results_path, 'dir'), mkdir(cfg.invivo.results_path); end
end
