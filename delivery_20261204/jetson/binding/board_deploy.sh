#!/bin/bash
# Root-module deployment services on board 1. Run on the board as root (sudo -n).
#
#   board_deploy.sh stop
#   board_deploy.sh start <bitstream> PORT=OCM_PAGE=ENROLLMENT.json [PORT=OCM_PAGE=ENROLLMENT.json ...]
#   board_deploy.sh status
#
# start: stops everything on the board that uses the PL (deployment services, the research service,
#        the enrollment and calibration images), then starts one module_serve.py per PORT=... spec,
#        one after another. The first service programs the PL from <bitstream>; the later ones reuse
#        it (--no-program). Every service takes c and T_fix from calibration.json. The script returns
#        0 once every port accepts a TCP connection, also when a later start fails (then non-zero).
#
# Environment (for tests only): PUF_DIR replaces /home/xilinx/puf/req1126_20261204, RESEARCH the
# research firmware path, MODULE_PY the command that runs a module image.
set -u
D=${PUF_DIR:-/home/xilinx/puf/req1126_20261204}
RESEARCH=${RESEARCH:-/home/xilinx/puf/puf_server_apuf_ff_20260917.py}
MODULE_PY=${MODULE_PY:-env PYTHONPATH=/home/xilinx/.local/lib/python3.6/site-packages PYTHONDONTWRITEBYTECODE=1 python3}
LOGDIR=$D/logs

pids() {
    # every process that runs one of the PL images: its command line starts with a Python
    # interpreter and names the image. A shell that merely mentions an image (an editor, a tail,
    # this script) does not start with python and is left alone.
    for p in /proc/[0-9]*; do
        c=$(tr '\0' ' ' < "$p/cmdline" 2>/dev/null)
        first=${c%% *}
        case "${first##*/}" in python|python3|python3.*) ;; *) continue ;; esac
        case "$c" in
            *module_serve.py*|*puf_server_apuf_ff_20260917.py*|*module_enroll.py*|*module_calibrate.py*) echo "${p#/proc/}";;
        esac
    done
}

stop() {
    for sig in TERM TERM KILL; do
        for pid in $(pids); do kill "-$sig" "$pid" 2>/dev/null; done
        for _ in $(seq 1 40); do [ -z "$(pids)" ] && return 0; sleep 0.5; done
    done
    [ -z "$(pids)" ]
}

port_open() { python3 -c 'import socket,sys; s=socket.create_connection(("127.0.0.1", int(sys.argv[1])), 2); s.close()' "$1" 2>/dev/null; }

status() { echo "pl services: $(pids | tr '\n' ' ')"; }

start() {
    bit=$1; shift
    [ $# -ge 1 ] || { echo "usage: start <bitstream> PORT=OCM_PAGE=ENROLLMENT.json ..." >&2; exit 2; }
    [ -r "$bit" ] || { echo "missing bitstream $bit" >&2; exit 2; }
    read -r c t_fix <<<"$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d["c"], d["t_fix"]["t_fix_s"])' "$D/out/calibration.json" 2>/dev/null)" \
        || { echo "cannot read c and T_fix from $D/out/calibration.json" >&2; exit 2; }
    [ -n "${c:-}" ] && [ -n "${t_fix:-}" ] || { echo "calibration.json lacks c or t_fix" >&2; exit 2; }
    mkdir -p "$LOGDIR"
    stop || { echo "the services on the PL did not stop" >&2; exit 1; }
    first=1
    for spec in "$@"; do
        port=${spec%%=*}; rest=${spec#*=}; ocm=${rest%%=*}; enr=${rest#*=}
        [ "$port" != "$spec" ] && [ "$ocm" != "$rest" ] && [ "$enr" != "$rest" ] || { echo "bad spec $spec" >&2; exit 2; }
        [ -r "$enr" ] || { echo "missing enrollment $enr" >&2; exit 2; }
        extra="--research $RESEARCH --bit $bit"
        [ "$first" -eq 1 ] || extra="$extra --no-program"
        # shellcheck disable=SC2086
        nohup setsid $MODULE_PY "$D/module/module_serve.py" --enrollment "$enr" --k "$D/module/challenges_K.npy" \
            --iterations "$c" --t-fix "$t_fix" --port "$port" --ocm-address "$ocm" $extra \
            >>"$LOGDIR/serve_${port}.log" 2>&1 </dev/null &
        first=0
        ok=""
        for _ in $(seq 1 "${WAIT_S:-180}"); do port_open "$port" && { ok=1; break; }; sleep 1; done
        [ -n "$ok" ] || { echo "the service on port $port did not start (see $LOGDIR/serve_${port}.log)" >&2; exit 1; }
    done
    echo "started: bitstream $bit; " "$@"
}

case "${1:-}" in
    stop) stop && echo stopped ;;
    start) shift; start "$@" ;;
    status) status ;;
    *) echo "usage: board_deploy.sh stop | start <bitstream> PORT=OCM_PAGE=ENROLLMENT.json ... | status" >&2; exit 2 ;;
esac
