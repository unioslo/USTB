%% Figures and numbers for the OPULM in vivo rat-brain data
%
% Reads the result files written by process_invivo.m and produces, in
% cfg.invivo.figure_path/parameters,
%
%   compare_<name>.png             DAS | CF overview with the regions of interest
%   compare_<name>1.png ... 3.png  regions (b), (c), (d): DAS | CF | difference
%   metrics_<name>.png             heuristic image indices
%   invivo_metrics.txt             the numbers of all comparisons
%
% for every comparison <name> of cfg.invivo.comparisons, which pairs a DAS
% image and a CF image by their ULM parameter set. A comparison whose
% parameter sets are not in all result files is skipped. The figures and the
% image indices follow the Julia scripts of the thesis
% (InVivoRatBrain/Analysis/img_compare.jl, functions.jl, metrics.jl and
% invivo_image_metrics.jl). The numbered arrows and boxes are placed as in
% img_compare.jl. The DAS image of the set cfg.invivo.ulm.tuned is the
% reference of the histogram matching of the image indices, as in metrics.jl.

addpath(fileparts(mfilename('fullpath')));
cfg = ulm_paper_config();
if exist('f_number', 'var'), cfg = ulm_paper_config(f_number); end % another in vivo F-number
clear im shown index % in case process_invivo ran in the same workspace
set(groot, 'defaultAxesToolbarVisible', 'off'); % keep the toolbar out of exported figures
out_path = fullfile(cfg.invivo.figure_path, 'parameters');
if ~exist(out_path, 'dir'), mkdir(out_path); end

sets   = string(fieldnames(cfg.invivo.ulm)).';
names  = ["das", "cf"];
titles = struct('das', 'Delay-and-Sum', 'cf', 'Coherence Factor');
short  = struct('das', 'DAS', 'cf', 'CF');
resolution = cfg.invivo.resolution;

%% Load the processed chunks and accumulate the density images
files = dir(fullfile(cfg.invivo.results_path, 'invivo_chunk_*.mat'));
assert(~isempty(files), 'No results found in %s. Run process_invivo first.', cfg.invivo.results_path);
fprintf('Found %d processed chunks (%d frames).\n', numel(files), 800*numel(files));

for i = 1:numel(files)
    r = load(fullfile(files(i).folder, files(i).name));
    if i == 1
        scan = uff.linear_scan('x_axis', r.scan_x_axis, 'z_axis', r.scan_z_axis);
        for set_name = sets, for name = names, im.(set_name).(name) = 0; end, end
    end
    sets = sets(isfield(r, sets)); % only sets that all result files have
    for set_name = sets
        for name = names
            % one count per track and ULM pixel, from the interpolated tracks
            img = ulm_density_image(r.(set_name).(name).tracks_interp, scan, resolution);
            im.(set_name).(name) = im.(set_name).(name) + img;
        end
    end
end
pixel_um = (scan.x_axis(2) - scan.x_axis(1))/resolution*1e6; % ULM pixel size [um]

% The images are shown and compared after power compression
for set_name = sets
    for name = names
        shown.(set_name).(name) = im.(set_name).(name).^cfg.display.gamma;
    end
end
normalize = @(x) (x - min(x(:)))/(max(x(:)) - min(x(:)));
% Number of localizations in an image or a crop of it. The interpolated
% tracks have 1/interp_factor = 10 points per localization.
localizations = @(density) sum(density(:))/10;

roi_names = ["b", "c", "d"];

% Numbered arrows [x z angle] on the DAS and CF crops and boxes
% [x_first x_last z_first z_last] on the difference image, in pixels of the
% crop, from img_compare.jl. The angle is in degrees, counter-clockwise.
marks.b.arrows = [356 132 -90; 254 202 135; 144 169 30];
marks.b.boxes  = [3 146 14 319; 264 383 76 279];
marks.c.arrows = [126 144 -45; 176 281 70; 355 164 -30];
marks.c.boxes  = [3 452 17 136; 3 456 210 328];
marks.d.arrows = [213 161 70; 547 197 -70; 34 238 90];
marks.d.boxes  = zeros(0, 4);
crop = @(img, box) img(box(3):min(box(4), size(img, 1)), box(1):min(box(2), size(img, 2)));

comparisons = cfg.invivo.comparisons;
complete = all(ismember(comparisons(:, 2:3), sets), 2);
if any(~complete), fprintf('Skipping comparison %s: not in all result files.\n', comparisons(~complete, 1)); end
comparisons = comparisons(complete, :);

for c = 1:size(comparisons, 1)
comparison = comparisons(c, 1);
set_of = struct('das', comparisons(c, 2), 'cf', comparisons(c, 3));

