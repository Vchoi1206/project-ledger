# AI 초안, 검토: 최다정 (2026-11-27)
# 규칙 엔진 경계값: 기간 시작일·종료일 당일, 종료 뒤 21일, 기간 겹침(R-02), 한 줄 두 이름
from datetime import date

import pytest

from core.category import classify
from core.rules import Matcher, norm


def P(i, name, start, end, typ="regular"):
    return dict(id=i, name=name, base=name.split(" ", 1)[1], year=int(name[:4]), type=typ,
                start=date.fromisoformat(start), end=date.fromisoformat(end))


PROJECTS = [P(1, "2026 전직원 하반기 워크숍", "2026-11-01", "2026-12-20"),
            P(2, "2027 전직원 상반기 워크숍", "2026-12-10", "2027-02-23"),
            P(3, "2025 전직원 하반기 워크숍", "2025-11-01", "2025-12-20"),
            P(4, "2026 AI 컨퍼런스", "2026-07-15", "2026-10-13", "event"),
            P(5, "2027 AI 컨퍼런스", "2026-10-01", "2027-01-30", "event")]  # 4와 기간 겹침
MEMBERS = [(1, 9, date(2026, 11, 1), date(2026, 12, 20), "member"),
           (4, 9, date(2026, 7, 15), date(2026, 10, 13), "member")]


@pytest.fixture
def m():
    return Matcher(PROJECTS, MEMBERS)


def test_norm():
    assert norm("[수료식] 리허설") == "수료식리허설"


@pytest.mark.parametrize("day, expected", [
    ("2026-11-01", {1}),      # 시작일 당일
    ("2026-12-09", {1}),
    ("2026-12-21", {1}),      # 종료 다음 날 → 마무리 기간
])
def test_date_rule_boundaries(m, day, expected):
    r = m.match("하반기 워크숍 장소 답사", date.fromisoformat(day), 9)
    assert r.project_ids == frozenset(expected)


def test_overlap_two_candidates_is_unresolved(m):
    # 10/5: "AI 컨퍼런스"는 2026(4)·2027(5) 둘 다 진행 중 → R-02 사람에게
    r = m.match("AI 컨퍼런스 견적 요청", date(2026, 10, 5), 9)
    assert r.project_ids is None and set(r.candidates) == {4, 5}


def test_wrapup_window_ends_after_21_days(m):
    assert m.match("하반기 워크숍 결산", date(2027, 1, 10), 9).project_ids == frozenset({1})
    assert m.match("하반기 워크숍 결산", date(2027, 1, 11), 9).project_ids is None


def test_last_year_expression(m):
    r = m.match("작년도 전직원 하반기 워크숍 명단 정리", date(2026, 3, 2), 9)
    assert r.project_ids == frozenset({3})


def test_two_names_in_one_line(m):
    r = m.match("2026 AI 컨퍼런스·하반기 워크숍 공통 견적 요청", date(2026, 11, 2), 9)
    assert r.project_ids == frozenset({1, 4})


def test_only_one_of_two_names_known_is_unresolved(m):
    r = m.match("AI컨·하반기 워크숍 공통 견적 요청", date(2026, 11, 2), 9)
    assert r.project_ids is None


def test_common_work_is_no_project(m):
    assert m.match("주간보고서 작성", date(2026, 11, 2), 9).project_ids == frozenset()


def test_member_rule_single_active(m):
    # 11/5: 컨퍼런스(10/13 종료)의 마무리 21일도 지나서 참여 프로젝트는 워크숍 하나
    assert m.match("리허설 진행", date(2026, 11, 5), 9).project_ids == frozenset({1})


@pytest.mark.parametrize("line, code", [
    ("SNS 운영 콘텐츠 제작", "production"), ("PC 점검", "other"),
    ("2026 수료식 준비 회의", "meeting"), ("결과보고 작성", "report"), ("식순지 출력", "production"),
])
def test_category_uses_last_expression(line, code):
    assert classify(line) == code
