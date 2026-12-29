#!/usr/bin/env bash
# Run one command as the only GPU job of the server and keep the evidence that it used the device.
#
#   scripts/rebuild/gpu_lane.sh NAME COMMAND [ARGUMENT...]
#
# It waits until no compute process is on any GPU, starts the command, samples nvidia-smi every two seconds while
# the command runs, and writes to $GPU_LANE_OUT/NAME: output.log, gpu.csv, apps.csv and summary.txt (devices,
# interpreter builds, wall time, peak memory and utilisation, exit code, processes left on the GPUs afterwards).
# It only starts and collects: it changes no product setting, stops only its own sampler, and ends with the
# command's own exit code. The environment (CUDA interpreters, CUDA_VISIBLE_DEVICES) is the caller's.
# Two evidence folders on one server need one lock: set GPU_LANE_LOCK to the same file for both.
set -uo pipefail
name=${1:?name}; shift
root=${GPU_LANE_OUT:?set GPU_LANE_OUT to the folder that receives the evidence}
out=$root/$name
mkdir -p "$out"
apps() { nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader; }
exec 9>"${GPU_LANE_LOCK:-$root/lane.lock}"
flock 9
waited=0
while :; do
    busy=$(apps) || { echo "gpu_lane: nvidia-smi does not answer" >&2; exit 3; }
    [[ -z $busy ]] && break
    ((waited % 120)) || echo "gpu_lane: a GPU is in use, waiting: ${busy//$'\n'/ | }"
    sleep 10; ((waited += 10))
    ((waited < ${GPU_LANE_WAIT:-3600})) || { echo "gpu_lane: still in use after ${waited}s, not started" >&2; exit 75; }
done
{
    echo "run: $name"
    echo "revision: $(git rev-parse HEAD 2>/dev/null)"
    echo "command: $*"
    echo "CUDA_VISIBLE_DEVICES: ${CUDA_VISIBLE_DEVICES-(not set)}"
    nvidia-smi --query-gpu=index,name,driver_version,memory.total --format=csv,noheader | sed 's/^/device: /'
    for variable in VISION_AI_PYTHON MODU_GETITUNE_PYTHON MODU_GETITUNE_CUDA_PYTHON MODU_ANOMALY_PYTHON MODU_RFDETR_OBB_PYTHON; do
        python=${!variable:-}
        [[ -x $python ]] || continue
        echo "$variable: $python: $("$python" -I -c 'import torch
c = torch.cuda
print(torch.__version__, "sees", c.device_count() if c.is_available() else 0, "CUDA device(s)", c.get_device_name(0) if c.is_available() else "")' 2>&1 | tail -1)"
    done
    echo "load: $(cat /proc/loadavg)"
    echo "started: $(date -Is)"
} > "$out/summary.txt"
cat "$out/summary.txt"
: > "$out/gpu.csv"; : > "$out/apps.csv"
(
    exec 9>&-
    while :; do
        nvidia-smi --query-gpu=timestamp,index,name,memory.used,utilization.gpu --format=csv,noheader,nounits >> "$out/gpu.csv"
        nvidia-smi --query-compute-apps=timestamp,gpu_uuid,pid,process_name,used_memory --format=csv,noheader,nounits >> "$out/apps.csv"
        sleep 2
    done
) &
sampler=$!
trap 'kill "$sampler" 2>/dev/null' EXIT
begin=$(date +%s)
"$@" 9>&- 2>&1 | tee "$out/output.log"
code=${PIPESTATUS[0]}
end=$(date +%s)
sleep 3
kill "$sampler" 2>/dev/null
wait "$sampler" 2>/dev/null
trap - EXIT
left=$(apps) || exit 3
{
    echo "ended: $(date -Is)"
    echo "wall seconds: $((end - begin))"
    awk -F', ' '{n[$2]=$3; if ($4+0>m[$2]) m[$2]=$4+0; if ($5+0>u[$2]) u[$2]=$5+0; c[$2]++}
        END {for (i in n) printf "GPU %s %s: peak %d MiB, peak utilisation %d %% (%d samples)\n", i, n[i], m[i], u[i], c[i]}' "$out/gpu.csv" | sort
    echo "sample with the most process memory (time, GPU, pid, process, MiB): $(sort -t, -k5 -n "$out/apps.csv" | tail -1)"
    echo "distinct compute processes seen: $(awk -F', ' '{print $3}' "$out/apps.csv" | sort -u | grep -c .)"
    echo "compute processes left: ${left:-none}"
    echo "exit code: $code"
} | tee -a "$out/summary.txt"
[[ -z $left ]] || exit 1
exit "$code"
