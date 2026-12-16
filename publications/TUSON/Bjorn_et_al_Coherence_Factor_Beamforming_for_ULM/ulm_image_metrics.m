function [local_contrast, smoothness, entropy] = ulm_image_metrics(img, window)
%ULM_IMAGE_METRICS  Heuristic indices used to rank in vivo ULM images.
%
%   [local_contrast, smoothness, entropy] = ulm_image_metrics(img, window)
%
%   img     image with values in [0, 1] (power compressed, normalized and
%           histogram matched, see figures_invivo)
%   window  side of the square window of the local standard deviation
%
%   The definitions are the ones of the thesis scripts
%   (InVivoRatBrain/Analysis/metrics.jl):
%
%   local_contrast  mean over the image of the sample standard deviation
%                   inside the window around every pixel. At the border the
%                   window is cut to the part inside the image.
%   smoothness      mean gradient magnitude sqrt(Gx^2 + Gy^2), with Gx and
%                   Gy the Sobel derivatives scaled to unit pixel spacing
%                   and the border pixels replicated. A higher value is a
%                   less smooth image.
%   entropy         Shannon entropy of the histogram, in bits. The bins are
%                   the ones StatsBase.fit(Histogram, x, nbins = 256) picks
%                   in Julia: a step rounded to 1, 2 or 5 times a power of
%                   ten, which is 0.005 for an image in [0, 1].
if nargin < 2, window = 3; end
img = double(img);

% Local standard deviation, with the number of pixels in each window
box = ones(window);
n   = conv2(ones(size(img)), box, 'same');
s1  = conv2(img, box, 'same');
s2  = conv2(img.^2, box, 'same');
local_contrast = mean(sqrt(max(s2 - s1.^2./n, 0)./(n - 1)), 'all');

% Gradient magnitude
padded = img([1 1:end end], [1 1:end end]);
sobel = [1 0 -1; 2 0 -2; 1 0 -1]/8;
gx = conv2(padded, sobel, 'valid');
gy = conv2(padded, sobel.', 'valid');
smoothness = mean(sqrt(gx.^2 + gy.^2), 'all');

% Shannon entropy
p = histcounts(img(:), statsbase_edges(img(:), 256), 'Normalization', 'probability');
p = p(p > 0);
entropy = -sum(p.*log2(p));
end

function edges = statsbase_edges(x, nbins)
% Bin edges of StatsBase.histrange for floating point data, bins closed on
% the left.
lo = min(x); hi = max(x);
if hi == lo, edges = [lo, lo + 1]; return, end
bin_width = (hi - lo)/nbins;
power = 10^floor(log10(bin_width));
r = bin_width/power;
if r <= 1.1, step = power; elseif r <= 2.2, step = 2*power; elseif r <= 5.5, step = 5*power; else, step = 10*power; end
first = floor(lo/step);
len = ceil(hi/step - first);
if (first + len)*step <= hi, len = len + 1; end % the largest value needs a bin of its own
edges = (first + (0:len))*step;
end
