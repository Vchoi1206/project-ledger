# AI 초안, 검토: 최다정 (2026-11-26)
# 조직·사람·프로젝트·참여자를 만든다 (명세 1·6·7장). 업무 기록은 logs.py.
import random
from datetime import date, timedelta

from . import catalog as C


def d(s):
    return date.fromisoformat(s)


def build_org(rng: random.Random):
    """→ units, persons, memberships, dept_people {과 unit_id: [person_id, ...]}"""
    units, persons, memberships = [], [], []
    dept_people = {}
    units.append((1, None, "기관", "가상문화재단", C.START, None))
    for _ in range(C.DIRECT_STAFF):
        _add_person(rng, persons, memberships, 1)
    for dept_name, headcount, teams in C.DEPARTMENTS:
        dept_id = len(units) + 1
        units.append((dept_id, 1, "과", dept_name, C.START, None))
        team_ids = []
        for t in teams:
            team_ids.append(len(units) + 1)
            units.append((team_ids[-1], dept_id, "팀", t, C.START, None))
        dept_people[dept_id] = []
        for i in range(headcount):
            # 팀이 있으면 팀에 고르게 나눠 넣고, 없으면 과에 바로 소속
            unit = team_ids[i % len(team_ids)] if team_ids else dept_id
            dept_people[dept_id].append(_add_person(rng, persons, memberships, unit))
    # 겸직 5~6명: 다른 과에 겸직 소속을 하나 더
    dept_ids = list(dept_people)
    for pid in rng.sample(range(1, len(persons) + 1), rng.randint(5, 6)):
        start = d(C.START) + timedelta(days=rng.randrange(700))
        end = start + timedelta(days=rng.randint(90, 300))
        memberships.append((len(memberships) + 1, pid, rng.choice(dept_ids), "겸직",
                            start.isoformat(), end.isoformat()))
    return units, persons, memberships, dept_people


def _add_person(rng, persons, memberships, unit_id):
    pid = len(persons) + 1
    name = rng.choice(C.SURNAMES) + rng.choice(C.GIVEN) + rng.choice(C.GIVEN)
    persons.append((pid, name, None))
    memberships.append((len(memberships) + 1, pid, unit_id, "주소속", C.START, None))
    return pid


def build_projects():
    """→ [{id, name, base, year, type, start, end}] (고정 목록이라 시드와 상관없음)"""
    rows = []
    for base, typ, md, days, years in C.ANNUAL:
        for y in years:
            start = d(f"{y - 1}{md}") if md.startswith("-") else d(f"{y}-{md}")
            rows.append((f"{y} {base}", base, y, typ, start, days))
    for base, typ, s, days in C.ONE_OFF:
        rows.append((f"{s[:4]} {base}", base, int(s[:4]), typ, d(s), days))
    for i, base in enumerate(C.ROUTINES):
        for y in (2024, 2025, 2026):
            if i == len(C.ROUTINES) - 1 and y == 2024:
                continue  # 마지막 상시 업무는 2025년에 생김 → 합계 50
            rows.append((f"{y} {base}", base, y, "routine", d(f"{y}-01-01"), None))
    projects = []
    for i, (name, base, y, typ, start, days) in enumerate(sorted(rows, key=lambda r: r[4]), 1):
        end = d(f"{y}-12-31") if days is None else start + timedelta(days=days)
        projects.append(dict(id=i, name=name, base=base, year=y, type=typ, start=start, end=end))
    return projects


MEMBER_RANGE = {  # (주관 과 인원, 협조 인원) — PM은 별도 1명
    "event": ((4, 6), (8, 12)), "regular": ((3, 5), (4, 8)), "urgent": ((2, 4), (3, 5)),
}
# 협조는 여러 프로젝트를 돕는 지원 과에서 뽑는다 → 같은 날 프로젝트가 둘 이상인 사람이 생김
SUPPORT = {"홍보소통과", "디자인제작과", "행사지원과", "재무회계과"}


def _routine_members(projects, dept_people, rng):
    """명세 7장: 과 소속은 모두 해마다 자기 과 상시 업무 하나에 참여한다.
    상시 업무 i번은 과 (i % 12)번이 맡는다 → 17개라 앞의 5개 과는 2개씩"""
    depts = list(dept_people)
    owned = {}  # (과, 연도) → [그 과가 맡은 그해 상시 업무]
    for p in projects:
        if p["type"] == "routine":
            dept = depts[C.ROUTINES.index(p["base"]) % len(depts)]
            owned.setdefault((dept, p["year"]), []).append(p)
    members = []
    for (dept, _year), routines in owned.items():
        people = dept_people[dept][:]
        rng.shuffle(people)
        for i, pid in enumerate(people):
            p = routines[i % len(routines)]      # 고르게 나눔, 처음 배정된 사람이 PM
            role = "PM" if i < len(routines) else "member"
            members.append((p["id"], pid, p["start"], p["end"], role))
    return members


def assign_members(projects, dept_people, rng: random.Random):
    """→ [(project_id, person_id, start, end, role)]. 기간은 프로젝트 안에서 사람마다 다를 수 있다"""
    members = _routine_members(projects, dept_people, rng)
    for p in projects:
        if p["type"] == "routine":
            continue
        lead = rng.choice(list(dept_people))
        (lo, hi), (clo, chi) = MEMBER_RANGE[p["type"]]
        team = rng.sample(dept_people[lead], 1 + rng.randint(lo, hi))
        support = [i for i, (name, *_r) in enumerate(C.DEPARTMENTS) if name in SUPPORT]
        depts = list(dept_people)
        others = [x for i in support if depts[i] != lead for x in dept_people[depts[i]]]
        team += rng.sample(others, rng.randint(clo, chi))
        span = (p["end"] - p["start"]).days
        for i, pid in enumerate(team):
            start, end = p["start"], p["end"]
            if i > 0 and rng.random() < 0.3:  # 30%는 중간 합류 또는 중간 이탈
                cut = timedelta(days=rng.randint(0, span // 2))
                start, end = (start + cut, end) if rng.random() < 0.5 else (start, end - cut)
            members.append((p["id"], pid, start, end, "PM" if i == 0 else "member"))
    return members
