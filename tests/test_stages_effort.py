# AI 초안, 검토: 최다정 (2026-11-27)
from core.effort import split_hours, work_hours
from core.stages import detect, estimate


def test_detect_uses_last_keyword_not_project_name():
    # 이름 속 '공연'(공개 단계)이 아니라 줄 끝 업무 '촬영'(제작)
    assert detect("2024 정기 공연 6월 촬영", "regular") == 2
    assert detect("2024 정기 공연 6월 정산 서류 정리", "regular") == 4
    assert detect("주간보고서 작성", "regular") is None


def test_estimate_takes_latest_stage_with_evidence():
    lines = [("2024-04-25", "대본 작성"), ("2024-05-20", "연습 진행"), ("2024-05-22", "편집본 검토"),
             ("2024-05-01", "출연진 섭외")]
    step, name, ev = estimate(lines, "regular")
    assert (step, name) == (2, "제작") and ev == [("2024-05-20", "연습 진행"), ("2024-05-22", "편집본 검토")]
    assert estimate([("2024-05-01", "메일 정리")], "regular") is None


def test_work_hours_break_and_missing():
    assert work_hours("09:00", "18:00") == 8.0      # 9시간 → 휴게 1시간
    assert work_hours("09:00", "13:00") == 4.0      # 4시간 → 휴게 없음
    assert work_hours("09:00", "14:00") == 4.5      # 5시간 → 30분
    assert work_hours(None, "18:00") is None and work_hours("18:00", "09:00") is None


def test_split_hours_evenly():
    assert split_hours(8.0, 4) == 2.0
    assert split_hours(None, 4) is None and split_hours(8.0, 0) is None
