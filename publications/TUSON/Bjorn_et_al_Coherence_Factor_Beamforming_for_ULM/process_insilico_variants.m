%% ULM parameter sets, F-numbers and noise levels on the OPULM in silico flow
%
% Runs DAS and CF with every parameter set of cfg.insilico.variants.sets,
% the same set for both beamformers, for every condition (receive F-number
% and SNR of the channel data) of cfg.insilico.variants.conditions. For
% every chunk the ULM density image and the summed pairing statistics
% [N_true, N_localized, TP, FN, FP] of each set and beamformer are stored.
% The noise realization of a chunk is seeded as in process_insilico.m.
%
% One result file per chunk is written to
% cfg.insilico.variants.results_path/<condition>, and chunks that already
% have one are skipped. figures_insilico_variants.m turns the result files
% into figures and tables.
%
% Set |chunks| to process a subset, |workers| to process chunks in parallel
% (Parallel Computing Toolbox) and |conditions| ([F-number, SNR in dB] per
% row) for other conditions than the ones in the config.

addpath(fileparts(mfilename('fullpath')));
cfg = ulm_paper_config();
if ~exist('chunks', 'var'),     chunks = cfg.insilico.chunks; end
if ~exist('workers', 'var'),    workers = 0; end
if ~exist('conditions', 'var'), conditions = cfg.insilico.variants.conditions; end
if workers > 0 && isempty(gcp('nocreate')), parpool(workers); end

for c = 1:size(conditions, 1)
    cfg_c = cfg;
    cfg_c.insilico.beamforming.f_number = conditions(c, 1);
    cfg_c.insilico.snr_db               = conditions(c, 2);
    tag = insilico_variant_tag(conditions(c, 1), conditions(c, 2));
    out_path = fullfile(cfg.insilico.variants.results_path, tag);
    if ~exist(out_path, 'dir'), mkdir(out_path); end
    parfor (i = 1:numel(chunks), workers)
        variant_chunk(cfg_c, chunks(i), out_path);
    end
    fprintf('Condition %s: done.\n', tag);
end

function variant_chunk(cfg, chunk_i, out_path)
result_file = fullfile(out_path, sprintf('chunk_%02d.mat', chunk_i));
if exist(result_file, 'file'), return, end
t_chunk = tic;
[channel_data, scan_native, ground_truth] = insilico_load_chunk(cfg, chunk_i);
rng(chunk_i, 'twister'); % same noise seed as in process_insilico
channel_data.data = add_white_noise(channel_data.data, cfg.insilico.snr_db, cfg.insilico.noise_block);
scan = tools.scan_integer_upscale(scan_native, cfg.insilico.upscale);
[b_data.das, b_data.cf] = beamform_das_cf(channel_data, scan, ...
    cfg.insilico.beamforming, cfg.frames_per_batch);

sets = cfg.insilico.variants.sets;
r = struct('chunk', chunk_i, 'lambda', channel_data.lambda, ...
    'scan_x_axis', scan.x_axis, 'scan_z_axis', scan.z_axis);
for set_name = string(fieldnames(sets)).'
    for name = ["das", "cf"]
        prm = sets.(set_name);
        prm.numberOfParticles = cfg.insilico.numberOfParticles;
        prm.resolution        = cfg.insilico.resolution;
        try
            [tracks, tracks_interp, u] = run_ulm(b_data.(name), scan, ...
                channel_data.lambda, cfg.insilico.framerate, cfg.ulm, prm);
            stats = sum(u.pairing(cell2mat(tracks), ground_truth), 1);
            [img, r.x_axis, r.z_axis] = ulm_density_image(tracks_interp, scan, cfg.insilico.resolution);
            r.(set_name).(name) = struct('img', single(img), 'stats', stats);
        catch err % for example no tracks at all at a high noise level
            fprintf('Chunk %d, %s, %s failed: %s\n', chunk_i, set_name, name, err.message);
            r.(set_name).(name) = struct('img', [], 'stats', nan(1, 5));
        end
    end
end
r.sets = sets;
temporary_file = [result_file '.tmp.mat']; % so that a stopped run leaves no half-written file
save(temporary_file, '-struct', 'r');
movefile(temporary_file, result_file, 'f');
fprintf('Chunk %d: done in %.0f s.\n', chunk_i, toc(t_chunk));
end
