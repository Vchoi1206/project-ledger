# AI 초안, 검토: 최다정 (2026-11-27)
# 프로젝트 찾기: 이름·유형·연도·담당 과·참여자·상태로 거르고, PM·기간·추정 단계를 돌려준다.
# 권한: 보이는 사람이 명단에 있거나 기록한 프로젝트만 (all이면 전부)
from collections import defaultdict
from datetime import date

from core.stages import estimate
from ledger_mcp.org import division_at, today
from ledger_mcp.queries import _in, _linked_lines, visible_person_ids

STATES = ("진행중", "종료", "예정")


def state_of(start, end, day):
    if start > day:
        return "예정"
    return "진행중" if end is None or end >= day else "종료"


def duration_days(start, end):
    """'2026-10-20'~'2026-12-09' → 51 (시작·끝 포함). 끝이 없으면 None"""
    return (date.fromisoformat(end) - date.fromisoformat(start)).days + 1 if end else None


def name_like(text):
    """띄어쓰기 무시: '정기공연'도 '2025 정기 공연 6월'에 맞는다 → SQL은 REPLACE(이름,' ','') LIKE ?"""
    return "%" + str(text).replace(" ", "") + "%"


def _participants(conn, ids):
    """프로젝트 → {사람: {'명단','기록'}} (참여 = 명단 또는 기록, 최다정 결정)"""
    out = defaultdict(lambda: defaultdict(set))
    for p, who in conn.execute(f"SELECT project_id, person_id FROM project_members WHERE person_id IN {_in(ids)}", ids):
        out[p][who].add("명단")
    sql = f"""SELECT DISTINCT l.project_id, w.person_id FROM item_links l JOIN worklog_items i USING (item_id)
              JOIN worklogs w USING (log_id) WHERE l.project_id IS NOT NULL AND l.status != 'rejected'
              AND w.person_id IN {_in(ids)}"""
    for p, who in conn.execute(sql, ids):
        out[p][who].add("기록")
    return out


def find_projects(conn, viewer, name_contains=None, type_code=None, year=None, division=None,
                  person=None, state=None):
    """예: find_projects(c, v, name_contains="정기공연", year=2025)
    → [{"project": "2025 정기 공연 2월", "pm": "최민수", "start_date": ..., "duration_days": 68, ...}]"""
    if state is not None and state not in STATES:
        raise ValueError(f"state는 {STATES} 중 하나")
    ids = visible_person_ids(conn, viewer)
    day = today()
    where, args = [], []
    if name_contains:
        where.append("REPLACE(p.official_name, ' ', '') LIKE ?"); args.append(name_like(name_contains))
    if type_code:
        where.append("p.type_code = ?"); args.append(type_code)
    if year:
        where.append("substr(p.official_name, 1, 4) = ?"); args.append(str(year))
    sql = f"""SELECT p.project_id, p.official_name, p.type_code, p.start_date, p.end_date,
                     (SELECT MIN(person_id) FROM project_members m WHERE m.project_id = p.project_id AND m.role = 'pm')
              FROM projects p {"WHERE " + " AND ".join(where) if where else ""} ORDER BY p.start_date, p.project_id"""
    part = _participants(conn, ids)
    names = dict(conn.execute("SELECT person_id, name FROM persons"))
    lines = defaultdict(list)
    for pid, d, t in _linked_lines(conn, ids, day):
        lines[pid].append((d, t))
    out = []
    for pid, name, typ, start, end, pm in conn.execute(sql, args).fetchall():
        if viewer.role != "all" and pid not in part:
            continue                                             # 권한: 보이는 사람이 관련된 것만
        div = division_at(conn, pm, start) if pm else None      # 담당 과 = PM의 시작일 소속 과
        st = state_of(start, end, day)
        if (division and div != division) or (state and st != state):
            continue
        if person is not None and person not in part.get(pid, {}):
            continue
        est = estimate(lines[pid], typ)
        row = {"project_id": pid, "project": name, "type_code": typ, "start_date": start, "end_date": end,
               "duration_days": duration_days(start, end), "state": st,
               "pm": names.get(pm) if pm in ids or viewer.role == "all" else "(권한 밖)",
               "division": div, "stage": f"{est[1]} (추정)" if est else None}
        if person is not None:
            row["participation"] = "+".join(sorted(part[pid][person]))
        out.append(row)
    return out
