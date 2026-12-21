#!/bin/bash
# J1 (req_1126) switch command, run ON THE JETSON by run_root_module_binding.py (--switch-cmd):
# stop every deployment service on board 1, load copy 1's bitstream, start the `other` and `moved`
# services, and return 0 once both accept connections.
#
#   other : port 3041, OCM page 0xFFFE8000, copy 1's enrollment   (device 210251A08870-copy1)
#   moved : port 3043, OCM page 0xFFFE9000, board 1's enrollment   (device 210251A08870)
#
# The Jetson reaches board 1 over Ethernet with SSH key auth (BOARD, default xilinx@192.168.2.99);
# the board answers sudo without password. board_deploy.sh next to this script is copied to the
# board at first use. c and T_fix come from the board's calibration.json (Z5).
set -euo pipefail
# 192.168.2.99 is the static alias (eth0:1) of the PYNQ image (see start_owner_modified.sh).
BOARD=${BOARD:-xilinx@192.168.2.99}
D=/home/xilinx/puf/req1126_20261204
HERE=$(cd "$(dirname "$0")" && pwd)
SSH="ssh -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=15"
$SSH "$BOARD" "mkdir -p $D/jetson && cat > $D/jetson/board_deploy.sh" < "$HERE/board_deploy.sh"
exec $SSH "$BOARD" "sudo -n bash $D/jetson/board_deploy.sh start $D/copy1.bit 3041=0xFFFE8000=$D/out/enrollment_copy1.json 3043=0xFFFE9000=$D/out/enrollment_210251A08870.json"