%% Overview of the two reconstructions
fig = figure('Color', 'w', 'Position', [50 50 1500 600]);
tl = tiledlayout(1, 2, 'TileSpacing', 'compact', 'Padding', 'compact');
for name = names
    nexttile(tl);
    img = shown.(set_of.(name)).(name);
    imagesc(img); axis image off; colormap(hot); hold on
    title(titles.(name), 'FontSize', 16);
    for k = 1:numel(roi_names)
        box = cfg.invivo.roi.(roi_names(k));
        rectangle('Position', [box(1) box(3) box(2)-box(1) box(4)-box(3)], 'EdgeColor', 'w', 'LineWidth', 1.5);
        text(mean(box(1:2)), mean(box(3:4)), "(" + roi_names(k) + ")", 'Color', 'w', ...
            'FontWeight', 'bold', 'FontSize', 13, 'HorizontalAlignment', 'center');
    end
    if name == "das", scale_bar(0.05*size(img, 2), 0.9*size(img, 1), 2000/pixel_um, '2 mm'); end
    text(0.93*size(img, 2), 0.9*size(img, 1), sprintf('%.1f M', localizations(im.(set_of.(name)).(name))/1e6), ...
        'Color', 'w', 'FontWeight', 'bold', 'FontSize', 13, 'HorizontalAlignment', 'right', 'VerticalAlignment', 'top');
end
exportgraphics(fig, fullfile(out_path, "compare_" + comparison + ".png"), 'Resolution', 200);

%% Regions of interest with a difference image
% Each crop is normalized, and the CF crop is histogram matched to the DAS
% crop before the two are subtracted. The positive and the negative part of
% the difference are each scaled to their own range. Positive is stronger
% in CF, negative in DAS.
for k = 1:numel(roi_names)
    box = cfg.invivo.roi.(roi_names(k));
    fig = figure('Color', 'w', 'Position', [50 50 1700 430]);
    tl = tiledlayout(1, 3, 'TileSpacing', 'compact', 'Padding', 'compact');
    for name = names
        ax = nexttile(tl);
        img = crop(shown.(set_of.(name)).(name), box);
        imagesc(img); axis image off; colormap(ax, hot); hold on
        title(titles.(name), 'FontSize', 16);
        text(0.93*size(img, 2), 0.9*size(img, 1), sprintf('%.1f K', localizations(crop(im.(set_of.(name)).(name), box))/1e3), ...
            'Color', 'w', 'FontWeight', 'bold', 'FontSize', 13, 'HorizontalAlignment', 'right', 'VerticalAlignment', 'top');
        if name == "das", scale_bar(0.05*size(img, 2), 0.9*size(img, 1), 200/pixel_um, '200 \mum'); end
        numbered_arrows(marks.(roi_names(k)).arrows, size(img, 2));
    end
    ax = nexttile(tl);
    difference = difference_image(crop(shown.(set_of.das).das, box), crop(shown.(set_of.cf).cf, box), cfg.metrics.bins);
    imagesc(difference, [-1 1]); axis image off
    colormap(ax, blue_white_brown()); title('Difference', 'FontSize', 16);
    cb = colorbar; cb.Ticks = -1:0.5:1; cb.FontSize = 12;
    cb.Label.String = 'DAS   <   >   CF';
    hold on
    for b = 1:size(marks.(roi_names(k)).boxes, 1)
        m = marks.(roi_names(k)).boxes(b, :);
        rectangle('Position', [m(1) m(3) m(2)-m(1) m(4)-m(3)], 'EdgeColor', 'k', 'LineWidth', 1.5);
        text(mean(m(1:2)), mean(m(3:4)), sprintf('%d.', size(marks.(roi_names(k)).arrows, 1) + b), ...
            'FontWeight', 'bold', 'FontSize', 16, 'HorizontalAlignment', 'center');
    end
    exportgraphics(fig, fullfile(out_path, "compare_" + comparison + k + ".png"), 'Resolution', 200);
end
close all
end

%% Heuristic image indices
% All images are normalized and histogram matched to the DAS image of the
% tuned parameter set, which is only normalized.
reference = normalize(shown.tuned.das);
for set_name = sets
    for name = names
        img = normalize(shown.(set_name).(name));
        if ~(set_name == "tuned" && name == "das")
            img = match_histogram(img, reference, cfg.metrics.bins);
        end
        [index.(set_name).(name)(1), index.(set_name).(name)(2), index.(set_name).(name)(3)] = ...
            ulm_image_metrics(img, cfg.metrics.window);
    end
end

metric_titles = {'Mean local standard deviation', 'Mean gradient magnitude', 'Entropy [bits]'};
fid = fopen(fullfile(out_path, 'invivo_metrics.txt'), 'w');
report(fid, 'OPULM in vivo rat brain, F# %.1f, %d chunks (%d frames)\n', ...
    cfg.invivo.beamforming.f_number, numel(files), 800*numel(files));
