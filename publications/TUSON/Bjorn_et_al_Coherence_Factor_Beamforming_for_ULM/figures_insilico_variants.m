%% Figures and tables of the parameter and noise study on the in silico flow
%
% Reads the result files written by process_insilico_variants.m and
% produces, in cfg.figure_path/opulm_flow/variants,
%
%   <condition>_<comparison>/full.png         DAS | CF, whole image
%   <condition>_<comparison>/horseshoe.png, flow.png, cross.png   the regions
%   <condition>_<comparison>/gap_axial.png, gap_lateral.png       canal separation
%   <condition>_<comparison>/counts.png       TP, FN and FP
%   <condition>_<comparison>/jaccard.png      Jaccard index per chunk
%   variants_table.txt    precision, sensitivity and Jaccard index of all
%                         conditions, sets and comparisons
%   variants_stats.json   [N_true, N_localized, TP, FN, FP] per chunk
%   noise_metrics.pdf     the three metrics against the SNR of the channel data
%
% for every condition (F-number and SNR) of cfg.insilico.variants.conditions
% that has results, and every comparison of cfg.insilico.variants.pairings,
% which pairs a DAS image and a CF image by their ULM parameter set. The
% figures are drawn as in figures_insilico.m.

addpath(fileparts(mfilename('fullpath')));
cfg = ulm_paper_config();
set(groot, 'defaultAxesToolbarVisible', 'off');
v = cfg.insilico.variants;
out_root = fullfile(cfg.figure_path, 'opulm_flow', 'variants');
if ~exist(out_root, 'dir'), mkdir(out_root); end

names     = ["das", "cf"];
set_names = string(fieldnames(v.sets)).';
colors    = struct('das', [0.65 0.65 0.65], 'cf', [0.29 0.55 0.76], 'target', [0.93 0.69 0.13]);
show      = @(img) img.^cfg.display.gamma;
set_text  = struct();
for s = set_names
    set_text.(s) = sprintf('[%d %d], %d, %d', v.sets.(s).fwhm, v.sets.(s).NLocalMax, v.sets.(s).max_linking_distance);
end
percent = @(s) 100*[s(:,3)./(s(:,3) + s(:,5)), s(:,3)./(s(:,3) + s(:,4)), s(:,3)./(s(:,3) + s(:,4) + s(:,5))]; % P, S, J
resolution_dpi = 110;

fid = fopen(fullfile(out_root, 'variants_table.txt'), 'w');
report(fid, 'OPULM in silico flow. Mean +- standard deviation over the chunks [%%].\n');
report(fid, 'Parameter sets are written as fwhm, NLocalMax, linking distance.\n');
all_stats = struct(); summary = struct();

