%% Figures and tables of the noise study on the in silico flow
%
% Reads variants_stats.json, written by figures_insilico_variants.m, and the
% echo spectrum of insilico_echo_spectrum.m, and produces, in
% cfg.figure_path/opulm_flow/variants,
%
%   noise_spectrum.pdf   spectrum of the echoes and of the three kinds of noise
%   noise_metrics.pdf    precision, sensitivity and Jaccard index against the
%                        SNR, white noise and no noise
%   noise_colour.pdf     Jaccard index against the in-band SNR for white noise,
%                        noise with the echo spectrum and noise through the
%                        receiver only
%   noise_seeds.pdf      Jaccard index per chunk for every noise seed
%   noise_table.txt      the numbers of all noise conditions
%   noise_seeds.txt      spread over the noise seeds against the spread over
%                        the chunks
%
% All conditions are at the F-number of the paper, cfg.insilico.beamforming.
% The in-band SNR is the ratio of the signal power to the noise power inside
% the -6 dB band of the echoes.

addpath(fileparts(mfilename('fullpath')));
cfg = ulm_paper_config();
set(groot, 'defaultAxesToolbarVisible', 'off');
v = cfg.insilico.variants;
out_root = fullfile(cfg.figure_path, 'opulm_flow', 'variants');
J = jsondecode(fileread(fullfile(out_root, 'variants_stats.json')));
spectrum = insilico_echo_spectrum(cfg);

set_names = string(fieldnames(v.sets)).';
names     = ["das", "cf"];
kinds     = ["white", "echo", "receive"];
set_text  = struct();
for s = set_names
    set_text.(s) = sprintf('[%d %d], %d, %d', v.sets.(s).fwhm, v.sets.(s).NLocalMax, v.sets.(s).max_linking_distance);
end
percent = @(s) 100*[s(:,3)./(s(:,3) + s(:,5)), s(:,3)./(s(:,3) + s(:,4)), s(:,3)./(s(:,3) + s(:,4) + s(:,5))]; % P, S, J
inband  = @(snr_db, kind) snr_db + 10*log10(spectrum.fraction.signal/spectrum.fraction.(kind));
set_colors = [0.12 0.37 0.66; 0.80 0.33 0.12; 0.25 0.55 0.25];
bf_colors  = struct('das', [0.45 0.45 0.45], 'cf', [0.12 0.37 0.66]);
f_number   = cfg.insilico.beamforming.f_number;
none_x     = 20; % position of "no noise" on the SNR axes

% Conditions at the F-number of the paper that have results
conditions = v.conditions([v.conditions.f_number] == f_number);
tags = arrayfun(@(c) string(insilico_variant_tag(c)), conditions);
keep = isfield(J, tags); conditions = conditions(keep); tags = tags(keep);
metric_of = @(tag, s, name) percent(J.(tag).(s).(name));

%% Spectrum of the echoes and of the noise
[frequency, order] = sort(spectrum.frequency);
fig = figure('Color', 'w', 'Position', [50 50 800 380], 'Visible', 'off'); hold on; grid on; box on
band = frequency(spectrum.band(order));
patch([band(1) band(end) band(end) band(1)]/1e6, [-30 -30 3 3], [0.92 0.92 0.92], 'EdgeColor', 'none', 'HandleVisibility', 'off');
style = struct('white', '-', 'echo', '--', 'receive', ':');
plot(frequency/1e6, 10*log10(spectrum.power(order)), 'k', 'LineWidth', 2.5, 'DisplayName', 'Echoes');
for kind = kinds
    p = spectrum.response.(kind)(order).^2; p = p/max(p);
    plot(frequency/1e6, 10*log10(p), style.(kind), 'Color', [0.80 0.33 0.12], 'LineWidth', 1.8, ...
        'DisplayName', sprintf('Noise, %s (%.0f %% in band)', kind, 100*spectrum.fraction.(kind)));
end
xlabel('Frequency [MHz]'); ylabel('Power spectrum [dB]'); ylim([-30 3]); xlim([frequency(1) frequency(end)]/1e6);
legend('Location', 'south'); set(gca, 'FontSize', 12);
title(sprintf('Gray: -6 dB band of the echoes, %.0f %% of the signal power', 100*spectrum.fraction.signal), 'FontWeight', 'normal');
export(fig, fullfile(out_root, 'noise_spectrum'));

