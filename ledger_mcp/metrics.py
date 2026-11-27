# AI 초안, 검토: 최다정 (2026-11-27)
# 지표 조회 (1층, ADR 014). 지표 정의는 코드에 고정하고 LLM은 지표·묶음·조건만 고른다.
# SQL은 아래 허용 목록의 조각으로만 조립한다. 사용자 값은 전부 ? 매개변수로 넘긴다 (자유 SQL 없음).
# 정의 문서: docs/지표정의.md
import re
from collections import defaultdict

from core.effort import split_hours, work_hours
from ledger_mcp.org import DIVISION_SQL, current_window
from ledger_mcp.projects import find_projects, name_like
from ledger_mcp.queries import BASIS, _in, visible_person_ids

METRICS = ("est_hours", "logged_people", "planned_members", "lines", "work_days", "common_ratio",
           "project_ratio", "load", "duration_days")
# 묶음 이름 → 줄 하나에서 꺼낼 SQL 열. 문자열은 여기 적힌 것만 SQL에 들어간다
GROUPS = {"project": "p.official_name", "project_type": "p.type_code", "team": "u.name",
          "person": "w.person_id", "division": DIVISION_SQL, "month": "substr(w.work_date, 1, 7)", "category": "i.category_code"}
PROJECT_GROUPS = {"project", "project_type"}
FILTERS = ("start", "end", "current", "name_contains", "type_code", "year", "year_from", "team",
           "division", "person")
PROJECT_FILTERS = ("name_contains", "type_code", "year", "year_from")
LIVE = "l.status != 'rejected'"
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class MetricError(ValueError):
    """허용 목록 밖 값. 도구는 이 메시지를 그대로 돌려준다"""


def check(metric, group_by, filters):
    if metric not in METRICS:
        raise MetricError(f"모르는 지표: {metric}. 가능: {', '.join(METRICS)}")
    if len(group_by) > 2 or len(set(group_by)) != len(group_by):
        raise MetricError("group_by는 서로 다른 값 최대 2개")
    if bad := [g for g in group_by if g not in GROUPS]:
        raise MetricError(f"모르는 묶음: {bad}. 가능: {', '.join(GROUPS)}")
    if bad := [k for k in filters if k not in FILTERS]:
        raise MetricError(f"모르는 조건: {bad}. 가능: {', '.join(FILTERS)}")
    for k in ("start", "end"):
        if k in filters and not DATE.match(str(filters[k])):
            raise MetricError(f"{k}는 YYYY-MM-DD")
    for k in ("year", "year_from", "person"):
        if k in filters and not str(filters[k]).isdigit():
            raise MetricError(f"{k}는 숫자")
    if filters.get("current") and ("start" in filters or "end" in filters):
        raise MetricError("current와 start/end는 같이 못 쓴다")
    if metric == "load" and group_by not in (["person"], ["division"]):
        raise MetricError("load는 group_by가 person 또는 division 하나일 때만")
    if metric == "duration_days" and group_by not in ([], ["project"], ["division"]):
        raise MetricError("duration_days는 group_by가 없음 / project / division일 때만")
    if metric == "planned_members" and not (group_by and set(group_by) <= PROJECT_GROUPS):
        raise MetricError("planned_members는 group_by가 project / project_type일 때만")
    if metric in ("common_ratio", "project_ratio") and project_mode(group_by, filters):
        raise MetricError(f"{metric}는 프로젝트 묶음·조건과 같이 못 쓴다 (프로젝트 줄은 공통 업무가 아님)")


def project_mode(group_by, filters):
    """프로젝트로 묶거나 거르면 '프로젝트에 연결된 줄'만 센다"""
    return bool(PROJECT_GROUPS & set(group_by)) or any(k in filters for k in PROJECT_FILTERS)


def _where(viewer_ids, filters, pmode):
    """조건 → (SQL 조각 목록, 매개변수). 조각은 고정 문자열, 값은 전부 ?"""
    sql, args = [f"w.person_id IN {_in(viewer_ids)}"], list(viewer_ids)
    fixed = {"start": "w.work_date >= ?", "end": "w.work_date <= ?", "team": "u.name = ?",
             "division": f"{DIVISION_SQL} = ?", "person": "w.person_id = ?",
             "type_code": "p.type_code = ?", "name_contains": "REPLACE(p.official_name, ' ', '') LIKE ?",
             "year": "substr(p.official_name, 1, 4) = ?",       # 연도 = 프로젝트 이름 앞 연도
             "year_from": "substr(p.official_name, 1, 4) >= ?"}
    for k, frag in fixed.items():
        if k in filters:
            sql.append(frag)
            v = filters[k]
            args.append(name_like(v) if k == "name_contains" else int(v) if k == "person" else str(v))
    if pmode:
        sql.append("l.project_id IS NOT NULL")
    return sql, args


