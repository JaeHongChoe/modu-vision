"""A failed candidate of an automatic training is explained like a failed training (sellability review 5, row 2).

The worker's raw text (exception name, internal log file) stays in the detail that only administrators receive.
"""
from __future__ import annotations

from backend.api.v2 import search_jobs, training_history

RAW = "RuntimeError: getitune 학습 엔진이 오류로 끝났습니다 (종료 코드 1). 자세한 내용은 학습 작업 폴더의 local_worker.log에 있습니다."


def entry():
    return {"last_state": "failed", "runs": 2, "maxRuns": 2, "automatic": True, "error": RAW,
            "created_at": 1_000.0, "finished_at": 1_060.0,
            "candidates": [{"options": {}, "jobId": "job_a", "state": "failed", "error": RAW},
                           {"options": {"augmentation": "strong"}, "jobId": None, "state": "queued"}]}


def test_a_failed_candidate_gets_the_short_cause_and_keeps_its_detail_for_administrators():
    saved = entry()
    view = search_jobs.view({"id": "p"}, "job_search", saved)
    failed, queued = view["candidates"]
    assert failed["failure"] == {"code": "unknown", "detail": RAW}
    assert "failure" not in queued
    # The view is a copy: the saved plan keeps only what the worker wrote.
    assert "failure" not in saved["candidates"][0]

    admin = training_history.visible_job({**view, "kind": "search"}, {"administrator": True})
    assert admin["candidates"][0]["failure"]["detail"] == RAW

    member = training_history.visible_job({**view, "kind": "search"}, {"administrator": False})
    assert "error" not in member and "error" not in member["candidates"][0]
    assert member["candidates"][0]["failure"] == {"code": "unknown", "detail": None}


def test_engine_exit_codes_are_explained_without_server_folders():
    explained = training_history.explain(RAW)
    assert explained["code"] == "unknown"
    assert explained["detail"] == RAW
    killed = training_history.explain("학습 엔진이 강제 종료되었습니다 (종료 코드 -9). 메모리가 부족했을 가능성이 높습니다.")
    assert killed["code"] == "worker_stopped"
    assert "원인을 알 수 없습니다" in killed["detail"] and "메모리" not in killed["detail"]


def test_the_engine_message_uses_the_product_ending():
    from pathlib import Path
    source = Path(search_jobs.__file__).parents[2] / "engine" / "getitune_adapter.py"
    text = source.read_text(encoding="utf-8")
    assert "확인하세요" not in text
    assert "학습 엔진이 오류로 끝났습니다 (종료 코드" in text
