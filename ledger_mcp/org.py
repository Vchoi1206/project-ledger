# AI 초안, 검토: 최다정 (2026-11-27)
# 조직·날짜 기준: 과(division), 현재(최근 2주), 사람 찾기. 정의: docs/지표정의.md
import os
from datetime import date, timedelta

from ledger_mcp.queries import _in, visible_person_ids

WINDOW_DAYS = 14   # "현재" = 오늘 포함 최근 2주 (최다정 결정 2026-11-27)

# 단위 u(그 사람 소속)와 그 상위 up → 과 이름. 팀이면 상위 과, 과면 자기, 기관이면 기관 이름
DIVISION_SQL = "CASE WHEN u.unit_type = '팀' THEN up.name ELSE u.name END"


def today():
    return os.environ.get("LEDGER_TODAY") or date.today().isoformat()


def current_window(day=None):
    """'2026-11-27' → ('2026-11-14', '2026-11-27')"""
    d = date.fromisoformat(day or today())
    return (d - timedelta(days=WINDOW_DAYS - 1)).isoformat(), d.isoformat()


def division_at(conn, person_id, day):
    """그날 주소속의 과 이름. 예: (192, '2026-10-20') → '행사지원과'
    그날 소속 기록이 없으면(데이터 시작 전) 그 뒤 첫 소속으로 본다"""
    sql = f"""SELECT {DIVISION_SQL} FROM memberships m JOIN units u ON u.unit_id = m.unit_id
              LEFT JOIN units up ON up.unit_id = u.parent_id
              WHERE m.person_id = ? AND m.membership_type = '주소속' AND m.start_date <= ?
                AND (m.end_date IS NULL OR m.end_date >= ?) ORDER BY m.start_date DESC LIMIT 1"""
    r = conn.execute(sql, (person_id, day, day)).fetchone()
    if not r:
        r = conn.execute(sql.replace("m.start_date <= ?", "m.start_date > ?").replace("DESC", "ASC"),
                         (person_id, day, day)).fetchone()
    return r[0] if r else None


def find_person(conn, viewer, name):
    """이름 → 후보 목록. 지금 권한으로 보이는 사람만. 동명이인이면 여러 명, 없으면 []"""
    ids = visible_person_ids(conn, viewer)
    rows = conn.execute(f"SELECT person_id, name FROM persons WHERE name = ? AND person_id IN {_in(ids)} "
                        "ORDER BY person_id", (name.strip(), *ids)).fetchall()
    d = today()
    out = []
    for pid, n in rows:
        unit = conn.execute("""SELECT u.name FROM memberships m JOIN units u USING (unit_id)
                               WHERE m.person_id = ? AND m.end_date IS NULL AND m.membership_type = '주소속'""",
                            (pid,)).fetchone()
        out.append({"person_id": pid, "name": n, "unit": unit[0] if unit else None,
                    "division": division_at(conn, pid, d)})
    return out
