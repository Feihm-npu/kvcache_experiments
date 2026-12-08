#!/bin/bash
# J1 (req_1126): after a true power cycle of board 1, load the frozen bitstream and start the `owner`
# and `modified` deployment services. Run on the JETSON (or anywhere with SSH access to the board).
#
#   owner    : port 3041, OCM page 0xFFFE8000, board 1's enrollment
#   modified : port 3043, OCM page 0xFFFE9000, a copy of board 1's enrollment with one byte of
#              ecc_hex changed (make_modified_enrollment.py)
set -euo pipefail
BOARD=${BOARD:-xilinx@192.168.1.2}
D=/home/xilinx/puf/req1126_20261204
FROZEN=/home/xilinx/puf/system_wrapper_apuf_ff_20260917.bit
HERE=$(cd "$(dirname "$0")" && pwd)
SSH="ssh -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=15"
$SSH "$BOARD" "mkdir -p $D/jetson"
for f in board_deploy.sh make_modified_enrollment.py; do
    $SSH "$BOARD" "cat > $D/jetson/$f" < "$HERE/$f"
done
$SSH "$BOARD" "python3 $D/jetson/make_modified_enrollment.py $D/out/enrollment_210251A08870.json $D/out/enrollment_modified.json"
exec $SSH "$BOARD" "sudo -n bash $D/jetson/board_deploy.sh start $FROZEN 3041=0xFFFE8000=$D/out/enrollment_210251A08870.json 3043=0xFFFE9000=$D/out/enrollment_modified.json"
