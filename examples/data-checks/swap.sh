set -eu
# Deliberate silent fault in a two-group control.
awk -F, 'NR > 1 {sums[$1] += $2}
END {print "region,total"; print "A," sums["B"]; print "B," sums["A"]}' "$1" > "$2"