def _line_rows(conn, ids, group_by, filters):
    pmode = project_mode(group_by, filters)
    cols = [GROUPS[g] for g in group_by]
    link = (f"JOIN item_links l ON l.item_id = i.item_id AND {LIVE} "
            "JOIN projects p ON p.project_id = l.project_id") if pmode else ""
    where, args = _where(ids, filters, pmode)
    sql = f"""
    SELECT w.person_id, w.work_date, w.clock_in, w.clock_out, {"l.project_id" if pmode else "NULL"},
           c.n, COALESCE(k.k, 1), k.k IS NOT NULL,
           EXISTS (SELECT 1 FROM item_links x WHERE x.item_id = i.item_id
                   AND x.project_id IS NULL AND x.status != 'rejected') AS common
           {"".join(", " + col for col in cols)}
    FROM worklogs w
    JOIN worklog_items i ON i.log_id = w.log_id
    JOIN (SELECT log_id, COUNT(*) AS n FROM worklog_items GROUP BY log_id) c ON c.log_id = w.log_id
    LEFT JOIN (SELECT item_id, COUNT(*) AS k FROM item_links WHERE project_id IS NOT NULL
               AND status != 'rejected' GROUP BY item_id) k ON k.item_id = i.item_id
    {link}
    JOIN persons pe ON pe.person_id = w.person_id
    LEFT JOIN memberships m ON m.person_id = w.person_id AND m.end_date IS NULL AND m.membership_type = '주소속'
    LEFT JOIN units u ON u.unit_id = m.unit_id
    LEFT JOIN units up ON up.unit_id = u.parent_id
    WHERE {" AND ".join(where)}"""
    return conn.execute(sql, args).fetchall(), pmode


def _planned(conn, ids, group_by, filters):
    """명단 인원: project_members에서 지금 권한으로 보이는 사람만 센다"""
    where, args = [f"pm.person_id IN {_in(ids)}"], list(ids)
    for k, frag in {"type_code": "p.type_code = ?", "name_contains": "REPLACE(p.official_name, ' ', '') LIKE ?",
                    "year": "substr(p.official_name, 1, 4) = ?", "year_from": "substr(p.official_name, 1, 4) >= ?"}.items():
        if k in filters:
            where.append(frag); args.append(name_like(filters[k]) if k == "name_contains" else str(filters[k]))
    cols = ", ".join(GROUPS[g] for g in group_by)
    sql = f"""SELECT {cols}, COUNT(DISTINCT pm.person_id) FROM project_members pm
              JOIN projects p ON p.project_id = pm.project_id
              WHERE {" AND ".join(where)} GROUP BY {cols} ORDER BY {cols}"""
    return [(tuple(r[:-1]), r[-1]) for r in conn.execute(sql, args)]


def _aggregate(rows, pmode):
    """줄 목록 → 묶음별 재료. 줄 하나: (사람, 날짜, 출근, 퇴근, 프로젝트, 그날 줄 수, 연결 프로젝트 수, 프로젝트 줄?, 공통?, 묶음...)"""
    acc = defaultdict(lambda: {"hours": 0.0, "people": set(), "days": set(), "lines": 0, "common": 0,
                               "project_lines": 0, "projects": set()})
    for person, day, cin, cout, proj, n, k, has_proj, common, *keys in rows:
        a = acc[tuple(keys)]
        share = split_hours(work_hours(cin, cout), n)        # 하루 시간을 그날 줄 수로 나눔
        if share:
            a["hours"] += share / k if pmode else share       # 두 프로젝트 공통 줄은 반씩
        a["people"].add(person); a["days"].add((person, day))
        a["lines"] += 1; a["common"] += common; a["project_lines"] += has_proj
        if proj is not None:
            a["projects"].add(proj)
    return acc


VALUE = {"est_hours": lambda a: round(a["hours"], 1), "logged_people": lambda a: len(a["people"]),
         "lines": lambda a: a["lines"], "work_days": lambda a: len(a["days"]),
         "common_ratio": lambda a: round(a["common"] / a["lines"], 3) if a["lines"] else 0.0,
         "project_ratio": lambda a: round(a["project_lines"] / a["lines"], 3) if a["lines"] else 0.0}


