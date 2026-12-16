function tag = insilico_variant_tag(f_number, snr_db)
%INSILICO_VARIANT_TAG Folder name of one condition of the parameter study.
%   tag = INSILICO_VARIANT_TAG(f_number, snr_db) is, for example, 'F0p8' for
%   F# 0.8 at the 10 dB SNR of the thesis and 'F0p8_snrm20' for -20 dB.
tag = ['F' strrep(num2str(f_number), '.', 'p')];
if snr_db ~= 10, tag = [tag '_snr' strrep(num2str(snr_db), '-', 'm')]; end
end
