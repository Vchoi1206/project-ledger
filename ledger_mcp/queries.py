# AI 초안, 검토: 최다정 (2026-11-27)
# MCP 도구가 부르는 조회 함수. 숫자는 전부 SQL이 계산하고, LLM은 결과를 읽기만 한다.
# 권한: member=본인 기록만, manager=내 소속 단위와 그 아래 단위 사람, all=전체
import sqlite3
from collections import defaultdict
from dataclasses import dataclass

from core.effort import split_hours, work_hours
from core.stages import detect, estimate

ROLES = ("member", "manager", "all")
LIVE = "l.status != 'rejected'"  # 사람이 거절한 연결은 숫자에서 뺀다


@dataclass(frozen=True)
class Viewer:
    person_id: int
    role: str


def _rows(conn, sql, params=()):
    conn.row_factory = sqlite3.Row
    return [dict(r) for r in conn.execute(sql, params)]


def visible_person_ids(conn, viewer):
    if viewer.role not in ROLES:
        raise ValueError(f"모르는 권한: {viewer.role}")
    if viewer.role == "member":
        return [viewer.person_id]
    if viewer.role == "all":
        return [r[0] for r in conn.execute("SELECT person_id FROM persons ORDER BY 1")]
    # manager: 내 현재 소속 단위에서 시작해 하위 단위를 재귀로 펼친다
    sql = """
    WITH RECURSIVE sub(unit_id) AS (
        SELECT unit_id FROM memberships WHERE person_id = ? AND end_date IS NULL
        UNION
        SELECT u.unit_id FROM units u JOIN sub ON u.parent_id = sub.unit_id
    )
    SELECT DISTINCT m.person_id FROM memberships m JOIN sub USING (unit_id)
    WHERE m.end_date IS NULL ORDER BY 1"""
    return [r[0] for r in conn.execute(sql, (viewer.person_id,))]


def _in(ids):
    """IN (?,?,?) 자리표시. 값은 문자열로 붙이지 않고 매개변수로 넘긴다."""
    return "(" + ",".join("?" * len(ids)) + ")" if ids else "(NULL)"


def project_status(conn, viewer, today):
    ids = visible_person_ids(conn, viewer)
    sql = f"""
    SELECT p.project_id, p.official_name, p.type_code, p.start_date, p.end_date,
           CASE WHEN p.end_date IS NULL OR p.end_date >= ? THEN '진행중' ELSE '종료' END AS state,
           COUNT(w.log_id) AS linked_items,
           COUNT(DISTINCT w.person_id) AS logged_people,
           SUM(CASE WHEN w.log_id IS NOT NULL AND l.status IN ('needs_check','ask')
                    THEN 1 ELSE 0 END) AS unconfirmed_items,
           MAX(w.work_date) AS last_work_date
    FROM projects p
    LEFT JOIN item_links l ON l.project_id = p.project_id AND {LIVE}
    LEFT JOIN worklog_items i ON i.item_id = l.item_id
    LEFT JOIN worklogs w ON w.log_id = i.log_id AND w.person_id IN {_in(ids)}
    GROUP BY p.project_id ORDER BY p.start_date DESC, p.project_id"""
    rows = _rows(conn, sql, (today, *ids))
    planned = dict(conn.execute("SELECT project_id, COUNT(DISTINCT person_id) FROM project_members GROUP BY 1"))
    pm = dict(conn.execute("SELECT project_id, MIN(person_id) FROM project_members WHERE role = 'pm' GROUP BY 1"))
    lines = defaultdict(list)
    for pid, d, t in _linked_lines(conn, ids, today):
        lines[pid].append((d, t))
    for r in rows:
        r["planned_members"] = planned.get(r["project_id"], 0)   # 명단에 있는 인원 (ADR 010)
        r["pm_person_id"] = pm.get(r["project_id"])
        est = estimate(lines[r["project_id"]], r["type_code"])
        r["stage"] = f"{est[1]} (추정)" if est else None          # R-08: 일지 표현으로 추정. PM 확정 전
        r["stage_step"] = est[0] if est else None
        r["stage_evidence_lines"] = len(est[2]) if est else 0
    return rows


def _linked_lines(conn, ids, until):
    sql = f"""
    SELECT l.project_id, w.work_date, i.line_text FROM item_links l
    JOIN worklog_items i ON i.item_id = l.item_id JOIN worklogs w ON w.log_id = i.log_id
    WHERE l.project_id IS NOT NULL AND {LIVE} AND w.work_date <= ? AND w.person_id IN {_in(ids)}
      -- 두 프로젝트 공통 줄은 한쪽 단계만 말하므로 단계 근거에서 뺀다 (R-08 보충)
      AND (SELECT COUNT(*) FROM item_links l2 WHERE l2.item_id = l.item_id
           AND l2.project_id IS NOT NULL AND l2.status != 'rejected') = 1"""
    return conn.execute(sql, (until, *ids)).fetchall()


BASIS = "일지 기반 추정 (근태 기록 아님)"


