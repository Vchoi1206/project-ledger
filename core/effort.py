# AI 초안, 검토: 최다정 (2026-11-27)
# 투입 시간 추정 (R-06, ADR 009). 일지 기반 추정일 뿐 근태 기록이 아니다. 출퇴근 시각은 밖으로 내보내지 않는다


def work_hours(clock_in, clock_out):
    """'09:00','18:00' → 8.0 (휴게 1시간 뺌). 미입력·거꾸로면 None
    휴게: 출근~퇴근이 9시간 이상이면 1시간, 4시간 30분 이상이면 30분 뺌 (근로기준법 휴게 기준을 단순화)"""
    if not clock_in or not clock_out:
        return None
    m = _min(clock_out) - _min(clock_in)
    if m <= 0:
        return None
    m -= 60 if m >= 9 * 60 else 30 if m >= 4 * 60 + 30 else 0
    return round(m / 60, 2)


def _min(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def split_hours(hours, n_items):
    """하루 근무 시간을 그날 줄 수로 똑같이 나눈 한 줄의 추정 시간. 8시간, 4줄 → 2.0"""
    if hours is None or not n_items:
        return None
    return hours / n_items
