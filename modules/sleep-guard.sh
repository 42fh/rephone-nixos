set -eu
grep -qw active=0 /sys/bus/platform/devices/18000000.connectivity/state
powered=$(busctl --system --auto-start=no get-property org.neard /org/neard/nfc0 org.neard.Adapter Powered)
test "${powered}" = 'b false'
