$SP/sw086/pre014/tools/p1.sh HGA gw5 gw5 --configs $SP/sw086/pre014/tools/configs.json
for rk in HNC RNC RGA HGA; do $SP/sw086/pre014/tools/ev1.sh $rk; done
