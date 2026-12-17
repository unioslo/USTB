function data = add_channel_noise(data, snr_db, block, response)
%ADD_CHANNEL_NOISE Add white or band-limited Gaussian noise to channel data.
%   data = ADD_CHANNEL_NOISE(data, snr_db, block) adds complex white Gaussian
%   noise, uncorrelated between channels, as add_white_noise does, and draws
%   the same random numbers.
%
%   data = ADD_CHANNEL_NOISE(data, snr_db, block, response) filters the noise
%   along fast time with the magnitude response |response|, given on
%   size(data, 1) frequency bins in FFT order. The filtering is circular, so
%   the noise stays stationary. The noise is scaled after filtering, so
%   snr_db is always the ratio of the mean signal power to the total noise
%   power. An SNR of Inf adds no noise.
if isinf(snr_db) && snr_db > 0, return, end
if nargin < 4, response = []; end
n_frames = size(data, 4);
for first = 1:block:n_frames
    idx = first:min(first + block - 1, n_frames);
    part = data(:, :, :, idx);
    noise_power = mean(abs(part(:)).^2)/10^(snr_db/10);
    noise = randn(size(part), 'like', real(part)) + 1j*randn(size(part), 'like', real(part));
    if isempty(response)
        data(:, :, :, idx) = part + sqrt(noise_power/2)*noise; % as add_white_noise
    else
        noise = ifft(fft(noise, [], 1).*cast(response(:), 'like', real(part)), [], 1);
        data(:, :, :, idx) = part + sqrt(noise_power/mean(abs(noise(:)).^2))*noise;
    end
end
end
