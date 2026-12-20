#!/usr/bin/env bash
## Step (bash): the mean of y and the number of points above a threshold.
## roux run_tasks runs it as `bash step_summary.sh <pms.yaml>`: the params as flat `key: value` lines.
set -euo pipefail

pms="$1"
get() { grep "^$1:" "$pms" | head -1 | cut -d' ' -f2- | tr -d "'\""; }
input_path=$(get input_path)
output_path=$(get output_path)
threshold=$(get threshold)

mkdir -p "$(dirname "$output_path")"
awk -F, -v t="$threshold" 'NR > 1 { s += $2; n++; if ($2 > t) a++ }
  END { printf "n: %d\nmean_y: %.4f\nn_above: %d\n", n, s / n, a }' "$input_path" > "$output_path"
