# AI 초안, 검토: 최다정 (2026-11-26)
# 생성기가 명세대로, 같은 시드면 같게, 정답이 기록과 어긋나지 않게 만드는지 확인한다.
import random
import sqlite3
from datetime import date, timedelta

import pytest

from data.generator import aliases as A
from data.generator.generate import generate, stats, write_db
from data.generator.logs import WRAPUP_DAYS
from data.generator.world import build_projects


@pytest.fixture(scope="module")
def small():
    return generate(seed=7, start="2026-09-01", end="2026-12-31")


@pytest.mark.parametrize("fn, official, expected", [
    (A.drop_year, "2026 AI 컨퍼런스", "AI 컨퍼런스"),
    (A.spelling, "2026 전직원 하반기 워크숍", "2026 전직원 하반기 워크샵"),
    (A.spacing, "2026 수료식", "2026수료식"),
    (A.synonym, "2026 수료식", "2026 수료 행사"),
    (A.core_words, "2026 전직원 하반기 워크숍", "하반기 워크숍"),
    (A.short_name, "2026 AI 컨퍼런스", "AI컨"),
    (A.swap_order, "2026 전직원 하반기 워크숍", "2026 하반기 전직원 워크숍"),
    (A.eng_kor, "2026 AI 컨퍼런스", "2026 에이아이 컨퍼런스"),
    (A.bracket, "2026 수료식", "[수료식]"),
    (A.cohort, "2026 수료식", "5기 수료식"),
])
def test_alias_patterns_match_spec_examples(fn, official, expected):
    assert fn(official) == expected  # 명세 3장 예시 그대로


def test_pattern_returns_none_when_not_applicable():
    assert A.cohort("2026 AI 컨퍼런스") is None   # 기수가 없는 프로젝트
    assert A.core_words("2026 수료식") is None     # 단어가 하나뿐


def test_same_seed_same_data(small):
    again = generate(seed=7, start="2026-09-01", end="2026-12-31")
    assert again["logs"] == small["logs"]
    assert generate(seed=8, start="2026-09-01", end="2026-12-31")["logs"] != small["logs"]


def test_project_counts_by_type():
    types = [p["type"] for p in build_projects()]
    assert {t: types.count(t) for t in set(types)} == \
        {"event": 8, "regular": 12, "routine": 50, "urgent": 8}


def test_at_least_three_overlapping_pairs_share_a_word():
    # 명세 1장: 같은 별칭을 쓸 만한 프로젝트 중 3쌍 이상은 기간이 겹친다 (R-02)
    ps = [p for p in build_projects() if p["type"] != "routine"]
    pairs = [(a, b) for a in ps for b in ps if a["id"] < b["id"]
             and a["start"] <= b["end"] and b["start"] <= a["end"]
             and set(a["base"].split()) & set(b["base"].split())]
    assert len(pairs) >= 3


def test_project_lines_only_by_members_on_that_day(small):
    # 명세 7장: 프로젝트 줄은 그날 참여 중인 사람만 (마무리는 종료 뒤 21일까지)
    windows = {}
    for pid, person, s, e, _ in small["members"]:
        windows.setdefault((pid, person), []).append((s, e + timedelta(days=WRAPUP_DAYS)))
    log = {lid: (person, date.fromisoformat(day)) for lid, person, day, _ in small["logs"]}
    for a in small["answers"]:
        if not a["project_ids"] or "relative" in a["modifiers"]:
            continue  # 작년도 프로젝트를 말하는 줄은 참여 기간 밖이 정상
        person, day = log[a["log_id"]]
        for pid in map(int, a["project_ids"].split(";")):
            assert any(s <= day <= e for s, e in windows[(pid, person)])


def test_every_department_member_has_a_routine_each_year(small):
    # 명세 7장 예외: 과 소속은 해마다 상시 업무 하나 (기관장·직속 3명만 제외)
    routine_ids = {p["id"]: p["year"] for p in small["projects"] if p["type"] == "routine"}
    has = {(person, routine_ids[pid]) for pid, person, *_ in small["members"] if pid in routine_ids}
    for person, *_ in small["persons"][3:]:
        assert all((person, y) in has for y in (2024, 2025, 2026))


def test_common_lines_have_no_project(small):
    for a in small["answers"]:
        assert (a["line_kind"] == "common") == (a["project_ids"] == "")


def test_every_line_appears_in_raw_text(small):
    raw = {lid: text for lid, _, _, text in small["logs"]}
    for a in small["answers"]:
        assert a["line_text"] in raw[a["log_id"]]


def test_db_loads_with_foreign_keys(small, tmp_path):
    write_db(small, tmp_path / "t.db")
    con = sqlite3.connect(tmp_path / "t.db")
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    assert con.execute("SELECT COUNT(*) FROM worklogs").fetchone()[0] == len(small["logs"])


def test_typo_changes_text():
    rng = random.Random(0)
    assert all(A.typo("AI 컨퍼런스", rng) != "AI 컨퍼런스" for _ in range(50))


@pytest.fixture(scope="module")
def full():
    return generate(seed=42)  # 3년 전체 (약 3초)


@pytest.mark.parametrize("key, target, tol", [
    ("kind:official", 0.015, 0.01), ("kind:alias", 0.43, 0.02),   # 상시 업무는 연도 없이 씀 (알려진 문제 1)
    ("kind:noname", 0.25, 0.02), ("kind:common", 0.30, 0.02),       # 명세 8장
    ("mod:typo", 0.05, 0.015), ("mod:multi", 0.05, 0.015),
    ("mod:wrapup", 0.05, 0.015), ("mod:relative", 0.03, 0.015),     # 명세 4장
])
def test_ratios_close_to_spec(full, key, target, tol):
    _n, ratios = stats(full["answers"])
    assert abs(ratios.get(key, 0) - target) <= tol


def test_routine_actions_do_not_contain_project_names():
    # 동작 이름이 다른 프로젝트 이름과 같으면 매칭이 엉뚱한 프로젝트로 간다 ("민원 응대" 사고)
    from data.generator import catalog as C
    bases = set(C.ROUTINES) | {b for b, *_ in C.ANNUAL} | {b for b, *_ in C.ONE_OFF}
    for tasks in C.ROUTINE_TASKS.values():
        for task, _cat in tasks:
            assert not any(b in task for b in bases), task
