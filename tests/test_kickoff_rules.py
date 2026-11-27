# AI 초안, 검토: 최다정 (2026-11-27)
# 착수 초안 검사 규칙: 필수 역할 누락은 실패, 부하 상위 10% 포함은 경고
from kickoff.rules import check, busy_people

LOAD = [{"person_id": i, "est_hours": h} for i, h in
        [(1, 90), (2, 50), (3, 40), (4, 30), (5, 30), (6, 20), (7, 20), (8, 10), (9, 10), (10, 5)]]


def draft(members, type_code="event"):
    return {"name": "가상 행사", "type_code": type_code, "members": members}


def test_missing_pm_fails():
    r = check(draft([{"person_id": 2, "role": "member"}], "regular"), LOAD)
    assert not r["ok"] and r["errors"] == ["필수 역할 누락: pm"]


def test_event_needs_two_members():
    r = check(draft([{"person_id": 2, "role": "pm"}, {"person_id": 3, "role": "member"}]), LOAD)
    assert r["errors"] == ["필수 역할 부족: member 1명 / 필요 2명"]


def test_urgent_only_needs_pm():
    assert check(draft([{"person_id": 2, "role": "pm"}], "urgent"), LOAD)["ok"]


def test_top10_percent_is_warning_not_error():
    d = draft([{"person_id": 1, "role": "pm"}, {"person_id": 2, "role": "member"},
               {"person_id": 3, "role": "member"}])
    r = check(d, LOAD)
    assert r["ok"] and r["warnings"] == ["부하 상위 10% 포함: person 1 (90.0시간)"]


def test_busy_people_boundary():
    assert busy_people(LOAD) == {1: 90}                 # 10명 → 1명
    assert busy_people(LOAD[:3]) == {1: 90}             # 3명이어도 최소 1명 (올림)
    assert busy_people([]) == {}
    assert busy_people([{"person_id": 1, "est_hours": 0}]) == {}  # 0시간은 바쁜 게 아님


def test_same_person_twice_fails():
    d = draft([{"person_id": 2, "role": "pm"}, {"person_id": 2, "role": "member"},
               {"person_id": 3, "role": "member"}], "regular")
    assert "중복 인원: person 2" in check(d, LOAD)["errors"]
