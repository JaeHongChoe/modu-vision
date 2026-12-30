"""Fill the tour's team server through the product's own routes, one working day per call: ``seed.py DAY``.

DAY 0 is the day the projects are made, 1 to 7 the days of inspection; 7 is today and 8 the live folder. ``run.sh`` starts the server with
the clock of that day first. Passwords are made here and stay in ``$WALK/people.json``.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import mimetypes
import os
from pathlib import Path
import secrets
import shutil
import signal
import sys
import time

import httpx

WALK, URL = Path(os.environ["WALK"]), os.environ["URL"]
PHOTOS = WALK / "photos"
STATE = WALK / "state.json"
state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
facts = json.loads((PHOTOS / "facts.json").read_text(encoding="utf-8"))
people = json.loads((WALK / "people.json").read_text(encoding="utf-8"))
NAMES = dict(quality=("kim.quality", "김품질"), inspector=("lee.inspect", "이검사"), second=("han.inspect", "한검사"),
             labeller=("park.label", "박라벨"), viewer=("jung.view", "정생산"))
LONG = "2공장 3라인 전장 제어기판 상부 납땜 및 커넥터 체결 상태 외관 검사 (고객 승인 시편 기준, 2027년 상반기 양산 이관용)"


def note(*words):
    print(time.strftime("%H:%M:%S"), *words, flush=True)


class Person:
    def __init__(self, key):
        self.web = httpx.Client(base_url=URL, verify=False, timeout=300, headers={"Origin": URL})
        self.key = key
        row = people[key]
        self.id = self.call("POST", "/api/session/login", json=dict(username=row["name"], password=row["password"]))["user"]["id"]

    def call(self, method, path, **kw):
        path = path if path.startswith("/api/") else "/api/v2" + path
        for _ in range(8):
            headers = {"X-CSRF-Token": self.web.cookies.get("__Host-mv-csrf") or "", **kw.get("headers", {})}
            answer = self.web.request(method, path, **{**kw, "headers": headers})
            if answer.status_code not in (429, 503):
                break
            time.sleep(6)
        if answer.status_code >= 400:
            raise RuntimeError(f"{method} {path} {answer.status_code} {answer.text[:600]}")
        self.etag = answer.headers.get("etag")
        kind = answer.headers.get("content-type", "")
        return answer.json() if "json" in kind else answer.content

    def upload(self, pid, files, root):
        for at in range(0, len(files), 40):
            part = files[at:at + 40]
            job = self.call("POST", f"/projects/{pid}/imports/reserve", json={})["id"]
            sent = [("files", (f.name, f.read_bytes(), mimetypes.guess_type(f.name)[0])) for f in part]
            self.call("POST", f"/projects/{pid}/imports?jobId={job}", files=sent,
                      data={"relativePaths": [str(f.relative_to(root)) for f in part]})
            self.job(pid, job)

    def job(self, pid, job, allowed=("done",)):
        last = None
        while True:
            row = self.call("GET", f"/projects/{pid}/jobs/{job}")
            if row["state"] in ("done", "failed", "stopped"):
                if row["state"] not in allowed:
                    raise RuntimeError(f"job {row['state']} {json.dumps(row.get('failure'), ensure_ascii=False)}")
                return row
            if row["state"] != last:
                note(job[:12], last := row["state"])
            time.sleep(1.5)

    def train(self, pid, **body):
        started = time.time()
        job = self.call("POST", f"/projects/{pid}/training", json=dict(body, confirmations=["pretrained_required"]))["id"]
        self.job(pid, job)
        note("trained", pid, round(time.time() - started), "s")
        return self.call("GET", f"/projects/{pid}")["latestModelId"]

    def photos(self, pid):
        return self.call("GET", f"/projects/{pid}/photos?limit=500")["items"]

    def designate(self, pid, model, reason):
        self.call("PUT", f"/projects/{pid}/models/{model}/active", json=dict(reason=reason))

    def finished(self, pid, run):
        while True:
            row = self.call("GET", f"/projects/{pid}/inspections/{run}")
            if row["state"] in ("completed", "needs_review", "failed", "aborted"):
                return row
            time.sleep(1)

    def rows(self, pid, run, query=""):
        return self.call("GET", f"/projects/{pid}/inspections/{run}/photos?limit=500{query}")["items"]

    def review(self, pid, run, rows, wrong=()):
        """Confirm by the known truth. ``wrong``: names this person gets wrong. Every photo is fetched and looked at first."""
        policy = self.call("GET", f"/projects/{pid}/inspections/{run}")["policyRevision"]
        for row in rows:
            self.call("GET", f"/projects/{pid}/inspections/{run}/photos/{row['id']}/image")
            time.sleep(.45)
            right = facts["truth"][row["name"]]
            said = ("NG" if right == "OK" else "OK") if row["name"] in wrong else right
            self.call("POST", f"/projects/{pid}/inspections/{run}/photos/{row['id']}/decision",
                      json=dict(decision=said, revision=row["decisionRevision"], policyRevision=policy, visibleMs=2400))


def project(admin, key, name, task, **body):
    pid = admin.call("POST", "/projects", json=dict(name=name, task=task, **body))["id"]
    state[key] = pid
    for who, role in (("quality", "manager"), ("inspector", "inspector"), ("second", "inspector"),
                      ("labeller", "labeller"), ("viewer", "viewer")):
        admin.call("PUT", f"/projects/{pid}/access/assignment", json=dict(userId=people[who]["id"], role=role))
    admin.call("PUT", f"/projects/{pid}/access/owner", json=dict(userId=people["quality"]["id"]))
    note("project", key)
    return pid


def files(folder):
    return sorted(p for p in (PHOTOS / folder).rglob("*") if p.is_file())


def make_people(admin):
    for key, (name, shown) in NAMES.items():
        first = secrets.token_urlsafe(18)
        made = admin.call("POST", "/api/session/users", json=dict(username=name, password=first, display_name=shown))
        people[key] = dict(name=name, password=first, id=made["id"])
        person = Person(key)
        people[key]["password"] = secrets.token_urlsafe(18)
        person.call("POST", "/api/session/password", json=dict(current_password=first, new_password=people[key]["password"]))
        (WALK / "people.json").write_text(json.dumps(people), encoding="utf-8")


def break_training(admin, pid):
    """End the worker of this one training, as a power cut or the memory guard would."""
    job = admin.call("POST", f"/projects/{pid}/training", json=dict(confirmations=["pretrained_required"]))["id"]
    seen = {p.name for p in (WALK / "team").rglob("local_jobs/*.json")} - set(state.get("journals", []))
    for _ in range(300):
        for path in (WALK / "team").rglob("local_jobs/*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                continue
            command = Path(f"/proc/{row.get('owner_pid')}/cmdline")
            if row.get("owner_session") and command.exists() and b"basic-execute" in command.read_bytes():
                time.sleep(4)
                os.killpg(row["owner_session"], signal.SIGKILL)
                result = admin.job(pid, job, allowed=("failed", "stopped", "done"))
                note("broken training", result["state"], (result.get("failure") or {}).get("code"))
                return
        time.sleep(.2)
    note("broken training: no worker found", len(seen))


def make_projects(admin):
    make_people(admin)
    main = project(admin, "main", "제어기판 납땜 외관", "classification")
    admin.upload(main, files("sort"), PHOTOS / "sort")
    admin.call("GET", f"/projects/{main}")
    admin.call("PATCH", f"/projects/{main}", json=dict(normalLabel="양품"), headers={"If-Match": admin.etag})
    boxes = project(admin, "boxes", "절삭 판재 표면 불량", "detection")
    for label in ("긁힘", "찍힘"):
        admin.call("POST", f"/projects/{boxes}/labels", json=dict(name=label))
    admin.upload(boxes, files("boxes"), PHOTOS / "boxes")
    for i, photo in enumerate(sorted(admin.photos(boxes), key=lambda p: p["name"])):
        if i in (47, 53, 60, 71, 90):   # 아직 표시하지 않은 사진
            continue
        admin.call("PUT", f"/projects/{boxes}/photos/{photo['id']}/annotation", json=dict(
            revision=photo["revision"], reviewed=True,
            boxes=[dict(id=f"b{k}", **box) for k, box in enumerate(facts["boxes"][photo["name"]])]))
    areas = project(admin, "areas", "판재 긁힘 영역", "segmentation")
    for label in ("긁힘", "찍힘"):
        admin.call("POST", f"/projects/{areas}/labels", json=dict(name=label))
    admin.upload(areas, files("areas"), PHOTOS / "areas")
    good = project(admin, "good", "커넥터 기판 양품만", "anomaly")
    root = PHOTOS / "good-named"
    (root / "good").mkdir(parents=True, exist_ok=True)
    for path in files("good"):
        shutil.copy(path, root / "good" / path.name)
    admin.upload(good, sorted((root / "good").iterdir()), root)
    turned = project(admin, "turned", "클립 방향 확인", "detection")
    admin.call("POST", f"/projects/{turned}/labels", json=dict(name="클립"))
    admin.upload(turned, files("turned"), PHOTOS / "turned")
    import math
    for i, photo in enumerate(sorted(admin.photos(turned), key=lambda p: p["name"])):
        r = facts["turned"][photo["name"]]
        if i > 18:
            continue
        t = math.radians(r["angle"])
        w = abs(math.cos(t)) * r["width"] + abs(math.sin(t)) * r["height"]
        h = abs(math.sin(t)) * r["width"] + abs(math.cos(t)) * r["height"]
        admin.call("PUT", f"/projects/{turned}/photos/{photo['id']}/annotation", json=dict(
            revision=photo["revision"], reviewed=True,
            boxes=[dict(id="b", cls="클립", rotated=r, x=r["cx"] - w / 2, y=r["cy"] - h / 2, w=w, h=h)]))
    try:   # 문자 읽기 모델이 없는 서버에서는 만들 수 없다
        admin.upload(project(admin, "codes", "각인 번호 읽기", "text_reading"), files("codes"), PHOTOS / "codes")
    except RuntimeError as error:
        note("!!", "codes", error)
    project(admin, "long", LONG, "classification")
    broken = project(admin, "broken", "시제품 외관 (학습 중단)", "classification")
    some = [p for label in ("양품", "납땜 뭉침") for p in files("sort/" + label)[:18]]
    admin.upload(broken, some, PHOTOS / "sort")
    admin.call("GET", f"/projects/{broken}")
    admin.call("PATCH", f"/projects/{broken}", json=dict(normalLabel="양품"), headers={"If-Match": admin.etag})
    save()


def day_zero(admin):
    if "broken" not in state:   # 멈춘 자리에서 이어 한다
        make_projects(admin)
    if "approved" not in state:   # run.sh가 파일을 넣어 둔 때에만 쓸 수 있다
        for recipe in ("yolox_tiny", "segnext_t"):
            admin.call("POST", f"/server/pretrained/{recipe}/approval", json=dict(licenceNote="화면 점검용 시험 서버에서만 사용합니다."))
        state["approved"] = "yes"
        save()
    quality, main = Person("quality"), state["main"]
    if "m1" not in state:
        state["m1"] = quality.train(main)
        save()
        quality.designate(main, state["m1"], "초도 양산 확인용. 모든 합격 후보를 사람이 확인합니다.")
    for key in ("good", "boxes", "areas"):
        if "model_" + key in state:
            continue
        try:
            model = quality.train(state[key])
            quality.designate(state[key], model, "시험 운영. 전수 확인을 병행합니다.")
            state["model_" + key] = model
        except RuntimeError as error:
            note("!!", key, error)
        save()
    break_training(admin, state["broken"])


def inspect(person, key, folder, names, bundle=None):
    pid = state[key]
    model = person.call("GET", f"/projects/{pid}")["activeModelId"]
    sent = [("files", (p.name, p.read_bytes(), mimetypes.guess_type(p.name)[0])) for p in names]
    query = f"?bundleId={bundle}" if bundle else ""
    run = person.call("POST", f"/projects/{pid}/models/{model}/inspections/upload{query}", files=sent)["id"]
    row = person.finished(pid, run)
    note("inspected", key, folder, row["state"], json.dumps(row.get("counts"), ensure_ascii=False))
    state.setdefault("runs", {}).setdefault(key, []).append(run)
    save()
    return run


def working_day(admin, day):
    quality, inspector, second = Person("quality"), Person("inspector"), Person("second")
    main = state["main"]
    if day == 4:
        if not any(p["name"].startswith("more-") for p in admin.photos(main)):
            admin.upload(main, files("more"), PHOTOS / "more")
        fixed = [p for p in admin.photos(main) if p["name"].startswith("more-") or p["name"] in
                 [f"board-{297 + i}.jpg" for i in range(4)]]
        fixed = [p for p in fixed if p["label"] != "양품"]
        for p in fixed:
            try:
                quality.call("POST", f"/projects/{main}/photos/move", json=dict(
                    ids=[p["id"]], revisions={p["id"]: p["revision"]}, label="양품", reason="재확인 후 이름표 정정"))
            except RuntimeError as error:   # 모델이 놓친 사진은 혼자 양품으로 바꿀 수 없다
                note("asks another person", p["name"], str(error)[-220:-150])
                quality.call("POST", f"/projects/{main}/label-requests", json=dict(
                    photos=[dict(photoId=p["id"], revision=p["revision"])], proposal=dict(kind="label", label="양품"),
                    reason="핀과 납땜에 이상이 없습니다."))
        state["m2"] = quality.train(main)
        quality.designate(main, state["m2"], "이름표 4장 정정, 양품 40장 추가 후 다시 학습")
        save()
    run = inspect(quality, "main", str(day), files(f"days/{day}"), f"LOT-{1200 + day}")
    waiting = quality.rows(main, run, "&verdict=REVIEW")
    note("waiting", len(waiting), "of", len(quality.rows(main, run)))
    cut = len(waiting) if day < 6 else len(waiting) - 5 if day == 6 else len(waiting) // 3
    half = cut // 2
    wrong = [r["name"] for r in waiting[:half] if facts["truth"][r["name"]] == "NG"][:1] if day == 3 else []
    with ThreadPoolExecutor(2) as both:   # 두 검사자가 나누어 동시에 확인한다
        for done in (both.submit(inspector.review, main, run, waiting[:half], wrong),
                     both.submit(second.review, main, run, waiting[half:cut])):
            done.result()
    if day == 5:
        for label, text in (("납땜 뭉침", "단자 위 납이 둥글게 솟았거나 옆 단자에 닿은 것"), ("외형 손상", "핀이 휘었거나 기판 표면이 긁힌 것")):
            quality.call("PUT", f"/projects/{main}/defect-book/classes", params=dict(cls=label), json=dict(
                definition=text, criteria="맨눈으로 30cm 거리에서 보이면 불량으로 봅니다."))
    if day == 6:
        asked = [p for p in inspector.photos(main) if p["label"] == "외형 손상"][:2]
        inspector.call("POST", f"/projects/{main}/label-requests", json=dict(
            photos=[dict(photoId=p["id"], revision=p["revision"]) for p in asked],
            proposal=dict(kind="label", label="납땜 뭉침"), reason="핀은 곧고 납이 솟아 있습니다."))
        quality.call("PUT", f"/projects/{state['good']}/review/settings", json=dict(secondCheckPercent=100))
    if day == 7:
        for hand in ("keys", "mouse"):
            state["twenty_" + hand] = inspect(quality, "main", hand, files("twenty/" + hand), "LOT-13" + hand[:1].upper())
            state["runs"]["main"].pop()
        state["m3"] = quality.train(main, speed="precise")   # 아직 지정하지 않은 후보
    if day in (2, 5, 7):
        for key, folder in (("good", "good-check"), ("boxes", "boxes-check")):
            if "model_" + key in state:
                inspect(quality, key, folder, files(folder))


def live(admin):
    """The live folder: a camera computer that keeps putting photos in, one of them not readable."""
    try:
        folder = admin.call("POST", "/server/inspection-folders", json=dict(
            name="1라인 카메라 입고", input=str(WALK / "line/in"), output=str(WALK / "line/out"), outputName="1라인 판정 결과"))
        note("folder", folder["id"])
    except RuntimeError as error:
        note("!!", error)
    quality, main = Person("quality"), state["main"]
    model = quality.call("GET", f"/projects/{main}")["activeModelId"]
    state["live"] = quality.call("POST", f"/projects/{main}/models/{model}/inspections/watch",
                                 json=dict(folder="1라인 카메라 입고", quietSeconds=1))["id"]
    for path in files("feed"):
        shutil.copy(path, WALK / "line/in" / path.name)
        time.sleep(.5)
    save()


def save():
    STATE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


day = int(sys.argv[1])
boss = Person("admin")
if day == 0:
    boss.call("PATCH", f"/api/session/users/{boss.id}", json=dict(display_name="최관리"))
    day_zero(boss)
elif day == 8:
    live(boss)
else:
    working_day(boss, day)
save()
note("day", day, "done")
