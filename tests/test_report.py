# AI 초안, 검토: 최다정 (2026-11-27)
from datetime import date

from core.report import classify_changes, weekly_links


def test_new_continued_stalled():
    wk = date(2026, 11, 23)
    links = [(1, 10, date(2026, 11, 24)),            # 1: 이번 주만 → 신규
             (2, 11, date(2026, 11, 24)), (2, 5, date(2026, 11, 12)),   # 2: 계속
             (3, 6, date(2026, 11, 2))]              # 3: 3주 전 → 정체 후보
    this, before = weekly_links(links, wk)
    ch = classify_changes(this, before, live_projects=[1, 2, 3])
    assert ch == {"new": [1], "continued": [2], "stalled": [3]}
