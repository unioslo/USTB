%% Width of the bubble response in the DAS and CF images of the simulation
%
% Median -6 dB width, lateral and axial, of isolated bubbles in the first
% 100 frames of chunk 1 of the in silico flow (with noise), at each receive
% F-number of |f_numbers|. The width is given in pixels of the lambda/2 grid,
% which is the unit of the localization window |fwhm|. Written to
% opulm_flow/parameters/psf_width.txt.

addpath(fileparts(mfilename('fullpath')));
cfg = ulm_paper_config();
if ~exist('f_numbers', 'var'), f_numbers = [0.8 1.5]; end
out_path = fullfile(cfg.figure_path, 'opulm_flow', 'parameters');
if ~exist(out_path, 'dir'), mkdir(out_path); end

half = 12; % half size of the patch around a bubble [pixels]
up   = 8;  % interpolation factor of the patch
fid = fopen(fullfile(out_path, 'psf_width.txt'), 'w');
for f_number = f_numbers
    cfg.insilico.beamforming.f_number = f_number;
    [channel_data, scan_native] = insilico_load_chunk(cfg, 1);
    rng(1, 'twister');
    channel_data.data = add_white_noise(channel_data.data, cfg.insilico.snr_db, cfg.insilico.noise_block);
    channel_data.data = channel_data.data(:, :, :, 1:100);
    scan = tools.scan_integer_upscale(scan_native, cfg.insilico.upscale);
    [b.das, b.cf] = beamform_das_cf(channel_data, scan, cfg.insilico.beamforming, cfg.frames_per_batch);
    for name = ["das", "cf"]
        img = abs(reshape(b.(name).data, scan.N_z_axis, scan.N_x_axis, []));
        width_x = []; width_z = [];
        for k = 1:size(img, 3)
            frame = img(:, :, k);
            peaks = imregionalmax(frame);
            peaks([1:half end-half+1:end], :) = false; peaks(:, [1:half end-half+1:end]) = false;
            [value, idx] = maxk(frame(:).*peaks(:), 15); % the 15 strongest maxima of the frame
            for i = 1:numel(idx)
                [z, x] = ind2sub(size(frame), idx(i));
                patch = frame(z-half:z+half, x-half:x+half);
                % skip bubbles with another strong maximum nearby
                other = imregionalmax(patch) & patch > 0.5*value(i); other(half+1, half+1) = false;
                if any(other(:)), continue, end
                fine_axis = linspace(1, 2*half + 1, 2*half*up + 1);
                fine = interp2(patch, fine_axis, fine_axis.', 'spline');
                [peak, j] = max(fine(:)); [zf, xf] = ind2sub(size(fine), j);
                width_x(end+1) = width_at_half(fine(zf, :), xf, peak)/up;   %#ok<SAGROW>
                width_z(end+1) = width_at_half(fine(:, xf).', zf, peak)/up; %#ok<SAGROW>
            end
        end
        text_line = sprintf('F# %.1f %-3s  bubbles %4d  lateral %.2f px (%.2f lambda)  axial %.2f px (%.2f lambda)\n', ...
            f_number, upper(name), numel(width_x), median(width_x, 'omitnan'), median(width_x, 'omitnan')/cfg.insilico.upscale, ...
            median(width_z, 'omitnan'), median(width_z, 'omitnan')/cfg.insilico.upscale);
        fprintf('%s', text_line); fprintf(fid, '%s', text_line);
    end
end
fclose(fid);

function w = width_at_half(profile, i0, peak)
left  = find(profile(1:i0) < peak/2, 1, 'last');
right = i0 - 1 + find(profile(i0:end) < peak/2, 1, 'first');
if isempty(left) || isempty(right), w = NaN; else, w = right - left; end
end
