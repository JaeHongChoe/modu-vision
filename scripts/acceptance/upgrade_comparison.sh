#!/usr/bin/env bash
# Upgrade between two real releases with really trained models: a release that lets rejects through is blocked and
# returned, the real release goes through, and a person returns from it: at once, after a photo was passed and copied, and
# from the backup. Everything is installed, started and stopped in a private scratch folder; no systemd unit is registered.
# Usage (development server, private TMPDIR):  upgrade_comparison.sh OLD_COMMIT NEW_COMMIT
# No evidence for a release: the hosted customer life does not run it (docs/rebuild/customer-life-2026-12-30.md). It is kept
# for the one thing that journey has not, a release that lets rejects through and is blocked by the comparison of the update.
# The service is always stopped. The scratch folder is removed after success and kept after a failure.
set -euo pipefail
umask 077
old=$(git rev-parse --verify "${1:?old commit}^{commit}")
new=$(git rev-parse --verify "${2:?new commit}^{commit}")
checkout=$(git rev-parse --show-toplevel)
root=$(mktemp -d "${TMPDIR:?Set TMPDIR to a private scratch directory.}/comparison.XXXXXXXX")
echo "root: $root"
stop_service() { if [[ -f "$root/service.pid" ]]; then "$root/controller" stop; fi; }
trap stop_service EXIT
say() { printf '%s · %s\n' "$(date +%T)" "$*"; }

git clone --quiet --shared --no-checkout "$checkout" "$root/install"
cd "$root/install"
git checkout --quiet --detach "$old"
export MV_DATA="$root/data" MV_DEVICE=cpu CUDA_VISIBLE_DEVICES=""
export OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 MODU_SERVICE_ENV=/dev/null
unset VISION_AI_PYTHON PYTHONPATH
for flag in ANOMALY OCR OCR_SERVER OCR_TRAIN RFDETR_OBB ENHANCEMENT; do export "MV_ENABLE_$flag=0"; done
printf '%s\n' "$(openssl rand -hex 20)Aa1!" | deploy/install > "$root/install-old.log" 2>&1
say "installed ${old:0:12}"
git -C "$checkout" show "$new:backend/tests/upgrade_site.py" > "$root/upgrade_site.py"
seed() { PYTHONPATH="$PWD" MODU_GETITUNE_PYTHON="$PWD/.team-engine/bin/python" .team-backend/bin/python "$@"; }
seed "$root/upgrade_site.py" "$MV_DATA" > "$root/site.json" 2> "$root/seed.log"
# Two really trained classifiers, good/reject and kinds only, each the operating model of its project with one
# inspection. Detection and segmentation need an approved pretrained file to train and are not covered here.
seed - "$MV_DATA" >> "$root/seed.log" 2>&1 <<'PY' || { tail -n 15 "$root/seed.log" >&2; exit 1; }
import os, sys, time
from pathlib import Path
data = Path(sys.argv[1])
for variable, folder in (("VISION_AI_STUDIO_USER_DATA_DIR", "state"), ("MODU_FLOW_TEMPLATE_DIR", "flows"),
                         ("MODU_SPLIT_MANIFEST_DIR", "splits"), ("MODU_THUMBNAIL_CACHE_DIR", "thumbs")):
    os.environ[variable] = str(data / folder)
from fastapi.testclient import TestClient
from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import store
from backend.main import create_app
from backend.tests.test_api_v2 import folder_drop, png, wait
app = create_app(project_dir=str(data / "projects"))
app.state.device_preference = "cpu"
app.state.v2_training_profile = "smoke"
with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
    def require(response):
        assert response.is_success, response.text
        return response.json()
    for name, labels, options in (("합성 양불", ("OK", "NG"), {"normalLabel": "OK"}), ("합성 종류", ("A", "B"), {})):
        project = require(api.post("/api/v2/projects", json={"name": name, "task": "classification", **options}))["id"]
        base = f"/api/v2/projects/{project}"
        files, form = folder_drop(labels=labels)
        assert wait(api, project, require(api.post(base + "/imports", files=files, data=form))["id"])["state"] == "done"
        model = require(api.post(base + "/training", json={"speed": "fast"}))["id"]
        done = wait(api, project, model, timeout=480)
        assert done["state"] == "done", done
        with store.transaction(_load_project_unfenced(next((data / "projects").glob("*-" + project)))) as state:
            state["activeModelId"] = model
        files = [("files", (f"{i}.png", png(dot=20 * i + 15), "image/png")) for i in range(10)]
        run = require(api.post(f"{base}/models/{model}/inspections/upload", files=files))["id"]
        end = time.monotonic() + 480  # a busy machine needs longer than the helpers of the tests wait
        while (state := require(api.get(f"{base}/inspections/{run}"))["state"]) in ("accepted", "running", "stopping"):
            assert time.monotonic() < end, "the inspection did not end"
            time.sleep(.5)
        assert state in ("completed", "needs_review"), state
        if options:   # a person's pass, repeated by the old release in a second inspection of the same photo
            facts = require(api.get(f"{base}/inspections/{run}"))
            row = require(api.get(f"{base}/inspections/{run}/photos"))["items"][0]
            said = dict(decision="OK", revision=0, policyRevision=facts["policyRevision"], override=True)
            require(api.post(f"{base}/inspections/{run}/photos/{row['id']}/decision", json=said))
            again = require(api.post(f"{base}/models/{model}/inspections/upload", files=files[:1]))["id"]
            while (state := require(api.get(f"{base}/inspections/{again}"))["state"]) in ("accepted", "running", "stopping"):
                assert time.monotonic() < end, "the second inspection did not end"
                time.sleep(.5)
            row, = require(api.get(f"{base}/inspections/{again}/photos"))["items"]
            print("repeated pass:", row["decision"], row.get("decisionSourceRun") == run)
