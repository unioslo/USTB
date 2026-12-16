%% Localization window against NLocalMax on the OPULM in silico flow
%
% Runs DAS and CF with every combination of the localization window
% (|fwhm| 3, 5 and 7 pixels) and NLocalMax (2 to 5) at linking distance 3,
% on a few chunks and at two receive F-numbers. The two "scan 1" settings
% of the thesis (fwhm 3, NLocalMax 4 and 5, linking distance 2) are run as
% well. Precision, sensitivity and Jaccard index of every run go to one text
% file per chunk and F-number in cfg.results_path/localization_grid, with the
% columns
%
%   F-number  chunk  fwhm  NLocalMax  linking  beamformer  P  S  J
%
% and jobs that already have a file are skipped. The mean Jaccard index over
% the chunks is plotted against NLocalMax in
% opulm_flow/parameters/grid_window_nlocalmax.pdf.
%
% Set |jobs| ([chunk, F-number] per row) for other chunks or F-numbers and
% |workers| to run jobs in parallel (Parallel Computing Toolbox).

addpath(fileparts(mfilename('fullpath')));
cfg = ulm_paper_config();
if ~exist('jobs', 'var'),    jobs = [1 0.8; 6 0.8; 15 0.8; 1 1.5; 6 1.5; 15 1.5]; end
if ~exist('workers', 'var'), workers = 0; end
if workers > 0 && isempty(gcp('nocreate')), parpool(workers); end
grid_path = fullfile(cfg.results_path, 'localization_grid');
if ~exist(grid_path, 'dir'), mkdir(grid_path); end

parfor (j = 1:size(jobs, 1), workers)
    grid_job(cfg, jobs(j, 1), jobs(j, 2), grid_path);
end

%% Figure
files = dir(fullfile(grid_path, 'grid_F*_chunk*.txt'));
T = table();
for i = 1:numel(files)
    T = [T; readtable(fullfile(files(i).folder, files(i).name), 'ReadVariableNames', false, 'Delimiter', ' ')]; %#ok<AGROW>
end
T.Properties.VariableNames = {'F', 'chunk', 'fwhm', 'nlm', 'link', 'bf', 'P', 'S', 'J'};
T = T(T.link == 3, :);

set(groot, 'defaultAxesToolbarVisible', 'off');
fig = figure('Color', 'w', 'Position', [50 50 1100 420]);
tiledlayout(1, 2, 'TileSpacing', 'compact', 'Padding', 'compact');
colors = [0.00 0.45 0.74; 0.85 0.33 0.10; 0.47 0.67 0.19];
windows = unique(T.fwhm).'; f_numbers = unique(T.F).';
for f = 1:numel(f_numbers)
    nexttile; hold on; grid on; box on
    for w = 1:numel(windows)
        for name = ["cf", "das"]
            sel = T.F == f_numbers(f) & T.fwhm == windows(w) & string(T.bf) == name;
            G = groupsummary(T(sel, :), 'nlm', 'mean', 'J');
            if name == "cf", style = '-o'; else, style = '--s'; end
            plot(G.nlm, G.mean_J, style, 'Color', colors(w, :), 'LineWidth', 1.8, 'MarkerFaceColor', colors(w, :), ...
                'DisplayName', sprintf('%s, window %d', upper(name), windows(w)));
        end
    end
    xlabel('NLocalMax'); ylabel('Jaccard index [%]'); xticks(2:5); ylim([0 100]); xlim([1.8 5.2]);
    title(sprintf('F/%.1f', f_numbers(f))); set(gca, 'FontSize', 12);
    if f == numel(f_numbers), legend('Location', 'southeast', 'FontSize', 10); end
end
out_path = fullfile(cfg.figure_path, 'opulm_flow', 'parameters');
if ~exist(out_path, 'dir'), mkdir(out_path); end
exportgraphics(fig, fullfile(out_path, 'grid_window_nlocalmax.pdf'));
exportgraphics(fig, fullfile(out_path, 'grid_window_nlocalmax.png'), 'Resolution', 110);

%% Local functions
function grid_job(cfg, chunk_i, f_number, grid_path)
result_file = fullfile(grid_path, sprintf('grid_F%s_chunk%02d.txt', strrep(num2str(f_number), '.', 'p'), chunk_i));
if exist(result_file, 'file'), return, end
cfg.insilico.beamforming.f_number = f_number;
[channel_data, scan_native, ground_truth] = insilico_load_chunk(cfg, chunk_i);
rng(chunk_i, 'twister'); % same noise seed as in process_insilico
channel_data.data = add_white_noise(channel_data.data, cfg.insilico.snr_db, cfg.insilico.noise_block);
scan = tools.scan_integer_upscale(scan_native, cfg.insilico.upscale);
[b_data.das, b_data.cf] = beamform_das_cf(channel_data, scan, cfg.insilico.beamforming, cfg.frames_per_batch);

% [fwhm, NLocalMax, linking distance]
combos = [repelem([3 5 7].', 4), repmat((2:5).', 3, 1), 3*ones(12, 1); 3 4 2; 3 5 2];
text_lines = strings(0);
for c = 1:size(combos, 1)
    for name = ["das", "cf"]
        prm = struct('fwhm', combos(c, [1 1]), 'NLocalMax', combos(c, 2), 'max_linking_distance', combos(c, 3), ...
            'numberOfParticles', cfg.insilico.numberOfParticles, 'resolution', cfg.insilico.resolution);
        metrics = [NaN 0 0]; % no tracks: nothing found
        try
            [tracks, ~, u] = run_ulm(b_data.(name), scan, channel_data.lambda, cfg.insilico.framerate, cfg.ulm, prm);
            t = sum(u.pairing(cell2mat(tracks), ground_truth), 1); tp = t(3); fn = t(4); fp = t(5);
            metrics = 100*[tp/(tp + fp), tp/(tp + fn), tp/(tp + fn + fp)];
        catch err
            fprintf('Chunk %d, F# %.1f, combination %d, %s: %s\n', chunk_i, f_number, c, name, err.message);
        end
        text_lines(end+1) = sprintf('%.1f %d %d %d %d %s %.1f %.1f %.1f', f_number, chunk_i, combos(c, :), name, metrics); %#ok<AGROW>
    end
end
writelines(text_lines, result_file);
fprintf('Chunk %d, F# %.1f: done.\n', chunk_i, f_number);
end
