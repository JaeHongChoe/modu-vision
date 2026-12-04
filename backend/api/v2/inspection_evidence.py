"""Frozen inference evidence and human decisions for inspection receipts."""

import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path

from PIL import Image, ImageOps


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def runtime_identity(root):
    files = {}
    from backend import engine
    modules = ["inspection_session", "patch_inspection", "dense_patch", "patch_runtime", "getitune_runtime",
               "getitune_detection", "patchcore_runtime", "segmentation_runtime", "segmentation_geometry", "patchcore_tiles", "getitune_portable"]
    sidecar = root / "model_meta.json"
    if sidecar.is_file() and not sidecar.is_symlink() and json.loads(sidecar.read_text(encoding="utf-8")).get("enhancement"):
        modules.extend(["enhancement_assets", "enhancement_runtime", "enhancement_portable"])
    if (root/"orientation.onnx").is_file():
        modules.append("oriented_portable")
    sources = [Path(engine.__file__).parent / (name + ".py") for name in modules]
    sources.extend(Path(__file__).with_name(name + ".py") for name in ["routes", "segmentation", "verdict", "anomaly"])
    models = sorted(p for p in root.glob("**/*") if p.suffix in {".onnx", ".bin", ".xml", ".pt", ".pth", ".ckpt"}
                    or p.name in {"model_meta.json", "patchcore-input.json"})
    if not any(path.suffix != ".json" for path in models) or any(path.is_symlink() for path in models):
        return None
    for path in models + sources:
        with path.open("rb") as stream:
            files[str(path.relative_to(root)) if path in models else path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    versions = {}
    for name in ("onnxruntime", "onnxruntime-gpu", "numpy", "pillow", "torch", "openvino"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            pass
    return digest([files, versions, os.getenv("MODU_PATCH_ORT_DEVICE", "cpu")]) if models else None


def evidence(data, spec, result, runtime):
    with Image.open(io.BytesIO(data)) as image:
        rgb = ImageOps.exif_transpose(image).convert("RGB")
        pixels = digest([rgb.size, hashlib.sha256(rgb.tobytes()).hexdigest()])
    context = [pixels, spec["modelId"], runtime, spec["policyState"], spec["policy"], spec["mode"], spec["classes"]]
    regions = result.get("candidates", result.get("regions", result.get("boxes", [])))
    keys = [digest([context, region]) for region in regions]
    fields = {k: v for k, v in result.items() if k not in {"name", "processingMs", "heatmapOverlay"}
              and not k.endswith("Url")}
    return dict(pixels=pixels, fingerprint=digest([context, fields]) if runtime else None,
                regions=[dict(evidenceHash=k, decision=None, sourceRun=None) for k in keys],
                sourceRun=None, needsReview=False, blockOnUndo=False)


def inherit(current, previous, jid):
    """Project one previous decision snapshot onto new, immutable evidence."""
    prior, decision = previous
    usable = current["fingerprint"] and prior["fingerprint"]
    exact = usable and current["fingerprint"] == prior["fingerprint"]
    current["needsReview"] = bool(prior["needsReview"] or (decision == "NG" and not exact))
    remaining = {r["evidenceHash"]: r for r in prior["regions"] if r["decision"]}
    for region in current["regions"]:
        old = remaining.pop(region["evidenceHash"], None) if usable else None
        if old:
            region.update(decision=old["decision"], sourceRun=old["sourceRun"] or jid)
    if any(r["decision"] == "confirm" for r in remaining.values()):
        current["needsReview"] = True
    current["blockOnUndo"] = current["needsReview"]
    if exact and decision:
        current["sourceRun"] = prior["sourceRun"] or jid
        return decision
    return None


def history(root, created):
    from .inspection import connection
    records = {}
    for previous in root.parent.iterdir():
        if previous == root or previous.is_symlink() or previous.name.startswith(".") or not (previous / "run.sqlite").is_file():
            continue
        with connection(previous) as db:
            when = json.loads(db.execute("select spec from run").fetchone()[0]).get("createdAt") or ""
            if when >= created:
                continue
            if db.execute("select 1 from sqlite_master where name='evidence'").fetchone():
                rows = db.execute("""select name,decision,reviewer,reviewedAt,details from photos
                                     left join evidence on photos.id=evidence.pid where details is not null or decision='NG'""")
            else:
                rows = db.execute("select name,decision,reviewer,reviewedAt,null as details from photos where decision='NG'")
            for row in rows:
                facts = (json.loads(row["details"]) if row["details"] else
                         dict(fingerprint=None, pixels=None, regions=[], sourceRun=None, needsReview=False))
                if not facts["fingerprint"] and not facts["needsReview"] and row["decision"] != "NG":
                    continue
                entry = (when, previous.name, facts, row["decision"], row["reviewer"], row["reviewedAt"])
                for key in (("pixels", facts["pixels"]), ("name", row["name"])):
                    if key[1] is not None and (key not in records or when > records[key][0]):
                        records[key] = entry
    return records


def read(db, pid):
    if db.execute("select 1 from sqlite_master where name='evidence'").fetchone():
        row = db.execute("select details from evidence where pid=?", (pid,)).fetchone()
        if row:
            return json.loads(row[0])


def write(db, pid, details):
    reviewed = [region for region in details["regions"] if region.get("reviewedAt")]
    if reviewed:
        current = read(db, pid) or {}
        previous = {region["evidenceHash"]:region for region in current.get("regions", [])}
        for region in reviewed:
            old = previous.get(region["evidenceHash"], {})
            if old.get("reviewedAt") == region["reviewedAt"]:
                continue
            db.execute("""create table if not exists region_decisions(
                id integer primary key, pid integer, evidenceHash text, previous text,
                decision text, actor text, at text)""")
            db.execute("insert into region_decisions(pid,evidenceHash,previous,decision,actor,at) values(?,?,?,?,?,?)",
                       (pid,region["evidenceHash"],old.get("decision"),region["decision"],
                        region.get("reviewer"),region["reviewedAt"]))
    db.execute("insert or replace into evidence values(?,?)", (pid, json.dumps(details)))