PY
say "seeded"

port=$(.team-backend/bin/python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
mkdir -p "$MV_DATA/tls"
openssl req -x509 -newkey rsa:2048 -nodes -days 3 -subj /CN=localhost -addext subjectAltName=DNS:localhost \
    -keyout "$MV_DATA/tls/server.key" -out "$MV_DATA/tls/server.crt" 2>/dev/null
cat > "$root/controller" <<EOF
#!/usr/bin/env bash
set -euo pipefail
case "\${1:-}" in
start)
    cd "$root/install"
    MV_DATA="$MV_DATA" MV_DEVICE=cpu CUDA_VISIBLE_DEVICES= setsid nohup deploy/run --host 127.0.0.1 --port $port \\
        --origin https://localhost:$port --cert "$MV_DATA/tls/server.crt" --key "$MV_DATA/tls/server.key" \\
        >> "$root/service.log" 2>&1 < /dev/null &
    echo \$! > "$root/service.pid" ;;
stop)
    [[ -f "$root/service.pid" ]] || exit 0
    pid=\$(<"$root/service.pid")
    kill -TERM "\$pid" 2>/dev/null || true
    for _ in {1..180}; do kill -0 "\$pid" 2>/dev/null || break; sleep .5; done
    if kill -0 "\$pid" 2>/dev/null; then echo "the disposable service \$pid did not stop" >&2; exit 1; fi
    rm -f "$root/service.pid" ;;
*) exit 2 ;;
esac
EOF
chmod 700 "$root/controller"

running() {  # the server of exactly this release answers, over the certificate the installation had from the start
    curl --silent --fail --retry 60 --retry-delay 1 --retry-all-errors --cacert "$root/server.crt" \
        "https://localhost:$port/health" | grep -q "\"revision\":\"$1\"" || { echo "not running: $1" >&2; exit 1; }
    [[ $(git rev-parse HEAD) == "$1" ]]
}
records() {
    .team-backend/bin/python - "$MV_DATA" <<'PY'
import hashlib, pathlib, sqlite3, sys
content = hashlib.sha256()
total = 0
for path in sorted(pathlib.Path(sys.argv[1]).glob("projects/*/v2/line-decisions.sqlite")):
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        for row in db.execute("select id,at,body from decisions order by id"):
            content.update(repr(row).encode())
            total += 1
print(total, content.hexdigest())
PY
}
cp "$MV_DATA/tls/server.crt" "$root/server.crt"
"$root/controller" start
running "$old"
before=$(records)
say "running ${old:0:12} · decisions ${before%% *}"

# A release like the new one that no longer rejects what the model scores between .52 and .92.
git worktree add --quiet --detach "$root/lenient" "$new"
sed -i 's/hits = candidates(records, meta\["threshold"\])/hits = candidates(records, meta["threshold"] + .4)/' \
    "$root/lenient/backend/engine/patch_inspection.py"
git -C "$root/lenient" -c user.name=test -c user.email=test@invalid commit --quiet -am "let rejects through"
lenient=$(git -C "$root/lenient" rev-parse HEAD)
git worktree remove --force "$root/lenient"
git show "$new:deploy/upgrade" > "$root/upgrade"
chmod 700 "$root/upgrade"
upgrade() { "$root/upgrade" --ack-pretrained-removal "$PWD" "$root/controller" "$1" > "$root/$2.log" 2>&1; }
report() { sed -n '/^업그레이드 전후 판정 대조/,/^보고서:/p' "$root/$1.log"; }

