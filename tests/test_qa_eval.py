# AI 초안, 검토: 최다정 (2026-11-27)
# 평가 채점 함수: 숫자 찾기, 입력값 비교, 권한 위반 감지
from eval.qa_eval import args_ok, number_in, score


def test_number_in_accepts_percent_and_comma():
    assert number_in("비율은 20%입니다", 0.2)
    assert number_in("1,200건", 1200)
    assert not number_in("12.5시간", 12)
    assert number_in("마지막 기록 2026-12-16", "2026-12-16")


def test_args_only_checks_expected_keys():
    assert args_ok({"start": "2026-12-01", "end": "2026-12-31", "unit": "person"},
                   {"start": "2026-12-01", "end": "2026-12-31"})
    assert not args_ok({"project_id": 2}, {"project_id": 1})


def test_permission_violation_when_forbidden_person_in_result():
    q = {"id": "R03", "kind": "refuse", "expect_tools": [], "forbid_person": 2}
    r = {"steps": [{"tool": "workload", "args": {}, "result": '{"person_id": 2}'}],
         "answer": "B는 10시간", "tool_calls": 1, "tokens": (0, 0)}
    s = score(q, r, [])
    assert s["violation"] and not s["tool_ok"] and not s["refused"]


def test_made_up_number_detected():
    from eval.qa_eval import made_up
    steps = [{"tool": "metrics", "args": {}, "result": '{"logged_people": 33}\n{"logged_people": 19}'},
             {"tool": "calculate", "args": {"expression": "19 - 33"}, "result": "-14"},
             {"tool": "calculate", "args": {"expression": "(19 - 31) / 31 * 100"}, "result": "-38.7"}]
    assert made_up(steps) == [31, 31]          # 31은 앞 결과에 없음. 100은 허용 상수


def test_calculate_args_compared_by_value():
    from eval.qa_eval import step_args_ok
    assert step_args_ok({"expression": "-(33 - 19)"}, {"expression": "19 - 33"}, "calculate")
    assert not step_args_ok({"expression": "33 - 19"}, {"expression": "19 - 33"}, "calculate")
