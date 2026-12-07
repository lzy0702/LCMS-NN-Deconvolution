#!/bin/bash
# waitfor.sh FILE PATTERN COUNT [MAXSEC]: returns when FILE holds COUNT lines matching PATTERN (bounded)
f=$1; pat=$2; n=$3; max=${4:-1500}; t0=$(date +%s)
while [ $(( $(date +%s) - t0 )) -lt $max ]; do
  c=$(grep -c "$pat" "$f" 2>/dev/null); [ "${c:-0}" -ge "$n" ] && break; sleep 10
done
echo "$(date -u +%T) $(grep -c "$pat" "$f" 2>/dev/null) lines match"
