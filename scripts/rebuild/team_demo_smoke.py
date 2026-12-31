"""Run generated-photo acceptance against a running HTTPS team installation."""

import argparse
import io
import math
import time
import uuid
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont


def image(index, task):
    out = io.BytesIO()
    sample = Image.new("RGB", (160, 96), (24 + index, 31, 42))
    draw = ImageDraw.Draw(sample)
    angle = index * 5 - 80
    a = math.radians(angle)
    corners = [(80 + x * math.cos(a) - y * math.sin(a),
                48 + x * math.sin(a) + y * math.cos(a))
               for x, y in [(-30, -8), (30, -8), (30, 8), (-30, 8)]]
    if task == "text_reading":
        draw.rectangle((0, 0, 160, 96), fill="white")
        draw.text((12, 26), "AB1234", font=ImageFont.load_default(size=32), fill="black")
    elif task == "oriented":
        draw.polygon(corners, fill="white")
    elif index % 2 or task == "segmentation":
        draw.rectangle((30, 28, 90, 62), fill="orange")
    sample.save(out, "PNG")
    return (f"photo-{index}.png", out.getvalue(), "image/png")


def call(api, method, path, **kwargs):
    response = api.request(method, path, timeout=120, **kwargs)
    if not response.ok:
        raise RuntimeError(f"{method} {response.request.path_url}: {response.status_code} {response.text[:1000]}")
    return response.json() if "json" in response.headers.get("Content-Type", "") else response.content


def wait(api, base, job):
    deadline = time.monotonic() + 480
    while time.monotonic() < deadline:
        result = call(api, "GET", f"{base}/jobs/{job['id']}")
        if result["state"] == "done":
            return result
        if result["state"] in ("failed", "stopped"):
            raise RuntimeError(f"job {job['id']}: {result.get('error') or result}")
        time.sleep(2)
    print("TIMED OUT", result.get("waitReason"), result.get("stage"), flush=True)
    call(api, "POST", f"{base}/jobs/{job['id']}/cancel")
    raise TimeoutError(f"cancel requested for {job['id']}")


def png_result(api, origin, value):
    if value.startswith("data:image/png;base64,"):
        import base64
        value = base64.b64decode(value.split(",", 1)[1])
    else:
        value = call(api, "GET", origin + value)
    assert value.startswith(b"\x89PNG")


