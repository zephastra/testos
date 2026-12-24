set -eu
awk -F, 'NR > 1 {sums[$1] += $2}
END {print "region,total"; for (key in sums) print key "," sums[key]}' "$1" > "$2"
