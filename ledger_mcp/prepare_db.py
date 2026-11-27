# AI 초안, 검토: 최다정 (2026-11-27)
# 3년치 ledger.db로 MCP 서버를 띄울 때 빠진 표·데이터를 채운다. 실행: python -m ledger_mcp.prepare_db 경로
# 원본 기록(worklogs)은 바꾸지 않는다. 줄 나누기와 연결은 규칙만 쓴다 (LLM 없음, 최다정 결정 2026-11-27)
import re
import sqlite3
import sys
from datetime import date
from pathlib import Path

from core.category import classify
from core.rules import Matcher
from core.stages import seed

SCHEMA = Path(__file__).parent.parent / "db" / "schema.sql"
METHOD = {"member": "date"}   # 규칙의 'member'(그날 참여 하나)는 표의 CHECK에 없어서 날짜 근거로 적는다


def missing_tables(conn):
    have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    want = re.findall(r"CREATE TABLE (\w+)", SCHEMA.read_text(encoding="utf-8"))
    return [t for t in want if t not in have]


def create_tables(conn, names):
    """schema.sql에서 빠진 표의 CREATE 문만 실행"""
    for stmt in SCHEMA.read_text(encoding="utf-8").split(";"):
        m = re.search(r"CREATE TABLE (\w+)", stmt)
        if m and m.group(1) in names:
            conn.execute(stmt)


def split_lines(raw):
    """'A, B\\nC' → ['A', 'B', 'C']. 줄바꿈과 쉼표로 나누고 빈 줄은 버린다"""
    return [s.strip() for s in re.split(r"\n|, ", raw or "") if s.strip()]


def fill_items(conn):
    rows = [(lid, no, text) for lid, raw in conn.execute("SELECT log_id, raw_text FROM worklogs")
            for no, text in enumerate(split_lines(raw), 1)]
    conn.executemany("INSERT INTO worklog_items (log_id, line_no, line_text, split_method) "
                     "VALUES (?,?,?,'rule')", rows)


def fill_categories(conn):
    """업무 분류가 빈 줄만 규칙(core/category.classify)으로 채운다"""
    rows = conn.execute("SELECT item_id, line_text FROM worklog_items WHERE category_code IS NULL").fetchall()
    conn.executemany("UPDATE worklog_items SET category_code = ? WHERE item_id = ?",
                     [(classify(t), i) for i, t in rows])


def _matcher(conn):
    d = date.fromisoformat
    projects = [{"id": i, "name": n, "start": d(s), "end": d(e or "9999-12-31"),
                 "year": int(n[:4]) if n[:4].isdigit() else d(s).year}
                for i, n, s, e in conn.execute("SELECT project_id, official_name, start_date, end_date FROM projects")]
    members = [(p, who, d(s), d(e or "9999-12-31"), r) for p, who, s, e, r in
               conn.execute("SELECT project_id, person_id, start_date, end_date, role FROM project_members")]
    return Matcher(projects, members)


def fill_links(conn):
    """규칙 결과만 연결한다. 못 정한 줄(unresolved)은 연결을 만들지 않는다 → 숫자에서 빠짐"""
    m, out = _matcher(conn), []
    sql = """SELECT i.item_id, i.line_text, w.work_date, w.person_id
             FROM worklog_items i JOIN worklogs w USING (log_id)"""
    for item, text, day, person in conn.execute(sql).fetchall():
        r = m.match(text, date.fromisoformat(day), person)
        if r.project_ids is None:
            continue
        status = "auto" if r.confidence >= 0.8 else "needs_check"
        method = METHOD.get(r.method, r.method)
        for pid in sorted(r.project_ids) or [None]:     # 빈 집합 = 프로젝트 없음(공통 업무)
            out.append((item, pid, method, r.confidence, status))
    conn.executemany("INSERT INTO item_links (item_id, project_id, method, confidence, status) "
                     "VALUES (?,?,?,?,?)", out)


def ensure(path):
    """빠진 것만 채운다. 이미 다 있으면 아무것도 쓰지 않는다. 한 일을 목록으로 돌려준다"""
    done = []
    with sqlite3.connect(path) as conn:
        if (miss := missing_tables(conn)):
            create_tables(conn, miss); done.append(f"표 만들기: {', '.join(miss)}")
        empty = lambda t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0
        if empty("stages"):
            seed(conn); done.append("진행 단계 채우기")
        if empty("worklog_items"):
            fill_items(conn); done.append("줄 나누기 (규칙)")
        if conn.execute("SELECT 1 FROM worklog_items WHERE category_code IS NULL LIMIT 1").fetchone():
            fill_categories(conn); done.append("업무 분류 (규칙)")
        if empty("item_links"):
            fill_links(conn); done.append("프로젝트 연결 (규칙)")
    return done


if __name__ == "__main__":
    print(ensure(sys.argv[1]) or "할 일 없음")
