#!/bin/bash
# waitev.sh FILE PATTERN MAXSEC: returns when FILE has more lines matching PATTERN than at the start, or after MAXSEC
f=$1; pat=$2; max=${3:-300}; t0=$(date +%s); n0=$(grep -c -E "$pat" "$f" 2>/dev/null)
while [ $(( $(date +%s) - t0 )) -lt $max ]; do
  n=$(grep -c -E "$pat" "$f" 2>/dev/null); [ "${n:-0}" -gt "${n0:-0}" ] && break; sleep 5
done
echo "$(date -u +%T) waited $(( $(date +%s) - t0 )) s"