def workload(conn, viewer, start, end, unit="person"):
    """사람별(또는 팀별) 추정 투입 시간·투입 일수·프로젝트 수·공통 업무 비율 (R-06, ADR 009)
    출퇴근 시각은 계산에만 쓰고 결과에 넣지 않는다"""
    if unit not in ("person", "team"):
        raise ValueError(f"모르는 단위: {unit}")
    ids = visible_person_ids(conn, viewer)
    sql = f"""
    SELECT w.log_id, w.person_id, w.work_date, w.clock_in, w.clock_out, i.item_id,
           GROUP_CONCAT(l.project_id) AS projects, COUNT(l.link_id) AS links
    FROM worklogs w
    JOIN worklog_items i ON i.log_id = w.log_id
    LEFT JOIN item_links l ON l.item_id = i.item_id AND {LIVE}
    WHERE w.work_date BETWEEN ? AND ? AND w.person_id IN {_in(ids)}
    GROUP BY i.item_id"""
    logs = defaultdict(list)
    for log_id, person, day, cin, cout, _item, projs, links in conn.execute(sql, (start, end, *ids)):
        logs[(log_id, person, day, work_hours(cin, cout))].append((projs, links))
    names = dict(conn.execute("SELECT person_id, name FROM persons"))
    group = _team_of(conn) if unit == "team" else {}
    acc = defaultdict(lambda: dict(people=set(), logs=0, missing=0, hours=0.0, project_hours=0.0,
                                   items=0, project_items=0, common=0, days=set(), projects=set()))
    for (log_id, person, day, hours), items in logs.items():
        key = group.get(person, (None, "소속 없음")) if unit == "team" else (person, names[person])
        a = acc[key]
        a["people"].add(person); a["logs"] += 1; a["items"] += len(items)
        if hours is None:
            a["missing"] += 1                       # 미입력: 시간은 빼고 투입 일수만 센다
        else:
            a["hours"] += hours
        share = split_hours(hours, len(items))
        for projs, links in items:
            ps = {int(x) for x in (projs or "").split(",") if x}
            if links and not ps:
                a["common"] += 1                    # 프로젝트 없음으로 판단된 줄
            if ps:
                a["project_items"] += 1
                a["projects"] |= ps
                a["days"].add(day)
                if share:
                    a["project_hours"] += share
    out = []
    for (kid, name), a in acc.items():
        out.append({("team_id" if unit == "team" else "person_id"): kid, "name": name,
                    **({"people": len(a["people"])} if unit == "team" else {}),
                    "logs": a["logs"], "items": a["items"], "project_items": a["project_items"],
                    "est_hours": round(a["hours"], 1),
                    "est_project_hours": round(a["project_hours"], 1),
                    "project_days": len(a["days"]), "projects": len(a["projects"]),
                    "common_ratio": round(a["common"] / a["items"], 3) if a["items"] else 0.0,
                    "clock_missing_ratio": round(a["missing"] / a["logs"], 3), "basis": BASIS})
    return sorted(out, key=lambda r: (-r["est_hours"], str(r["name"])))


def _team_of(conn):
    """사람 → (현재 주소속 단위 ID, 이름)"""
    sql = """SELECT m.person_id, u.unit_id, u.name FROM memberships m JOIN units u USING (unit_id)
             WHERE m.end_date IS NULL AND m.membership_type = '주소속'"""
    return {p: (u, n) for p, u, n in conn.execute(sql)}


def recent_logs(conn, viewer, project_id, limit=10):
    ids = visible_person_ids(conn, viewer)
    sql = f"""
    SELECT DISTINCT w.log_id, w.person_id, w.work_date, w.raw_text
    FROM worklogs w
    JOIN worklog_items i ON i.log_id = w.log_id
    JOIN item_links l ON l.item_id = i.item_id AND {LIVE}
    WHERE l.project_id = ? AND w.person_id IN {_in(ids)}
    ORDER BY w.work_date DESC, w.log_id LIMIT ?"""
    return _rows(conn, sql, (project_id, *ids, limit))


def evidence(conn, viewer, project_id):
    """이 프로젝트 숫자의 근거: 어떤 줄이, 어떤 방법·확신도로 연결됐나."""
    ids = visible_person_ids(conn, viewer)
    sql = f"""
    SELECT i.item_id, w.log_id, w.person_id, w.work_date, i.line_text,
           l.method, l.confidence, l.status
    FROM item_links l
    JOIN worklog_items i ON i.item_id = l.item_id
    JOIN worklogs w ON w.log_id = i.log_id
    WHERE l.project_id = ? AND {LIVE} AND w.person_id IN {_in(ids)}
    ORDER BY w.work_date DESC, i.line_no"""
    rows = _rows(conn, sql, (project_id, *ids))
    t = conn.execute("SELECT type_code FROM projects WHERE project_id = ?", (project_id,)).fetchone()
    names = {o: n for o, n in conn.execute("SELECT step_order, name FROM stages WHERE type_code = ?", t or ("",))}
    for r in rows:   # 이 줄이 가리키는 진행 단계 (R-08 근거 줄)
        step = detect(r["line_text"], t[0]) if t else None
        r["stage"] = names.get(step)
    return rows
