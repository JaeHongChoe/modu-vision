"""Seed against the old installation, then compare against the upgraded installation.

Run with the installation's backend Python and repository on PYTHONPATH. The
data folder and snapshot belong in an isolated, disposable test directory.
"""

import argparse
import csv as csv_module
import io
import json
import os
from pathlib import Path

from fastapi.testclient import TestClient


def reason_wording_removed(text):
    """The result CSV with the reason sentence reduced to present or absent.

    A release may reword the sentence it prints for a reason; the reason code itself is compared through
    the verdict rows, so only the wording is left out here and every other column still has to match.
    """
    rows = list(csv_module.reader(io.StringIO(text)))
    if not rows or "사유" not in rows[0]:
        return text
    column = rows[0].index("사유")
    for row in rows[1:]:
        if len(row) > column and row[column]:
            row[column] = "(사유)"
    out = io.StringIO()
    csv_module.writer(out, lineterminator="\r\n").writerows(rows)
    return out.getvalue()


def installation_zone():
    """The zone name the new installation writes in CSV time headings, computed without its code."""
    from datetime import timezone
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    site = (os.environ.get("MV_TIMEZONE") or "").strip()
    if site:
        try:
            return ZoneInfo(site).key
        except (ValueError, ZoneInfoNotFoundError):
            pass
    from backend.api.v2.operation_time import server_zone

    zone = server_zone()
    return "UTC" if zone == timezone.utc else getattr(zone, "key", None) or str(zone)


def expected_trial_csv(text, task, row, sorting):
    """Predict the expanded report from the old installation alone, before upgrading it."""
    header, cells = list(csv_module.reader(io.StringIO(text)))
    assert header[:10] == ["번호", "사진", "모델 분류", "확신도", "점수", "자동 판정", "사유", "수정 판정", "검토자", "검토 시각"]
    assert header[10:] in ([], ["자동 합격 기준", "자동 합격 예외 사유"])
    assert len(header) == len(cells) and cells[1] == row["name"]
    assert not row.get("processingError") and not row.get("needsReview") and not row.get("decision")
    if row["verdict"] is None:
        # Category-only trials used to leave the verdict cell empty. The new
        # report must repeat exactly the original category with its prefix.
        assert task == "classification" and not cells[5] and cells[2] == row["prediction"]
        cells[5] = "분류 · " + cells[2]
    else:
        assert cells[5] == {"REVIEW": "재검", "OK": "합격", "NG": "불합격"}[row["verdict"]]
    # What was said at the time stands beside the verdict of now only where they differ, and so does the reason a pass
    # is none any more: here nobody decided anything. An inspection that only sorts by kind has no verdict to stop.
    recorded, stopped = ([], []) if sorting else (["당시 판정"], ["지금 합격으로 내보내지 않는 이유"])
    header[10:10] = ["현재 판정", "재검토 사유", "검사 구분"]
    # The review time column names the zone it is shown in (stored times stay UTC). Without a reader's zone
    # the new installation uses its own zone, which this process shares (same TZ / MV_TIMEZONE).
    cells[10:10] = [cells[5], "", "비운영 검사 · 현장 판정 아님"]
    if task in ("detection", "segmentation"):
        column, field = ("검출 박스 수", "boxes") if task == "detection" else ("분할 영역 수", "regions")
        header.append(column)
        assert not row.get("truncated") and isinstance(row[field], list)
        cells.append(str(len(row[field])))
    header.extend([*recorded, *stopped, f"검토 시각({installation_zone()})"])
    cells.extend([""] * (len(recorded) + len(stopped)) + [cells[9]])
    out = io.StringIO()
    csv_module.writer(out, lineterminator="\r\n").writerows([header, cells])
    return out.getvalue()