%% Table of all noise conditions with seed 1
fid = fopen(fullfile(out_root, 'noise_table.txt'), 'w');
fprintf(fid, 'noise SNR inband_SNR set bf P Psd S Ssd J Jsd TP FN FP\n');
for k = find([conditions.seed] == 1)
    c = conditions(k);
    if isinf(c.snr_db), kind = "none"; snr_in = Inf; else, kind = string(c.noise); snr_in = inband(c.snr_db, c.noise); end
    for s = set_names
        for name = names
            m = metric_of(tags(k), s, name); t = sum(J.(tags(k)).(s).(name), 1, 'omitnan');
            fprintf(fid, '%s %g %.1f %s %s %.1f %.1f %.1f %.1f %.1f %.1f %d %d %d\n', kind, c.snr_db, snr_in, s, name, ...
                mean(m(:, 1), 'omitnan'), std(m(:, 1), 'omitnan'), mean(m(:, 2), 'omitnan'), std(m(:, 2), 'omitnan'), ...
                mean(m(:, 3), 'omitnan'), std(m(:, 3), 'omitnan'), t(3:5));
        end
    end
end
fclose(fid);

%% Precision, sensitivity and Jaccard index against the SNR: white noise and no noise
sel = find([conditions.seed] == 1 & ([conditions.noise] == "white" | isinf([conditions.snr_db])));
snr = [conditions(sel).snr_db]; snr(isinf(snr)) = none_x;
[snr, order] = sort(snr); sel = sel(order);
metric_names = {'Precision', 'Sensitivity', 'Jaccard index'};
fig = figure('Color', 'w', 'Position', [50 50 1400 430], 'Visible', 'off');
tl = tiledlayout(1, 3, 'TileSpacing', 'compact', 'Padding', 'compact');
for m = 1:3
    nexttile(tl); hold on; grid on; box on
    for s = 1:numel(set_names)
        for name = names
            mu = arrayfun(@(k) mean(subsref(metric_of(tags(k), set_names(s), name), substruct('()', {':', m})), 'omitnan'), sel);
            sd = arrayfun(@(k) std(subsref(metric_of(tags(k), set_names(s), name), substruct('()', {':', m})), 'omitnan'), sel);
            if name == "cf", ls = '-s'; else, ls = '--o'; end
            errorbar(snr, mu, sd, ls, 'Color', set_colors(s, :), 'MarkerFaceColor', set_colors(s, :), 'LineWidth', 1.6, ...
                'CapSize', 4, 'DisplayName', sprintf('%s, %s', upper(name), set_text.(set_names(s))));
        end
    end
    snr_axis(gca, snr, none_x);
    xlabel('SNR of the channel data [dB]'); ylabel([metric_names{m} ' [%]']); title(metric_names{m});
    if m == 1, legend('Location', 'southwest', 'FontSize', 10); end
end
export(fig, fullfile(out_root, 'noise_metrics'));

%% Jaccard index against the in-band SNR for the three kinds of noise
marker = struct('white', 'o', 'echo', 's', 'receive', '^');
fig = figure('Color', 'w', 'Position', [50 50 1400 450], 'Visible', 'off');
tl = tiledlayout(1, numel(set_names), 'TileSpacing', 'compact', 'Padding', 'compact');
none_k = find(isinf([conditions.snr_db]) & [conditions.seed] == 1, 1);
for s = 1:numel(set_names)
    nexttile(tl); hold on; grid on; box on
    for kind = kinds
        sel = find([conditions.seed] == 1 & [conditions.noise] == kind & ~isinf([conditions.snr_db]));
        x = arrayfun(@(k) inband(conditions(k).snr_db, kind), sel);
        [x, order] = sort(x); sel = sel(order);
        for name = names
            y = arrayfun(@(k) mean(subsref(metric_of(tags(k), set_names(s), name), substruct('()', {':', 3})), 'omitnan'), sel);
            plot(x, y, [style.(kind) marker.(kind)], 'Color', bf_colors.(name), 'MarkerFaceColor', bf_colors.(name), ...
                'LineWidth', 1.6, 'DisplayName', sprintf('%s, %s noise', upper(name), kind));
        end
    end
    if ~isempty(none_k)
        for name = names
            y = mean(subsref(metric_of(tags(none_k), set_names(s), name), substruct('()', {':', 3})), 'omitnan');
            plot(none_x, y, 'p', 'Color', bf_colors.(name), 'MarkerFaceColor', bf_colors.(name), 'MarkerSize', 12, ...
                'DisplayName', sprintf('%s, no noise', upper(name)));
        end
    end
    snr_axis(gca, [-20 -10 0 10 none_x], none_x);
    xlabel('In-band SNR of the channel data [dB]'); ylabel('Jaccard index [%]');
    title(set_text.(set_names(s)));
    if s == 1, legend('Location', 'southwest', 'FontSize', 9); end