def _load(conn, ids, group_by, filters):
    """부하 = 프로젝트 추정 시간 × 진행 중 프로젝트 수 (최다정 결정). 기본 기간은 현재(최근 2주)
    과별은 그 과 인원(보이는 사람) 1인당 평균. 재료 두 숫자를 항상 같이 돌려준다"""
    f = {k: v for k, v in filters.items() if k not in ("team", "division")}
    rows, _ = _line_rows(conn, ids, ["person"], {**f, "name_contains": ""})   # 빈 이름 조건 = 모든 프로젝트 줄만
    per = {}   # 사람 ID → 재료
    for key, a in _aggregate(rows, True).items():
        per[key[0]] = (a["hours"], len(a["projects"]))
    people = conn.execute(f"""SELECT pe.name, {DIVISION_SQL}, pe.person_id FROM persons pe
        JOIN memberships m ON m.person_id = pe.person_id AND m.end_date IS NULL AND m.membership_type = '주소속'
        JOIN units u ON u.unit_id = m.unit_id LEFT JOIN units up ON up.unit_id = u.parent_id
        WHERE pe.person_id IN {_in(ids)} ORDER BY pe.person_id""", ids).fetchall()
    people = [p for p in people if ("person" not in filters or p[2] == int(filters["person"]))
              and ("division" not in filters or p[1] == filters["division"])]
    groups = defaultdict(list)
    for name, div, pid in people:
        h, n = per.get(pid, (0.0, 0))
        groups[pid if group_by == ["person"] else div].append((h, n, h * n))
    out = []
    for key, xs in sorted(groups.items(), key=lambda x: str(x[0])):
        c = len(xs)
        out.append({group_by[0]: key, "load": round(sum(x[2] for x in xs) / c, 1),
                    "est_project_hours": round(sum(x[0] for x in xs) / c, 1),
                    "active_projects": round(sum(x[1] for x in xs) / c, 2),
                    **({"people": c} if group_by == ["division"] else {})})
    return out


def _duration(conn, viewer, group_by, filters):
    """기간 일수 = 프로젝트 끝 − 시작 + 1 (하루 포함). 묶음 안 프로젝트의 평균"""
    ps = find_projects(conn, viewer, name_contains=filters.get("name_contains"), type_code=filters.get("type_code"),
                       year=filters.get("year"), division=filters.get("division"))
    if "year_from" in filters:
        ps = [p for p in ps if p["project"][:4] >= str(filters["year_from"])]
    groups = defaultdict(list)
    for p in ps:
        if p["duration_days"]:
            groups[p[group_by[0]] if group_by else ()].append(p["duration_days"])
    return [{**({group_by[0]: k} if group_by else {}), "duration_days": round(sum(v) / len(v), 1),
             "projects": len(v)} for k, v in sorted(groups.items(), key=lambda x: str(x[0]))]


def metrics(conn, viewer, metric, group_by=(), **filters):
    """예: metrics(c, v, "est_hours", ["project"], name_contains="수료식")
    → [{"project": "2024 수료식", "est_hours": 120.5, "projects": 1, "basis": "일지 기반 추정 ..."}, ...]"""
    group_by = list(group_by)
    check(metric, group_by, filters)
    if filters.pop("current", False) or (metric == "load" and "start" not in filters and "end" not in filters):
        filters["start"], filters["end"] = current_window()     # 현재 = 최근 2주
    ids = visible_person_ids(conn, viewer)
    period = {"period": f"{filters['start']}~{filters['end']}"} if "start" in filters and "end" in filters else {}
    if metric == "load":
        rows = _load(conn, ids, group_by, filters)
    elif metric == "duration_days":
        rows = _duration(conn, viewer, group_by, filters)
    elif metric == "planned_members":
        rows = [{**dict(zip(group_by, k)), metric: v} for k, v in _planned(conn, ids, group_by, filters)]
    else:
        lines, pmode = _line_rows(conn, ids, group_by, filters)
        acc = _aggregate(lines, pmode)
        rows = [{**dict(zip(group_by, key)), metric: VALUE[metric](a),
                 **({"projects": len(a["projects"])} if pmode else {})}
                for key, a in sorted(acc.items(), key=lambda x: [str(v) for v in x[0]])]
    if "person" in group_by:   # 사람 묶음: ID + 이름 (동명이인 구분)
        names = dict(conn.execute("SELECT person_id, name FROM persons"))
        rows = [{**r, "person": names.get(r["person"]), "person_id": r["person"]} for r in rows]
    return [{**r, **period, "basis": BASIS} for r in rows]