def run(data, snapshot, seed, expect_undesignated=False, *, expanded_trial_csv=False):
    for variable, folder in (
        ("VISION_AI_STUDIO_USER_DATA_DIR", "state"),
        ("MODU_FLOW_TEMPLATE_DIR", "flows"),
        ("MODU_SPLIT_MANIFEST_DIR", "splits"),
        ("MODU_THUMBNAIL_CACHE_DIR", "thumbs"),
    ):
        os.environ[variable] = str(data / folder)

    from backend.main import create_app
    from backend.tests.test_api_v2 import folder_drop, png, wait
    from backend.tests.test_inspection_runs import terminal
    from backend.tests.test_api_v2_segmentation import sample

    app = create_app(project_dir=str(data / "projects"))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "smoke"
    photo = ("sample.png", png(dot=200), "image/png")
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        def require(response):
            response.raise_for_status()
            return response.json()

        if seed:
            projects = []
            for name, task, options in (
                ("합성 양불", "classification", {"normalLabel": "OK"}),
                ("합성 종류", "classification", {}),
                ("합성 검출", "detection", {}),
                ("합성 분할", "segmentation", {}),
                ("합성 이상", "anomaly", {}),
            ):
                project = require(api.post("/api/v2/projects", json={
                    "name": name, "task": task, **options,
                }))["id"]
                base = f"/api/v2/projects/{project}"
                if task == "classification":
                    files, form = folder_drop(labels=("OK", "NG") if options else ("A", "B"))
                elif task in ("detection", "segmentation"):
                    files = [part for i in range(16) for part in sample(i)]
                    form = None
                else:
                    files, form = folder_drop(labels=("good", "defect"), per_label=2)
                job = require(api.post(base + "/imports", files=files, data=form))["id"]
                assert wait(api, project, job)["state"] == "done"
                if task == "anomaly":
                    projects.append({"base": base})
                    continue
                model = require(api.post(base + "/training", json={"speed": "fast"}))["id"]
                done = wait(api, project, model, timeout=480)
                assert done["state"] == "done", done
                model_url = base + "/models/" + model
                receipt = require(api.post(model_url + "/inspections/upload", files={"files": photo}))
                if expanded_trial_csv:
                    assert receipt["trial"] is True
                inspection = receipt["id"]
                inspection_url = base + "/inspections/" + inspection
                result = terminal(api, inspection_url)
                assert result["state"] == "completed", result
                dense_model = task in ("detection", "segmentation")
                if dense_model:
                    from backend.api.routes_project import _load_project_unfenced
                    from backend.api.v2 import store
                    loaded = _load_project_unfenced(next((data / "projects").glob(f"*-{project}")))
                    with store.transaction(loaded) as state:
                        state["activeModelId"] = model
                projects.append({"base": base, "inspection": inspection_url, "model": model_url,
                                 "unapprovedModel": dense_model})
        else:
            expected = json.loads(snapshot.read_text(encoding="utf-8"))
            projects = expected["projects"]

        evidence = []
        for paths in projects:
            base = paths["base"]
            if expect_undesignated and paths.get("unapprovedModel"):
                assert require(api.get(base))["activeModelId"] is None
                operating = require(api.get(base + "/operations-status"))
                assert operating["designationRemoval"]
                assert "designation_removed" in operating["storageIssues"]
            listing = require(api.get(base + "/photos"))
            assert listing["items"], base
            item = {"photos": [[row["id"], row["name"]] for row in listing["items"]]}
            if model_url := paths.get("model"):
                prediction = require(api.post(model_url + "/predict", files={"file": photo}))
                item["prediction"] = {key: prediction.get(key) for key in
                                      ("prediction", "confidence", "verdict", "verdictAtThreshold", "boxes", "regions")}
                assert prediction.get("prediction") or prediction.get("verdict"), prediction
                inspection_url = paths["inspection"]
                rows = require(api.get(inspection_url + "/photos"))["items"]
                assert len(rows) == 1, rows
                item["verdicts"] = [{key: row.get(key) for key in
                                     ("name", "prediction", "confidence", "verdict", "reason",
                                      "decision", "decisionRevision")} for row in rows]
                csv = api.get(inspection_url + "/results.csv")
                csv.raise_for_status()
                item["csv"] = reason_wording_removed(csv.content.decode("utf-8-sig"))
                if seed and expanded_trial_csv:
                    project = require(api.get(base))
                    item["csv"] = expected_trial_csv(item["csv"], project["task"], rows[0],
                                                     project["task"] == "classification" and not project.get("normalLabel"))
                created = require(api.get(inspection_url))["createdAt"]
                records = require(api.get(base + "/decisions", params={"start": created[:10]}))["items"]
                item["records"] = [{key: row.get(key) for key in
                                    ("name", "verdict", "reason", "modelId", "recordedAt")} for row in records]
            evidence.append(item)
        if seed:
            snapshot.write_text(json.dumps({"projects": projects, "evidence": evidence}, ensure_ascii=False),
                                encoding="utf-8")
        else:
            differences = [
                (index, key, before.get(key), now.get(key))
                for index, (now, before) in enumerate(zip(evidence, expected["evidence"]))
                for key in sorted(set(now) | set(before)) if now.get(key) != before.get(key)
            ]
            for index, key, before, now in differences:
                print(f"project {index} {key} differs:\n  before: {before!r}\n  after:  {now!r}")
            assert not differences and len(evidence) == len(expected["evidence"]), f"{len(differences)} differences"
        print(f"{len(projects)} projects, {sum('prediction' in item for item in evidence)} prediction/CSV comparisons")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("seed", "compare"))
    parser.add_argument("data", type=Path)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--expect-undesignated", action="store_true")
    parser.add_argument("--expanded-trial-csv", action="store_true",
                        help="When seeding the old installation, include the expected new trial columns.")
    args = parser.parse_args()
    if args.expanded_trial_csv and args.action != "seed":
        parser.error("--expanded-trial-csv must run before upgrade")
    run(args.data.resolve(), args.snapshot, args.action == "seed", args.expect_undesignated,
        expanded_trial_csv=args.expanded_trial_csv)