for c = 1:size(comparisons, 1)
    comparison = comparisons(c, 1);
    set_of = struct('das', comparisons(c, 2), 'cf', comparisons(c, 3));
    values = [index.(set_of.cf).cf; index.(set_of.das).das]; % rows: CF, DAS

    fig = figure('Color', 'w', 'Position', [50 50 1450 450]);
    tl = tiledlayout(1, 3, 'TileSpacing', 'compact', 'Padding', 'compact');
    bar_colors = lines(2);
    for m = 1:3
        nexttile(tl);
        v = values(:, m);
        hb = bar(v, 0.6, 'FaceColor', 'flat'); hb.CData = bar_colors;
        set(gca, 'XTickLabel', {short.cf, short.das}, 'FontSize', 13, 'YGrid', 'on');
        span = max(max(v) - min(v), 0.01*max(v));
        ylim([min(v) - 2*span, max(v) + span]);
        text(1:numel(v), v, compose('%.4g', v), 'HorizontalAlignment', 'center', ...
            'VerticalAlignment', 'bottom', 'FontSize', 12);
        title(metric_titles{m});
    end
    exportgraphics(fig, fullfile(out_path, "metrics_" + comparison + ".png"), 'Resolution', 200);

    report(fid, '\nComparison "%s"\n', comparison);
    report(fid, '%-5s %-28s %10s %10s %15s %14s', '', 'fwhm, NLocalMax, linking', 'Local std', 'Gradient', 'Entropy [bits]', 'Localizations');
    report(fid, '%10s', "(" + roi_names + ")"); report(fid, '\n');
    for name = flip(names)
        prm = cfg.invivo.ulm.(set_of.(name)).(name);
        density = im.(set_of.(name)).(name);
        report(fid, '%-5s %-28s %10.4f %10.4f %15.3f %14.0f', short.(name), ...
            sprintf('[%d %d], %d, %d', prm.fwhm, prm.NLocalMax, prm.max_linking_distance), ...
            index.(set_of.(name)).(name), localizations(density));
        for k = 1:numel(roi_names)
            report(fid, '%10.0f', localizations(crop(density, cfg.invivo.roi.(roi_names(k)))));
        end
        report(fid, '\n');
    end
end
fclose(fid);
close all

%% Local functions
function report(fid, varargin)
% Print to the command window and to the text file.
fprintf(varargin{:});
fprintf(fid, varargin{:});
end

function difference = difference_image(img1, img2, bins)
% compare_images of Analysis/functions.jl
normalize = @(x) (x - min(x(:)))/(max(x(:)) - min(x(:)));
img1 = normalize(img1);
img2 = match_histogram(normalize(img2), img1, bins);
difference = img2 - img1;
positive = difference > 0;
negative = difference < 0;
if nnz(positive) > 1, difference(positive) =  normalize(difference(positive)); end
if nnz(negative) > 1, difference(negative) = -normalize(-difference(negative)); end
end

function scale_bar(x, z, length_px, label)
plot([x x + length_px], [z z], 'w', 'LineWidth', 5);
text(x + length_px/2, z + 2, label, 'Color', 'w', 'FontWeight', 'bold', ...
    'FontSize', 12, 'HorizontalAlignment', 'center', 'VerticalAlignment', 'top');
end

function numbered_arrows(arrows, width)
% White arrow heads with a number behind them. Each row is [x z angle]: the
% tip is at (x, z) and the angle turns the arrow counter-clockwise from
% pointing straight up. The size follows the width of the crop.
len = 0.07*width;
for i = 1:size(arrows, 1)
    tip = arrows(i, 1:2);
    back = [sind(arrows(i, 3)) cosd(arrows(i, 3))]; % from the tip towards the tail
    side = [back(2) -back(1)];
    corners = [tip; tip + len*back + 0.35*len*side; tip + len*back - 0.35*len*side];
    patch(corners(:, 1), corners(:, 2), 'w', 'EdgeColor', 'none');
    text(tip(1) + 1.6*len*back(1), tip(2) + 1.6*len*back(2), sprintf('%d.', i), 'Color', 'w', ...
        'FontWeight', 'bold', 'FontSize', 16, 'HorizontalAlignment', 'center');
end
end

function map = blue_white_brown()
% Diverging map in the style of "vik": blue for negative, brown for positive
n = 128;
blue = [0.02 0.19 0.38]; brown = [0.50 0.15 0.02]; white = [1 1 1];
lower = blue + (white - blue).*linspace(0, 1, n).'.^0.6;
upper = white + (brown - white).*linspace(0, 1, n).'.^1.6;
map = [lower; upper];
end