rc=0; upgrade "$lenient" blocked || rc=$?
report blocked
[[ $rc == 4 ]] || { echo "expected the switch to be blocked, got $rc" >&2; tail -40 "$root/blocked.log" >&2; exit 1; }
running "$old"
[[ $(records) == "$before" ]]
say "blocked, returned by itself: ${old:0:12} runs with the same decisions"

rc=0; upgrade "$new" upgraded || rc=$?
report upgraded
[[ $rc == 0 ]] || { echo "the upgrade ended with $rc" >&2; tail -40 "$root/upgraded.log" >&2; exit 1; }
running "$new"
say "running ${new:0:12}"
du -sh "$MV_DATA/.before-upgrade" .team-previous

grep "repeated pass" "$root/seed.log"
.team-backend/bin/python - "$MV_DATA" <<'PY'
import json, pathlib, sqlite3, sys
ended = repeats = 0
for path in pathlib.Path(sys.argv[1]).glob("projects/*/v2/line-decisions.sqlite"):
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        for body, in db.execute("select body from decisions"):
            item = json.loads(body)
            repeats += bool(item.get("decisionSourceRun") and item["verdict"] == "합격")
            ended += any((row.get("act") or {}).get("kind") == "return" for row in item["overrideHistory"])
print(f"passes still repeated {repeats} · repeats ended by the first check {ended}")
assert not repeats
PY
rc=0; deploy/upgrade --return "$PWD" "$root/controller" > "$root/return.log" 2>&1 || rc=$?
# Nobody has said anything since: what the new release wrote by itself is not listed as somebody's word.
if grep -E "사람이 남긴 확인|놓침으로 확인한 불량 [0-9]|비교하지 못함" "$root/return.log"; then exit 1; fi
if [[ $rc == 3 ]]; then
    cat "$root/return.log"
    digest=$(sed -n 's/.*--accept-loss \([0-9a-f]\{16\}\).*/\1/p' "$root/return.log" | tail -1)
    rc=0; deploy/upgrade --return --accept-loss "$digest" "$PWD" "$root/controller" >> "$root/return.log" 2>&1 || rc=$?
fi
[[ $rc == 0 ]] || { tail -40 "$root/return.log" >&2; exit 1; }
running "$old"
[[ $(records) == "$before" ]]
say "a person returned: ${old:0:12} runs with the same decisions"

