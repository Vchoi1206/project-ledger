# AI 초안, 검토: 최다정 (2026-11-26)
# 사람마다 근무일 업무 기록을 만들고, 줄마다 정답을 같이 남긴다 (명세 2·4·5·8장).
import random
from collections import defaultdict
from datetime import timedelta

from . import catalog as C
from .aliases import make_alias, split_year, typo

KIND_WEIGHTS = {"official": 10, "alias": 35, "noname": 25, "common": 30}  # 명세 8장
WRAPUP_DAYS = 21          # 종료 뒤 1~3주까지 마무리 작업을 쓴다
P_TYPO = 5 / 45           # 4장 "전체 줄의 5%"를 이름 있는 줄(정식+별칭 45%) 안의 확률로 바꿈
P_RELATIVE = 0.35       # 작년 같은 프로젝트가 있는 줄만 대상이라 3%보다 높게
P_MULTI = 0.9            # 같은 날 다른 프로젝트도 진행 중일 때, 이름 있는 줄이 둘을 같이 쓸 확률
P_PICK_WRAPUP = 1.0      # 마무리 중인 프로젝트가 있으면 그 줄을 고를 확률
P_WRAPUP_DAY = 0.3       # 종료 뒤 3주 중 실제로 마무리 일을 하는 날의 비율 (매일 하면 마무리 줄이 15%로 과다)


def active_projects(person_id, day, by_person, projects, rng=None):
    """그날 쓸 수 있는 프로젝트 → [(프로젝트, 'work' 또는 'wrapup')]"""
    out = []
    for pid, start, end in by_person[person_id]:
        p = projects[pid]
        if start <= day <= end:
            out.append((p, "work"))
        elif (end == p["end"] and end < day <= end + timedelta(days=WRAPUP_DAYS)
              and (rng is None or rng.random() < P_WRAPUP_DAY)):
            out.append((p, "wrapup"))
    return out


P_OWN_COMMON = 0.7       # 공통 업무 줄 중 자기 과 상시 업무 비율 (나머지는 보고·회의 같은 전 직원 공통)


def make_line(rng, active, siblings, own_common=()):
    """한 줄 → (본문, 정답 프로젝트 ID들, 분류, 줄 종류, 별칭 패턴 번호, 변형들)"""
    kinds = list(KIND_WEIGHTS)
    kind = rng.choices(kinds, weights=KIND_WEIGHTS.values())[0] if active else "common"
    if kind == "common":
        pool = own_common if own_common and rng.random() < P_OWN_COMMON else C.COMMON_TASKS
        task, cat = rng.choice(pool)
        return task, [], cat, kind, None, []

    wraps = [a for a in active if a[1] == "wrapup"]
    p, phase = rng.choice(wraps if wraps and rng.random() < P_PICK_WRAPUP else active)
    task, cat = rng.choice(C.WRAPUP_TASKS if phase == "wrapup" else C.PROJECT_TASKS[p["type"]])
    mods = ["wrapup"] if phase == "wrapup" else []
    if kind == "noname":
        return task, [p["id"]], cat, kind, None, mods

    answer, pattern = [p["id"]], None
    name = p["name"] if kind == "official" else None
    if kind == "alias":
        name, pattern = make_alias(p["name"], rng)

    prev = siblings.get((p["base"], p["year"] - 1))
    working = [q for q, ph in active if ph == "work" and q["id"] != p["id"]]
    if prev and rng.random() < P_RELATIVE:
        # "작년도 워크숍 명단 정리" → 정답은 작년 프로젝트
        name, answer, mods = "작년도 " + split_year(p["name"])[1], [prev["id"]], mods + ["relative"]
        pattern = None  # 별칭 패턴이 아니라 상대 표현으로 바뀐 이름
        task, cat = rng.choice(C.WRAPUP_TASKS)
    elif working and rng.random() < P_MULTI:
        q = rng.choice(working)
        name = f"{name}·{make_alias(q['name'], rng)[0]}"
        answer, mods, task = answer + [q["id"]], mods + ["multi"], "공통 " + task
    if rng.random() < P_TYPO:
        name, mods = typo(name, rng), mods + ["typo"]
    return f"{name} {task}", answer, cat, kind, pattern, mods


def join_lines(lines, rng):
    """명세 2장: 쉼표 60%, 줄바꿈 30%, 번호 10%"""
    style = rng.choices(["comma", "newline", "number"], weights=[60, 30, 10])[0]
    if style == "comma":
        return ", ".join(lines)
    if style == "newline":
        return "\n".join(lines)
    return "\n".join(f"{i}. {t}" for i, t in enumerate(lines, 1))


def build_logs(persons, projects, members, start, end, rng: random.Random, dept_of=None):
    """→ worklogs [(log_id, person_id, work_date, raw_text)], answers [dict]"""
    by_id = {p["id"]: p for p in projects}
    siblings = {(p["base"], p["year"]): p for p in projects}
    by_person = defaultdict(list)
    for pid, person, s, e, _role in members:
        by_person[person].append((pid, s, e))

    logs, answers = [], []
    day = start
    while day <= end:
        if day.weekday() < 5:                       # 월~금
            for person_id, _name, _tg in persons:
                if rng.random() < 0.08:             # 기록 안 쓴 날 8%
                    continue
                active = active_projects(person_id, day, by_person, by_id, rng)
                lines = [make_line(rng, active, siblings, C.DEPT_COMMON.get((dept_of or {}).get(person_id), ()))
                         for _ in range(rng.randint(1, 5))]
                log_id = len(logs) + 1
                logs.append((log_id, person_id, day.isoformat(),
                             join_lines([t for t, *_ in lines], rng)))
                for no, (text, ids, cat, kind, pat, mods) in enumerate(lines, 1):
                    answers.append(dict(log_id=log_id, line_no=no, line_text=text,
                                        project_ids=";".join(map(str, ids)), category_code=cat,
                                        line_kind=kind, alias_pattern=pat or "",
                                        modifiers=";".join(mods),
                                        writer_active=int(bool(active))))  # 그날 참여 중인 프로젝트가 있었나
        day += timedelta(days=1)
    return logs, answers
