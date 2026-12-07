# sourced: RAW[key] and TGT[key] for the four public runs. Two of the raw files live in the
# session's uploads directory; their names are resolved by pattern here and never printed.
U=$UPLOADS
V=$SP/nnloss/verify/out
declare -A RAW=( [HNC]=$(ls $U/*-IPHILIC_NC_mix.raw | head -1) [RNC]=$SP/realdata/IPRPLC_NC_mix.raw
                 [RGA]=$SP/realdata/IPRPLC_GalNAc_conjugated_mix.raw [HGA]=$(ls $U/*-IPHILIC_GalNAc_conjugated_mix.raw | head -1) )
declare -A TGT=( [HNC]=$V/targets_HNC.json [RNC]=$V/targets_RNC.json [RGA]=$V/targets_none.json [HGA]=$V/targets_none.json )
