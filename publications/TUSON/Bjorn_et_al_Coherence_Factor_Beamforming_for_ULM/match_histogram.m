function matched = match_histogram(img, reference, bins)
%MATCH_HISTOGRAM  Match the histogram of an image to that of a reference.
%
%   matched = match_histogram(img, reference, bins)
%
%   Histogram specification (Gonzalez & Woods, Digital Image Processing):
%   every gray level of img is mapped to the level of the reference with
%   the closest cumulative probability. Both cumulative distributions are
%   estimated on |bins| equal bins between the smallest and the largest
%   value of the two images, and the output takes the lower edge of the
%   matched reference bin.
%
%   This follows adjust_histogram(img, Matching(targetimg = reference)) of
%   the Julia package ImageContrastAdjustment, which the thesis scripts
%   used (Analysis/functions.jl and invivo_image_metrics.jl). The images
%   are normalized to [0, 1] by the caller.

img = double(img);
reference = double(reference);
lo = min(min(img(:)), min(reference(:)));
hi = max(max(img(:)), max(reference(:)));
edges = linspace(lo, hi, bins + 1);

bin_of  = @(x) min(floor((x - lo)/(hi - lo)*bins) + 1, bins);
cdf_img = cumsum(accumarray(bin_of(img(:)), 1, [bins 1]))/numel(img);
cdf_ref = cumsum(accumarray(bin_of(reference(:)), 1, [bins 1]))/numel(reference);

% For every level of img, the reference level with the closest CDF value
[~, level] = min(abs(cdf_img.' - cdf_ref), [], 1);
matched = reshape(edges(level(bin_of(img(:)))), size(img));
end
