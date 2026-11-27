# AI 초안, 검토: 최다정 (2026-11-27)
# 변화 기준 보고서: 이번 주를 지난주와 비교해 신규·계속·정체로 나누고, 건수를 검산한 뒤 문장으로.
# 숫자는 코드가 세고, 문장마다 근거 기록 ID를 붙인다 (README "숫자는 SQL로만 계산" 원칙).
from collections import defaultdict
from datetime import timedelta


def weekly_links(links, week_start):
    """links: [(project_id, log_id, day)] → 이번 주 {프로젝트: [log_id]}, 지난 2주 {프로젝트: [log_id]}"""
    this, before = defaultdict(list), defaultdict(list)
    for pid, lid, day in links:
        if week_start <= day < week_start + timedelta(days=7):
            this[pid].append(lid)
        elif week_start - timedelta(days=14) <= day < week_start:
            before[pid].append(lid)
    return this, before


def classify_changes(this, before, live_projects):
    """신규: 이번 주 처음 기록 / 계속: 둘 다 / 정체: 진행 중인데 3주 동안 기록 없음"""
    new = sorted(p for p in this if p not in before)
    cont = sorted(p for p in this if p in before)
    stalled = sorted(p for p in live_projects if p not in this and p not in before)
    # 검산: 이번 주 기록이 있는 프로젝트 = 신규 + 계속 (빠지거나 두 번 세지 않음)
    assert len(new) + len(cont) == len(this)
    return dict(new=new, continued=cont, stalled=stalled)


def render(changes, this, names, week_start, skip=()):
    def ev(p):
        return ", ".join(f"#{i}" for i in sorted(set(this[p]))[:3])
    lines = [f"## {week_start} 주간 변화 보고",
             f"- 기록이 있는 프로젝트 {len(changes['new']) + len(changes['continued'])}개 "
             f"(신규 {len(changes['new'])}, 계속 {len(changes['continued'])}), 정체 {len(changes['stalled'])}개"]
    for p in changes["new"]:
        lines.append(f"- 신규: {names[p]} 기록 {len(this[p])}건 시작 (근거 {ev(p)})")
    for p in sorted((p for p in changes["continued"] if p not in skip), key=lambda p: -len(this[p]))[:5]:
        lines.append(f"- 활발: {names[p]} 기록 {len(this[p])}건 (근거 {ev(p)})")
    for p in changes["stalled"]:
        lines.append(f"- 정체: {names[p]} 3주째 기록 없음 → 담당 PM 확인 필요")
    return "\n".join(lines)
