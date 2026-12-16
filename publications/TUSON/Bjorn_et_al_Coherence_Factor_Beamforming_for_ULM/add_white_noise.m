function data = add_white_noise(data, snr_db, block)
%ADD_WHITE_NOISE Add complex white Gaussian noise to channel data.
%   data = ADD_WHITE_NOISE(data, snr_db, block) adds noise so that the ratio
%   of the mean signal power to the noise power is snr_db. The signal power
%   is measured over blocks of |block| frames, as in the thesis scripts
%   (util/AddNoise.m, called once per sub-chunk in Beamforming.m).
n_frames = size(data, 4);
for first = 1:block:n_frames
    idx = first:min(first + block - 1, n_frames);
    part = data(:, :, :, idx);
    noise_power = mean(abs(part(:)).^2)/10^(snr_db/10);
    data(:, :, :, idx) = part + sqrt(noise_power/2)*(randn(size(part), 'like', real(part)) ...
        + 1j*randn(size(part), 'like', real(part)));
end
end
