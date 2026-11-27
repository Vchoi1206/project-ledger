# AI 초안, 검토: 최다정 (2026-11-27)
# MCP 도구가 부르는 조회 함수. 숫자는 전부 SQL이 계산하고, LLM은 결과를 읽기만 한다.
# 권한: member=본인 기록만, manager=내 소속 단위와 그 아래 단위 사람, all=전체
import sqlite3
from dataclasses import dataclass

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
           COUNT(DISTINCT w.person_id) AS people,
           SUM(CASE WHEN w.log_id IS NOT NULL AND l.status IN ('needs_check','ask')
                    THEN 1 ELSE 0 END) AS unconfirmed_items,
           MAX(w.work_date) AS last_work_date
    FROM projects p
    LEFT JOIN item_links l ON l.project_id = p.project_id AND {LIVE}
    LEFT JOIN worklog_items i ON i.item_id = l.item_id
    LEFT JOIN worklogs w ON w.log_id = i.log_id AND w.person_id IN {_in(ids)}
    GROUP BY p.project_id ORDER BY p.start_date DESC, p.project_id"""
    return _rows(conn, sql, (today, *ids))


def workload(conn, viewer, start, end):
    ids = visible_person_ids(conn, viewer)
    sql = f"""
    SELECT w.person_id, pe.name,
           COUNT(DISTINCT w.log_id) AS logs,
           COUNT(DISTINCT i.item_id) AS items,
           COUNT(DISTINCT CASE WHEN l.project_id IS NOT NULL THEN i.item_id END) AS project_items,
           COUNT(DISTINCT l.project_id) AS projects
    FROM worklogs w
    JOIN persons pe ON pe.person_id = w.person_id
    JOIN worklog_items i ON i.log_id = w.log_id
    LEFT JOIN item_links l ON l.item_id = i.item_id AND {LIVE}
    WHERE w.work_date BETWEEN ? AND ? AND w.person_id IN {_in(ids)}
    GROUP BY w.person_id ORDER BY items DESC, w.person_id"""
    return _rows(conn, sql, (start, end, *ids))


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
    return _rows(conn, sql, (project_id, *ids))