# With the new release a person passes a photo that the old one rejected, and copies the inspection into an output folder.
passed_and_copied() {
    "$root/controller" stop
    rm -rf -- "$root/out"
    mkdir "$root/out"
    printf '{"output": {"sorted": "%s"}}' "$root/out" > "$root/folders.json"
    MODU_INSPECTION_FOLDERS="$root/folders.json" MODU_INSPECTION_ROOTS="$root/out" seed - "$MV_DATA" >> "$root/seed.log" 2>&1 <<'PY' || { tail -n 15 "$root/seed.log" >&2; exit 1; }
import json, os, sys
from pathlib import Path
data = Path(sys.argv[1])
for variable, folder in (("VISION_AI_STUDIO_USER_DATA_DIR", "state"), ("MODU_FLOW_TEMPLATE_DIR", "flows"),
                         ("MODU_SPLIT_MANIFEST_DIR", "splits"), ("MODU_THUMBNAIL_CACHE_DIR", "thumbs")):
    os.environ[variable] = str(data / folder)
from fastapi.testclient import TestClient
from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import live_copies
from backend.main import create_app
folder, = (path.parent for path in (data / "projects").glob("*/project.json")
           if json.loads(path.read_text(encoding="utf-8"))["name"] == "합성 양불")
app = create_app(project_dir=str(data / "projects"))
app.state.device_preference = "cpu"
with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
    def require(response):
        assert response.is_success, response.text
        return response.json()
    base = f"/api/v2/projects/{_load_project_unfenced(folder)['id']}"
    run, = [base + "/inspections/" + row["id"] for row in require(api.get(base + "/inspections"))["items"]
            if len(require(api.get(f"{base}/inspections/{row['id']}/photos"))["items"]) == 10]
    said = dict(decision="OK", revision=0, policyRevision=require(api.get(run))["policyRevision"], override=True)
    rejected = next(row for row in require(api.get(run + "/photos"))["items"] if row["decision"] is None and row["verdict"] != "OK")
    require(api.post(f"{run}/photos/{rejected['id']}/decision", json=said))
    kept, = [row for row in require(api.get(run + "/photos"))["items"] if row["decision"] == "OK" and row["id"] != rejected["id"]]
    (data.parent / "photos").write_text("".join(f"{line}\n" for line in (   # the file names of the copies (live_copies)
        f"{kept['id']}-{kept['name']}", f"{rejected['id']}-{rejected['name']}",
        "불합격" if rejected["verdict"] == "NG" else "재검")), encoding="utf-8")
    require(api.post(run + "/copy", json={"folder": "sorted"}))
    live_copies.settle(_load_project_unfenced(folder), wait=None, join=True)
PY
    "$root/controller" start
    running "$new"
    copies_expected || { find "$root/out" >&2; exit 1; }
}
copies() { (cd "$root/out" && find . -type f -exec sha256sum {} + | LC_ALL=C sort); }
# What has to lie where after the return, by photo and content: every copy as it was made, only that of the overridden
# photo with the photos of its own verdict. Before the return both, the old pass and the new one, are in the pass folder.
copies_expected() {
    local kept given folder digest file
    { read -r kept; read -r given; read -r folder; } < "$root/photos"
    [[ $(find "$root/out" -path "*/합격/*" -type f -printf '%f\n' | LC_ALL=C sort) == \
        "$(printf '%s\n' "$kept" "$given" | LC_ALL=C sort)" ]] || return 1
    copies | while read -r digest file; do
        if [[ ${file##*/} == "$given" ]]; then file="${file%/*/*}/$folder/$given"; fi
        printf '%s  %s\n' "$digest" "$file"
    done | LC_ALL=C sort > "$root/expected-copies"
}
# After the return the photo is a reject again and its copy lies with the rejects; the pass of the old release stays.
copies_follow() {
    if [[ ! -s $root/expected-copies || $(copies) != "$(cat "$root/expected-copies")" ||
          $(find "$root/out" -path "*/합격/*" -type f | wc -l) != 1 || $(find "$root/out" -type f | wc -l) != 10 ||
          -n $(find "$root/out" -name ".*" -print -quit) ]] || ! grep -q "합격 폴더의 사본 1장을 뺐습니다" "$1"; then
        echo "the copies do not follow the return"; find "$root/out"; tail -60 "$1"; exit 1
    fi
}

rc=0; upgrade "$new" copied || rc=$?
[[ $rc == 0 ]] || { echo "the second upgrade ended with $rc" >&2; tail -40 "$root/copied.log" >&2; exit 1; }
passed_and_copied
rc=0; deploy/upgrade --return "$PWD" "$root/controller" > "$root/copies.log" 2>&1 || rc=$?
cat "$root/copies.log"
[[ $rc == 3 ]]
digest=$(sed -n 's/.*--accept-loss \([0-9a-f]\{16\}\).*/\1/p' "$root/copies.log" | tail -1)
rc=0; deploy/upgrade --return --accept-loss "$digest" "$PWD" "$root/controller" > "$root/copies.log" 2>&1 || rc=$?
[[ $rc == 0 ]] || { tail -60 "$root/copies.log" >&2; exit 1; }
running "$old"
[[ $(records) == "$before" ]]
copies_follow "$root/copies.log"
say "a person returned after a pass was copied: its file left the pass folder"

# The same once the copy is gone: it is made again from the backup, which holds neither the private key nor the runtimes.
rc=0; upgrade "$new" again || rc=$?
[[ $rc == 0 ]] || { echo "the third upgrade ended with $rc" >&2; tail -40 "$root/again.log" >&2; exit 1; }
passed_and_copied
deploy/upgrade --discard-previous "$PWD"
rc=0; deploy/upgrade --return "$PWD" "$root/controller" > "$root/from-backup.log" 2>&1 || rc=$?
name=$(sed -n 's/.* --from-backup \([^ ]*\) .*/\1/p' "$root/from-backup.log" | head -1)
[[ $rc == 1 && -n $name ]] || { cat "$root/from-backup.log" >&2; exit 1; }
rc=0; deploy/upgrade --return --from-backup "$name" "$PWD" "$root/controller" > "$root/from-backup.log" 2>&1 || rc=$?
cat "$root/from-backup.log"
[[ $rc == 3 ]]
running "$new"
digest=$(sed -n 's/.*--accept-loss \([0-9a-f]\{16\}\).*/\1/p' "$root/from-backup.log" | tail -1)
rc=0; deploy/upgrade --return ${digest:+--accept-loss "$digest"} "$PWD" "$root/controller" > "$root/from-backup.log" 2>&1 || rc=$?
[[ $rc == 0 ]] || { tail -60 "$root/from-backup.log" >&2; exit 1; }
running "$old"
[[ $(records) == "$before" ]]
copies_follow "$root/from-backup.log"
say "a person returned from the backup $name: ${old:0:12} runs with the same decisions"
stop_service
trap - EXIT
cd "$checkout"
rm -rf -- "$root"
say "passed"
