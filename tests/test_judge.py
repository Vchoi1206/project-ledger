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