for c = 1:size(v.conditions, 1)
    f_number = v.conditions(c, 1); snr_db = v.conditions(c, 2);
    tag = insilico_variant_tag(f_number, snr_db);
    files = dir(fullfile(v.results_path, tag, 'chunk_*.mat'));
    if isempty(files), fprintf('No results for %s, skipping.\n', tag); continue, end
    n_chunks = numel(files);

    %% Load: summed density images and statistics per chunk
    for s = set_names, for name = names, acc.(s).(name) = 0; st.(s).(name) = nan(n_chunks, 5); end, end
    for i = 1:n_chunks
        r = load(fullfile(files(i).folder, files(i).name));
        for s = set_names
            for name = names
                if ~isempty(r.(s).(name).img), acc.(s).(name) = acc.(s).(name) + double(r.(s).(name).img); end
                st.(s).(name)(i, :) = r.(s).(name).stats;
            end
        end
    end
    lambda = r.lambda; x_axis = r.x_axis; z_axis = r.z_axis;
    pixel = z_axis(2) - z_axis(1); x_mm = x_axis*1e3; z_mm = z_axis*1e3;
    all_stats.(tag) = st;

    %% Ground truth on the same grid (as in figures_insilico)
    if ~exist('target', 'var')
        scan = uff.linear_scan('x_axis', r.scan_x_axis, 'z_axis', r.scan_z_axis);
        T = load(fullfile(cfg.insilico.pala_path, 'PALA_InSilicoFlow_v3_pos_Tracks_dt.mat'), 'Tracks_dt');
        target_tracks = {};
        for i = 1:numel(T.Tracks_dt)
            t = T.Tracks_dt{i};
            if size(t, 1) < 2, continue, end
            step = max(vecnorm(diff(t(:, [3 1])), 2, 2))*lambda/pixel;
            k = 1:1/ceil(2*step + 1):size(t, 1);
            target_tracks{end+1, 1} = interp1(1:size(t, 1), t(:, [3 1])*lambda, k); %#ok<SAGROW>
        end
        target = ulm_density_image(target_tracks, scan, cfg.insilico.resolution);
    end
    roi = cfg.insilico.roi;

    %% Table: every set with both beamformers
    report(fid, '\nF# %.1f, SNR %d dB, %d chunks (%s)\n', f_number, snr_db, n_chunks, tag);
    report(fid, '%-22s %-4s %14s %14s %14s %8s %8s %8s\n', 'Set', '', 'Precision', 'Sensitivity', 'Jaccard', 'TP', 'FN', 'FP');
    for s = set_names
        for name = names
            m = percent(st.(s).(name)); total = sum(st.(s).(name), 1, 'omitnan');
            mu = mean(m, 1, 'omitnan'); sd = std(m, 0, 1, 'omitnan');
            summary.(tag).(s).(name) = struct('mean', mu, 'std', sd);
            report(fid, '%-22s %-4s %8.1f +- %3.1f %8.1f +- %3.1f %8.1f +- %3.1f %8d %8d %8d\n', ...
                sprintf('%s (%s)', s, set_text.(s)), upper(name), mu(1), sd(1), mu(2), sd(2), mu(3), sd(3), total(3:5));
        end
    end
    for p = 1:size(v.pairings, 1)
        j_das = percent(st.(v.pairings(p, 2)).das); j_cf = percent(st.(v.pairings(p, 3)).cf);
        difference = j_cf(:, 3) - j_das(:, 3);
        report(fid, '%-8s CF (%s) - DAS (%s) Jaccard: %5.1f +- %.1f, CF higher in %d of %d chunks\n', v.pairings(p, 1), ...
            set_text.(v.pairings(p, 3)), set_text.(v.pairings(p, 2)), mean(difference, 'omitnan'), std(difference, 'omitnan'), ...
            nnz(difference > 0), n_chunks);
    end

    %% Figures of every comparison
    for p = 1:size(v.pairings, 1)
        out_path = fullfile(out_root, tag + "_" + v.pairings(p, 1));
        if ~exist(out_path, 'dir'), mkdir(out_path); end
        set_das = v.pairings(p, 2); set_cf = v.pairings(p, 3);
        im = struct('das', acc.(set_das).das, 'cf', acc.(set_cf).cf, 'target', target);
        stats = struct('das', st.(set_das).das, 'cf', st.(set_cf).cf);
        label = struct('das', ['DAS  ' set_text.(set_das)], 'cf', ['CF  ' set_text.(set_cf)], 'target', 'Target');

        % Whole image and the three regions
        for region = ["full", "horseshoe", "flow", "cross"]
            if region == "full"
                ix = true(size(x_mm)); iz = true(size(z_mm)); position = [50 50 1500 620];
            else
                b = roi.(region); ix = x_mm >= b(1) & x_mm <= b(2); iz = z_mm >= b(3) & z_mm <= b(4); position = [50 50 1200 560];
            end
            fig = figure('Color', 'w', 'Position', position, 'Visible', 'off');
            tl = tiledlayout(1, 2, 'TileSpacing', 'tight', 'Padding', 'tight');
            c_max = max([max(im.das(iz, ix), [], 'all'), max(im.cf(iz, ix), [], 'all')]);
            for name = names
                nexttile(tl);
                imagesc(x_mm(ix), z_mm(iz), show(im.(name)(iz, ix)), [0 show(c_max)]);
                axis image off; colormap(hot);
                text(0.02, 0.96, label.(name), 'Units', 'normalized', 'Color', 'w', 'FontSize', 14);
            end
            exportgraphics(fig, fullfile(out_path, region + ".png"), 'Resolution', resolution_dpi); close(fig);
        end

        % Canal separation, axial and lateral
        threshold = cfg.insilico.gap_threshold*max(im.target(:));
        gap_rois = ["vertical_gap", "horizontal_gap"]; gap_files = ["gap_axial.png", "gap_lateral.png"];
        marker = struct('target', '^', 'das', 'o', 'cf', 's');
        for g = 1:2
            b = roi.(gap_rois(g));
            ix = x_mm >= b(1) & x_mm <= b(2); iz = z_mm >= b(3) & z_mm <= b(4);
            for name = [names "target"]
                crop.(name) = im.(name)(iz, ix);
                if gap_rois(g) == "horizontal_gap", crop.(name) = crop.(name).'; end
                gap.(name) = canal_gap(crop.(name) >= threshold)*pixel/lambda;
            end
            position = 1:numel(gap.target); valid = gap.target > 0;
            simulated = polyval(polyfit(position(valid), gap.target(valid), 1), position);
            keep = simulated >= 0;
            [simulated, order] = sort(simulated(keep));
            fig = figure('Color', 'w', 'Position', [50 50 1200 640], 'Visible', 'off');
            tl = tiledlayout(3, 3, 'TileSpacing', 'compact', 'Padding', 'compact');
            nexttile(tl, [2 3]); hold on; grid on; box on
            for name = ["target", names]
                y = gap.(name)(keep); y = y(order);
                plot(simulated, y, ['-' marker.(name)], 'Color', colors.(name), 'LineWidth', 1.5, 'MarkerFaceColor', colors.(name), ...
                    'MarkerIndices', 1:round(numel(y)/16):numel(y), 'DisplayName', label.(name));
            end
            xlim([0 simulated(end)]); ylim([0 max(simulated(end), 1)*1.1]);
            xlabel('Simulated canal to canal distance [\lambda]'); ylabel('Measured canal to canal distance [\lambda]');
            legend('Location', 'northwest'); set(gca, 'FontSize', 12);
            for name = ["target", names]
                nexttile(tl); imagesc(show(crop.(name)), [0 show(max(crop.target(:)))]);
                axis off; colormap(hot); title(label.(name));
            end
            exportgraphics(fig, fullfile(out_path, gap_files(g)), 'Resolution', resolution_dpi); close(fig);
        end

        % TP, FN and FP
        total = structfun(@(s) sum(s, 1, 'omitnan'), stats, 'UniformOutput', false);
        fig = figure('Color', 'w', 'Position', [50 50 1200 300], 'Visible', 'off'); hold on
        shade = [0.75 0.5 0];
        for i = 1:2
            color = colors.(names(i));
            tp = total.(names(i))(3); fn = total.(names(i))(4); fp = total.(names(i))(5);
            edges = [-(fn + fp), -fn, 0, tp];
            for k = 1:3
                patch(edges([k k+1 k+1 k]), i + [-0.4 -0.4 0.4 0.4], color + (1 - color)*shade(k), 'EdgeColor', 'k');
                text(mean(edges(k:k+1)), i, sprintf('%.0fk', (edges(k+1) - edges(k))/1e3), 'HorizontalAlignment', 'center', 'FontSize', 12);
            end
        end
        n_true = total.das(1);
        xline(n_true, '--', 'Max', 'Color', [0.5 0.5 0.5], 'LabelOrientation', 'horizontal'); xline(0, 'k');
        set(gca, 'YTick', 1:2, 'YTickLabel', {'DAS', 'CF'}, 'FontSize', 12, 'XGrid', 'on');
        xlim([-1.05 1.05]*n_true); ylim([0.4 2.6]);
        xticklabels(compose('%gk', xticks/1e3));
        xlabel('False (FP, FN)   |   True (TP)');
        exportgraphics(fig, fullfile(out_path, 'counts.png'), 'Resolution', resolution_dpi); close(fig);

        % Jaccard index per chunk
        fig = figure('Color', 'w', 'Position', [50 50 1200 330], 'Visible', 'off'); hold on; grid on; box on
        for name = names
            m = percent(stats.(name));
            plot(1:n_chunks, m(:, 3), '-o', 'Color', colors.(name), 'MarkerFaceColor', colors.(name), 'LineWidth', 1.5, ...
                'DisplayName', sprintf('%s: %.1f \\pm %.1f %%', label.(name), mean(m(:, 3), 'omitnan'), std(m(:, 3), 'omitnan')));
        end
        xlabel('Chunk'); ylabel('Jaccard index [%]'); xlim([0.5 n_chunks + 0.5]); ylim([0 100]);
        legend('Location', 'southoutside', 'Orientation', 'horizontal'); set(gca, 'FontSize', 12, 'XTick', 1:n_chunks);
        exportgraphics(fig, fullfile(out_path, 'jaccard.png'), 'Resolution', resolution_dpi); close(fig);
    end
    fprintf('Figures of %s done (%d chunks).\n', tag, n_chunks);
