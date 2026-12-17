function tag = insilico_variant_tag(condition)
%INSILICO_VARIANT_TAG Folder name of one condition of the parameter study.
%   tag = INSILICO_VARIANT_TAG(condition) for a condition with the fields
%   f_number, snr_db, noise ('white', 'echo' or 'receive') and seed. For
%   example 'F0p8' for F# 0.8 with white noise at the 10 dB SNR of the
%   thesis, 'F0p8_snrm20_echo' for noise with the echo spectrum at -20 dB,
%   'F0p8_nonoise' without noise and 'F0p8_seed3' for the third noise seed.
tag = ['F' strrep(num2str(condition.f_number), '.', 'p')];
if isinf(condition.snr_db)
    tag = [tag '_nonoise'];
elseif condition.snr_db ~= 10
    tag = [tag '_snr' strrep(num2str(condition.snr_db), '-', 'm')];
end
if ~isinf(condition.snr_db) && ~strcmp(condition.noise, 'white'), tag = [tag '_' char(condition.noise)]; end
if condition.seed > 1, tag = sprintf('%s_seed%d', tag, condition.seed); end
end
