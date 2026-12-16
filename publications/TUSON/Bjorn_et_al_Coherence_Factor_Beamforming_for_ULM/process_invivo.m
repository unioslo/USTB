%% DAS and CF beamforming + ULM on the OPULM in vivo rat-brain data
%
% Processes the 800-frame chunks of the PALA rat-brain RF data. For every
% chunk:
%
% # the channel data is clutter filtered before beamforming, with the SVD
%   filter and a Butterworth bandpass along slow time, so that the
%   coherence factor is estimated on bubble signal,
% # the data is beamformed at lambda/2 with DAS and with the coherence factor,
% # bubbles are localized and tracked with each parameter set of
%   cfg.invivo.ulm ("generic": the same for both beamformers, "tuned": the
%   per-beamformer values of the simulation).
%
% One result file per chunk is written to cfg.invivo.results_path. Chunks whose
% result file has every parameter set are skipped, and a parameter set that
% is missing from a result file is added to it, so the script can be stopped
% and restarted. Chunks whose RF file is not on disk are skipped with a message.
% figures_invivo.m turns the result files into the figures.
%
% Set the variable |chunks| before running to process a subset, for example
% |chunks = 1:5; process_invivo|. Set |workers| to process several chunks
% at a time (Parallel Computing Toolbox), for example |workers = 6|. Every
% worker holds one chunk in memory, about 30 GB at its peak.

addpath(fileparts(mfilename('fullpath')));
cfg = ulm_paper_config();
if exist('f_number', 'var'), cfg = ulm_paper_config(f_number); end % another in vivo F-number
if ~exist('chunks', 'var'),  chunks = cfg.invivo.chunks; end
if ~exist('workers', 'var'), workers = 0; end

if workers > 0
    if isempty(gcp('nocreate')), parpool(workers); end
    parfor i = 1:numel(chunks)
        process_invivo_chunk(cfg, chunks(i));
    end
else
    for chunk_i = chunks
        process_invivo_chunk(cfg, chunk_i);
    end
end

function process_invivo_chunk(cfg, chunk_i)
result_file = fullfile(cfg.invivo.results_path, sprintf('invivo_chunk_%03d.mat', chunk_i));
sets = string(fieldnames(cfg.invivo.ulm)).';
if exist(result_file, 'file')
    sets = setdiff(sets, string(who('-file', result_file)).', 'stable');
    if isempty(sets)
        fprintf('In vivo chunk %d: already processed, skipping.\n', chunk_i);
        return
    end
end
if ~exist(fullfile(cfg.invivo.rf_path, sprintf('RF_%03d.hdf5', chunk_i)), 'file')
    fprintf('In vivo chunk %d: RF file not found, skipping.\n', chunk_i);
    return
end
t_chunk = tic;
[channel_data, scan] = invivo_load_chunk(cfg, chunk_i);
scan = tools.scan_integer_upscale(scan, cfg.invivo.upscale);

% Clutter filter on the channel data
svd_filter = preprocess.svd_filter();
svd_filter.input  = channel_data;
svd_filter.cutoff = cfg.invivo.svd_cutoff;
channel_data = svd_filter.go();
if ~isempty(cfg.invivo.bandpass)
    % Signal Processing Toolbox
    [b, a] = butter(cfg.invivo.bandpass_order, ...
        cfg.invivo.bandpass/(cfg.invivo.framerate/2), 'bandpass');
    channel_data.data = filter(b, a, channel_data.data, [], 4);
end

[b_data.das, b_data.cf] = beamform_das_cf(channel_data, scan, ...
    cfg.invivo.beamforming, cfg.frames_per_batch);

if exist(result_file, 'file')
    result = load(result_file); % add the missing parameter sets
else
    result = struct('chunk', chunk_i, 'lambda', channel_data.lambda, ...
        'scan_x_axis', scan.x_axis, 'scan_z_axis', scan.z_axis);
end
to_single = @(c) cellfun(@single, c, 'UniformOutput', false);
for set_name = sets
    for name = ["das", "cf"]
        prm = cfg.invivo.ulm.(set_name).(name);
        prm.numberOfParticles = cfg.invivo.numberOfParticles;
        prm.resolution        = cfg.invivo.resolution;
        [tracks, tracks_interp] = run_ulm(b_data.(name), scan, ...
            channel_data.lambda, cfg.invivo.framerate, cfg.ulm, prm);
        result.(set_name).(name) = struct('tracks', {to_single(tracks)}, ...
            'tracks_interp', {to_single(tracks_interp)}, 'parameters', prm);
    end
end
% Write to a temporary file first, so that a stopped run leaves no
% half-written result file.
temporary_file = fullfile(cfg.invivo.results_path, sprintf('tmp_invivo_chunk_%03d.mat', chunk_i));
save(temporary_file, '-struct', 'result', '-v7.3');
movefile(temporary_file, result_file, 'f');
n_loc = @(s) sum(cellfun(@(t) size(t, 1), s.tracks));
fprintf('In vivo chunk %d: done in %.0f s. Localizations on tracks (%s): DAS %d, CF %d\n', ...
    chunk_i, toc(t_chunk), sets(1), n_loc(result.(sets(1)).das), n_loc(result.(sets(1)).cf));
end
