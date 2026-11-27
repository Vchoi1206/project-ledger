# AI 초안, 검토: 최다정 (2026-11-27)
# LLM 답 검증: 형식이 틀리거나 후보 밖 ID면 저장하지 않는다
import json

import pytest

from ai.judge import validate

OK = {"project_ids": [3], "category": "meeting", "confidence": 0.8, "reason": "날짜"}


def test_valid_answer():
    res, err = validate(json.dumps(OK), [1, 2, 3])
    assert err is None and res["project_ids"] == frozenset({3})


def test_empty_list_means_no_project():
    res, _ = validate(json.dumps(OK | {"project_ids": []}), [1, 2, 3])
    assert res["project_ids"] == frozenset()


@pytest.mark.parametrize("text, why", [
    ("말로 답함", "JSON이 아님"),
    (None, "JSON이 아님"),                                       # 호출 실패
    (json.dumps(OK | {"project_ids": [99]}), "후보에 없는 ID"),   # 지어낸 ID
    (json.dumps(OK | {"confidence": 1.5}), "confidence 범위"),
    (json.dumps(OK | {"category": "dance"}), "분류 코드"),
    (json.dumps({k: v for k, v in OK.items() if k != "reason"}), "칸이 다름"),
])
def test_invalid_answers_rejected(text, why):
    res, err = validate(text, [1, 2, 3])
    assert res is None and err.startswith(why)


def test_candidates_only_active_and_member():
    # ADR 011: 그날 진행 중(종료 후 3주 포함) + 작성자 명단
    from datetime import date
    from ai.context import World
    p = lambda i, s, e: dict(id=i, name=f"2024 행사{i}", start=date.fromisoformat(s), end=date.fromisoformat(e),
                             base=f"P{i}", year=2024, type="event")
    data = dict(projects=[p(1, "2024-04-01", "2024-05-16"), p(2, "2024-04-21", "2024-06-27"),
                          p(3, "2024-01-01", "2024-02-01")],
                members=[(1, 7, date(2024, 4, 1), date(2024, 5, 16), "PM"),
                         (3, 7, date(2024, 1, 1), date(2024, 2, 1), "member"),
                         (2, 8, date(2024, 4, 21), date(2024, 6, 27), "PM")],
                persons=[(7, "A", None), (8, "B", None)])
    w = World(data)
    assert [c["id"] for c in w.candidates(date(2024, 5, 1), 7)] == [1]      # 2는 명단에 없음, 3은 끝남
    assert [c["id"] for c in w.candidates(date(2024, 6, 5), 7)] == [1]      # 종료 후 3주 안
    assert w.candidates(date(2024, 6, 7), 7) == []                          # 3주 지남


def test_reused_batch_not_logged_again(tmp_path, monkeypatch):
    # 같은 일괄 처리 결과를 다시 받으면 비용을 또 적지 않는다 (11/27 중복 기록 513원)
    import ai.llm as llm
    monkeypatch.setattr(llm, "COST_LOG", tmp_path / "cost.csv")
    model = "gpt-6.2-sol"
    assert llm.log_cost("x", model, "batch", 300, 1000, 100) > 0
    assert llm.log_cost("x", model, "batch", 300, 1000, 100, reused=True) == 0.0
    assert len((tmp_path / "cost.csv").read_text().splitlines()) == 2   # 머리줄 + 첫 실행 1줄