end
fclose(fid);
fid = fopen(fullfile(out_root, 'variants_stats.json'), 'w'); fwrite(fid, jsonencode(all_stats)); fclose(fid);

%% Precision, sensitivity and Jaccard index against the noise level
% The conditions at the F-number of the paper, cfg.insilico.beamforming.f_number
sel = find(v.conditions(:, 1) == cfg.insilico.beamforming.f_number);
tags = arrayfun(@(i) string(insilico_variant_tag(v.conditions(i, 1), v.conditions(i, 2))), sel).';
has_results = isfield(summary, tags);
snr = v.conditions(sel(has_results), 2).'; tags = tags(has_results);
if numel(snr) > 1
    set_colors = [0.12 0.37 0.66; 0.80 0.33 0.12; 0.25 0.55 0.25];
    metric_names = {'Precision', 'Sensitivity', 'Jaccard index'};
    fig = figure('Color', 'w', 'Position', [50 50 1400 430], 'Visible', 'off');
    tl = tiledlayout(1, 3, 'TileSpacing', 'compact', 'Padding', 'compact');
    for m = 1:3
        nexttile(tl); hold on; grid on; box on
        for s = 1:numel(set_names)
            for name = names
                mu = arrayfun(@(t) summary.(t).(set_names(s)).(name).mean(m), tags);
                sd = arrayfun(@(t) summary.(t).(set_names(s)).(name).std(m), tags);
                if name == "cf", style = '-s'; else, style = '--o'; end
                errorbar(snr, mu, sd, style, 'Color', set_colors(s, :), 'MarkerFaceColor', set_colors(s, :), 'LineWidth', 1.6, ...
                    'CapSize', 4, 'DisplayName', sprintf('%s, %s', upper(name), set_text.(set_names(s))));
            end
        end
        set(gca, 'XDir', 'reverse', 'XTick', sort(snr), 'FontSize', 12); % noise increases to the right
        xlim([min(snr) - 3, max(snr) + 3]); ylim([0 100]);
        xlabel('SNR of the channel data [dB]'); ylabel([metric_names{m} ' [%]']); title(metric_names{m});
        if m == 1, legend('Location', 'southwest', 'FontSize', 10); end
    end
    exportgraphics(fig, fullfile(out_root, 'noise_metrics.png'), 'Resolution', 150);
    exportgraphics(fig, fullfile(out_root, 'noise_metrics.pdf')); close(fig);
end

%% Local functions
function gap = canal_gap(mask)
% Widest run of pixels below the threshold between the two canals, per column.
gap = zeros(1, size(mask, 2));
for i = 1:size(mask, 2)
    first = find(mask(:, i), 1, 'first'); last = find(mask(:, i), 1, 'last');
    if isempty(first), gap(i) = NaN; continue, end
    below = ~mask(first:last, i).'; edges = diff([0 below 0]);
    runs = find(edges == -1) - find(edges == 1);
    if ~isempty(runs), gap(i) = max(runs); end
end
end

function report(fid, varargin)
% Print to the command window and to the text file.
fprintf(varargin{:});
fprintf(fid, varargin{:});
end
