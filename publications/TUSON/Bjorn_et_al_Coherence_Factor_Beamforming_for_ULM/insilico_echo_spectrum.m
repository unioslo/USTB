function spectrum = insilico_echo_spectrum(cfg)
%INSILICO_ECHO_SPECTRUM Power spectrum of the echoes in the in silico flow.
%   spectrum = INSILICO_ECHO_SPECTRUM(cfg) is the mean power spectrum along
%   fast time of the first 200 frames of chunk 1, without noise, normalized
%   to a maximum of one. It is the two-way (transmit and receive) response
%   of the probe and is used to colour the noise of add_channel_noise:
%
%     response.echo     magnitude sqrt(P): noise with the spectrum of the
%                       echoes, as noise from the tissue seen through the
%                       transmit pulse and the receiver
%     response.receive  magnitude P^(1/4): noise seen through the receiver
%                       only, assuming equal transmit and receive responses
%
%   The fields frequency (RF, Hz) and power are in FFT order. band is the
%   -6 dB band of the echoes, and fraction the share of the power of the
%   signal and of each kind of noise inside it. The result is cached in
%   cfg.results_path/echo_spectrum.mat.
cache = fullfile(cfg.results_path, 'echo_spectrum.mat');
if exist(cache, 'file'), spectrum = load(cache); return, end

channel_data = insilico_load_chunk(cfg, 1);
x = channel_data.data(:, :, :, 1:200);
n = size(x, 1);
power = mean(abs(fft(x, [], 1)).^2, 2:4);
power = movmean([power(end-1:end); power(:); power(1:2)], 5); % light smoothing, circular
power = power(3:end-2);
power = double(power/max(power));
frequency = ifftshift(((-floor(n/2):ceil(n/2)-1).'/n)*channel_data.sampling_frequency) ...
    + channel_data.modulation_frequency;

spectrum.frequency = frequency;
spectrum.power     = power;
spectrum.response.white   = ones(n, 1);
spectrum.response.echo    = sqrt(power);
spectrum.response.receive = power.^(1/4);
spectrum.band = power >= 10^(-6/10);
spectrum.fraction.signal = sum(power(spectrum.band))/sum(power);
for kind = ["white", "echo", "receive"]
    p = spectrum.response.(kind).^2;
    spectrum.fraction.(kind) = sum(p(spectrum.band))/sum(p);
end
save(cache, '-struct', 'spectrum');
end