end
export(fig, fullfile(out_root, 'noise_colour'));

%% Noise seeds
levels = unique([conditions([conditions.seed] > 1).snr_db]);
if isempty(levels), return, end
fid = fopen(fullfile(out_root, 'noise_seeds.txt'), 'w');
fprintf(fid, ['Jaccard index over noise seeds, white noise, F# %.1f. mean: over chunks and seeds. ' ...
    'seed_sd: standard deviation of the mean over chunks between the seeds. ' ...
    'chunk_sd: standard deviation over the chunks of the mean over the seeds. ' ...
    'within_sd: mean over the chunks of the standard deviation over the seeds.\n'], f_number);
fprintf(fid, 'SNR seeds set bf mean seed_sd chunk_sd within_sd\n');
fig = figure('Color', 'w', 'Position', [50 50 1400 300*numel(levels) + 60], 'Visible', 'off');
tl = tiledlayout(numel(levels), numel(set_names), 'TileSpacing', 'compact', 'Padding', 'compact');
for snr_db = levels
    sel = find([conditions.snr_db] == snr_db & [conditions.noise] == "white");
    n_seeds = numel(sel);
    for s = set_names
        nexttile(tl); hold on; grid on; box on
        for name = names
            jac = cell2mat(arrayfun(@(k) subsref(metric_of(tags(k), s, name), substruct('()', {':', 3})), sel, 'UniformOutput', false)); % chunk x seed
            jaccard.(name) = jac;
            fprintf(fid, '%d %d %s %s %.1f %.2f %.2f %.2f\n', snr_db, n_seeds, s, name, mean(jac, 'all', 'omitnan'), ...
                std(mean(jac, 1, 'omitnan')), std(mean(jac, 2, 'omitnan'), 'omitnan'), mean(std(jac, 0, 2), 'omitnan'));
            n_chunks = size(jac, 1);
            offset = struct('das', -0.15, 'cf', 0.15);
            plot(repmat((1:n_chunks).' + offset.(name), 1, n_seeds), jac, '.', 'Color', bf_colors.(name), 'MarkerSize', 12, ...
                'HandleVisibility', 'off');
            plot((1:n_chunks) + offset.(name), mean(jac, 2), '_', 'Color', bf_colors.(name), 'MarkerSize', 10, 'LineWidth', 2, ...
                'DisplayName', upper(name));
        end
        difference = jaccard.cf - jaccard.das;
        fprintf(fid, '%d %d %s cf-das %.1f %.2f %.2f %.2f  CF higher in %d of %d chunk-seed pairs\n', snr_db, n_seeds, s, ...
            mean(difference, 'all', 'omitnan'), std(mean(difference, 1, 'omitnan')), std(mean(difference, 2, 'omitnan'), 'omitnan'), ...
            mean(std(difference, 0, 2), 'omitnan'), nnz(difference > 0), numel(difference));
        xlim([0.5 n_chunks + 0.5]); ylim([0 100]); set(gca, 'XTick', 1:n_chunks, 'FontSize', 11);
        xlabel('Chunk'); ylabel('Jaccard index [%]');
        title(sprintf('%s, SNR %d dB, %d seeds', set_text.(s), snr_db, n_seeds), 'FontWeight', 'normal');
        if s == set_names(1) && snr_db == levels(1), legend('Location', 'southwest'); end
    end
end
fclose(fid);
export(fig, fullfile(out_root, 'noise_seeds'));
type(fullfile(out_root, 'noise_seeds.txt'));

%% Local functions
function snr_axis(ax, ticks, none_x)
% SNR axis with noise increasing to the right and "none" for no noise.
ticks = sort(unique(ticks));
labels = string(ticks); labels(ticks == none_x) = "none";
set(ax, 'XDir', 'reverse', 'XTick', ticks, 'XTickLabel', labels, 'FontSize', 12);
xlim([min(ticks) - 3, max(ticks) + 3]); ylim([0 100]);
end

function export(fig, file)
exportgraphics(fig, [file '.png'], 'Resolution', 150);
exportgraphics(fig, [file '.pdf']);
close(fig);
end