def exercise(api, origin, base, family, model):
    task = {"patch": "classification", "synthetic": "classification", "oriented": "detection",
            "enhancement": "image_enhancement", "ocr": "text_reading"}.get(family, family)
    catalogue = call(api, "GET", base + "/training/catalogue")
    entries = catalogue["models"]
    print("CATALOGUE", task, [(m.get("id") or m["model"], m["engineAvailable"], m["pretrainedAvailable"],
                              m["trainable"], m.get("detectors")) for m in entries], flush=True)
    assert entries, f"{task}: empty training catalogue"
    if family == "ocr":
        assert all(all(m["detectors"].values()) for m in entries)
        assert entries[0]["trainable"]
    if family in ("classification", "detection", "segmentation", "anomaly", "oriented", "patch"):
        model = model or catalogue["default"]
        selected = next((entry for entry in entries if entry["model"] == model), None)
        assert selected and selected["trainable"], f"{task}: requested model {model} cannot train"
    files = [image(i, "text_reading" if family == "ocr" else family)
             for i in range(32 if family == "oriented" else 1 if family in ("ocr", "enhancement") else 20)]
    upload = [("files", item) for item in files]
    data = {}
    if family == "anomaly":
        data["label"] = "good"
    if family in ("classification", "patch", "synthetic"):
        data["relativePaths"] = [f"data/{'NG' if i % 2 else 'OK'}/{item[0]}" for i, item in enumerate(files)]
    if family in ("detection", "oriented"):
        call(api, "POST", base + "/labels", json={"name": "part"})
    if family == "segmentation":
        import json
        for item in files:
            annotation = dict(imagePath=item[0], imageWidth=160, imageHeight=96,
                              shapes=[dict(label="pit", points=[[30, 28], [90, 28], [90, 62], [30, 62]],
                                           shape_type="polygon")])
            upload.append(("files", (item[0][:-4] + ".json", json.dumps(annotation), "application/json")))
    wait(api, base, call(api, "POST", base + "/imports", files=upload, data=data))
    photos = call(api, "GET", base + "/photos")["items"]
    if family in ("patch", "synthetic"):
        seen = api.request("GET", base, timeout=120).headers["etag"]
        call(api, "PATCH", base, json={"normalLabel": "OK"}, headers={"If-Match": seen})
    if family in ("oriented", "detection"):
        from backend.engine.oriented_geometry import RotatedBox
        for photo in photos:
            i = int(photo["name"][6:-4])
            if family == "oriented":
                r = RotatedBox(cx=80, cy=48, width=60, height=16, angle=i * 5 - 80)
                box = dict(rotated=r.model_dump(), **dict(zip(("x", "y", "w", "h"), r.envelope())))
            else:
                box = dict(x=30, y=28, w=60, h=34)
            call(api, "PUT", f"{base}/photos/{photo['id']}/annotation",
                 json=dict(revision=0, reviewed=True, boxes=[dict(box, cls="part", id="scene")]))
    if family == "synthetic":
        for photo in photos:
            if photo.get("label") == "OK":
                response = api.post(base + "/synthetic", json=dict(photoId=photo["id"], options=dict(size=[8, 12])))
                if response.ok:
                    png_result(api, origin, response.json()["maskUrl"])
                    return
        raise RuntimeError("no synthetic preview accepted")
    if family == "enhancement":
        for method in ("denoise", "realesrnet"):
            preview = call(api, "POST", base + "/enhancement/preview",
                           json=dict(photoId=photos[0]["id"], recipe=dict(method=method, name=method)))
            png_result(api, origin, preview["enhancedUrl"])
        return
    if family == "ocr":
        for detector, recognizer in (("mobile", "mobile"), ("server", "server")):
            reader = call(api, "POST", base + "/ocr/readers", json=dict(
                referencePhotoId=photos[0]["id"], detector=detector, recognizer=recognizer,
                regions=[dict(box=[0, 0, 160, 96], rule=dict(expected="AB1234"))]))
            result = call(api, "POST", base + "/models/" + reader["modelId"] + "/predict",
                          files={"file": files[0]})
            assert result["readings"]
            print(detector, [(read["text"], read["verdict"]) for read in result["readings"]], flush=True)
        return
    options = dict(model=model)
    if family == "patch":
        options.update(patchSize=128, stride=64, epochs=1, splitRatios=[.6, .2, .2])
    elif family != "anomaly":
        options["epochs"] = 1
    if family == "oriented":
        options["inputSize"] = 384 if model == "rfdetr_nano_obb" else 320
        options["splitRatios"] = [.5, .5, 0]
    if family == "detection":
        options.update(inputSize=320, batchSize=2)
    if family == "segmentation":
        options.update(inputSize=256, batchSize=2)
    job = wait(api, base, call(api, "POST", base + "/training", json=dict(speed="fast", advanced=options)))
    model_url = base + "/models/" + job["modelId"]
    call(api, "GET", model_url + "/results")
    result = call(api, "POST", model_url + "/predict", files={"file": files[1]})
    print("TRAINED", model, "verdict", result.get("verdict"), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("data", type=Path)
    parser.add_argument("--admin", default="admin")
    parser.add_argument("families", nargs="*", default=["classification", "detection", "segmentation", "anomaly",
        "patch:patch_resnet18", "ocr", "oriented:oriented_yolox_tiny", "oriented:rfdetr_nano_obb",
        "synthetic", "enhancement"])
    args = parser.parse_args()
    failed = False
    with requests.Session() as session:
        session.trust_env = False
        session.verify = str(args.data / "tls/server.crt")
        session.headers["Origin"] = args.origin
        call(session, "POST", args.origin + "/api/session/login",
             json=dict(username=args.admin, password=(args.data / "admin-password").read_text(encoding="utf-8").strip()))
        session.headers["X-CSRF-Token"] = session.cookies["__Host-mv-csrf"]
        assert call(session, "GET", args.origin + "/api/session/me")["administrator"]
        for choice in args.families:
            family, _, model = choice.partition(":")
            task = {"patch": "classification", "synthetic": "classification", "oriented": "detection",
                    "enhancement": "image_enhancement", "ocr": "text_reading"}.get(family, family)
            base = None
            try:
                project = call(session, "POST", args.origin + "/api/v2/projects",
                               json=dict(name=f"deployment-smoke-{choice}-{uuid.uuid4().hex[:8]}", task=task))
                base = args.origin + "/api/v2/projects/" + project["id"]
                exercise(session, args.origin, base, family, model)
                print("PASS", choice, flush=True)
            except Exception as error:
                failed = True
                print("FAIL", choice, str(error), flush=True)
            finally:
                if base:
                    try:
                        call(session, "DELETE", base)
                    except RuntimeError as error:
                        failed = True
                        print("CLEANUP", error, flush=True)
        call(session, "POST", args.origin + "/api/session/logout")
    raise SystemExit(int(failed))


if __name__ == "__main__":
    main()
