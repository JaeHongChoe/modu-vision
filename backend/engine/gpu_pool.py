"""Local NVIDIA inventory and training admission on the shared lease database."""
import csv
import io
import json
import os
import subprocess
import time
from pathlib import Path


def query(kind, fields):
    raw = subprocess.check_output(["nvidia-smi", f"--query-{kind}={fields}", "--format=csv,noheader,nounits"],
                                  text=True, encoding="utf-8", timeout=5)
    return list(csv.reader(io.StringIO(raw), skipinitialspace=True))


def inventory(leases):
    rows = query("gpu", "index,uuid,name,memory.total,memory.free")
    apps = query("compute-apps", "gpu_uuid,pid")
    visible = os.environ.get("CUDA_VISIBLE_DEVICES")
    selectors = visible.split(",") if visible is not None else None
    result = []
    for index, uuid, name, total, free in rows:
        logical = int(index) if selectors is None else next((i for i, value in enumerate(selectors)
                                                           if value in (index, uuid)), None)
        held = [r["job_id"] for r in leases if r["host"] == "local-compute" and r["selector"] in ("all", index)]
        outside = False
        for gpu, pid in apps:
            if gpu != uuid:
                continue
            if pid.strip() == str(os.getpid()):
                # The server's own inspection sessions on a shared inspection GPU (MODU_PATCH_ORT_SHARED).
                continue
            try:
                env = Path("/proc", str(int(pid)), "environ").read_bytes().split(b"\x00")
                owned = any(b"MODU_TRAINING_JOB=" + job.encode() in env for job in held)
            except (ValueError, OSError):
                owned = False
            outside |= not owned
        result.append(dict(index=int(index), uuid=uuid, logicalIndex=logical, name=name,
                           totalMiB=int(total), freeMiB=int(free), heldBy=held, externalProcess=outside))
    return result


def settings(db, gpu_count):
    """The stored settings, or what holds without any. An earlier version of the app may share this database, so neither
    opening the store nor reading makes the table: the first ``save_settings`` does."""
    made = db.execute("select 1 from sqlite_master where type='table' and name='gpu_settings'").fetchone()
    row = db.execute("select settings from gpu_settings where id=1").fetchone() if made else None
    return json.loads(row[0]) if row else dict(allowedGpuIndices=None, maxConcurrentJobs=gpu_count)


def save_settings(db, text):
    """Stores the settings, in the transaction in which the caller compared them with what was read."""
    db.execute("create table if not exists gpu_settings(id integer primary key, settings text not null)")
    db.execute("insert or replace into gpu_settings values(1,?)", (text,))


def claim(pool, job, resources):
    """Serialize the capacity cap and physical GPU reservation with every other claim."""
    with pool.connect() as db:
        db.execute("begin immediate")
        db.execute("delete from leases where remote=0 and uncertain=0 and fence is null and expires<?", (time.time(),))
        leases = list(db.execute("select * from leases"))
        if any(r["job_id"] == job for r in leases):
            return None, "no_free_gpu"
        try:
            devices = inventory(leases)
        except (OSError, ValueError, subprocess.SubprocessError):
            return None, "gpu_inventory_unavailable"
        prefs = settings(db, len(devices))
        if devices and sum(r["host"] == "local-compute" for r in leases) >= prefs["maxConcurrentJobs"]:
            return None, "gpu_concurrency_limit"
        reason = "no_free_gpu"
        for gpu in devices:
            idx = gpu["index"]
            logical = gpu["logicalIndex"]
            if logical is None or (prefs["allowedGpuIndices"] is not None and idx not in prefs["allowedGpuIndices"]):
                continue
            if resources.get("pinned") is not None and logical != resources["pinned"]:
                continue
            if (os.getenv("MODU_PATCH_ORT_DEVICE") == f"cuda:{logical}" and os.getenv("MODU_PATCH_ORT_SHARED") != "1") \
                    or gpu["externalProcess"] or gpu["heldBy"]:
                continue
            free = gpu["freeMiB"] * 1024**2
            if resources.get("applyMemoryLimit"):
                from .dense_auto import memory_limit
                free = memory_limit(free)
            if free < resources["estimatedBytes"]:
                reason = "insufficient_gpu_memory"
                continue
            if not pool._available(db, "local-compute", str(idx), 0, False):
                continue
            db.execute("""insert into leases(job_id,host,selector,owner,expires,remote,ledger_job,app_schema)
                          values(?,?,?,?,?,0,1,2)""", (job, "local-compute", str(idx), pool.owner, time.time()+pool.lease_seconds))
            return dict(resources, selector=str(idx), logicalIndex=logical, gpuUuid=gpu["uuid"]), None
        return None, reason
