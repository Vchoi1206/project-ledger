# AI 초안, 검토: 최다정 (2026-11-26)
# 조직·사람·프로젝트·참여자를 만든다 (명세 1·6·7장). 업무 기록은 logs.py.
import random
from datetime import date, timedelta  # noqa: F401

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
    """→ [{id, name, base, year, type, start, end}] (고정 목록이라 시드와 상관없음, ADR 006)
    base = 연도를 뺀 이름. 같은 base가 해마다 반복되면 작년도 표현·연도 생략의 어려운 사례가 된다"""
    rows = []
    for typ, table in (("event", C.EVENTS), ("special", C.SPECIALS), ("urgent", C.URGENTS)):
        for y, base, s, days in table:
            rows.append((base, y, typ, d(s), d(s) + timedelta(days=days)))
    for y in (2024, 2025, 2026):
        for m in C.CONCERT_MONTHS:                          # "2025 정기 공연 4월"
            show = date(y, m, 20)
            rows.append((f"정기 공연 {m}월", y, "regular", show - timedelta(days=C.CONCERT_PREP),
                         show + timedelta(days=C.CONCERT_AFTER)))
        for title, month in zip(C.EXHIBITIONS[y], (3, 9)):  # "2025 기획 전시 '빛의 정원'"
            s = date(y, month, 1)
            rows.append((f"기획 전시 '{title}'", y, "regular", s, s + timedelta(days=100)))
    for n in range(1, 37):                                  # "2025 다큐 시리즈 14화" (회차는 3년 통틀어)
        y, m = 2024 + (n - 1) // 12, (n - 1) % 12 + 1
        s = date(y, m, 1)
        rows.append((f"다큐 시리즈 {n}화", y, "regular", s, s + timedelta(days=C.DOCU_DAYS)))
    projects = []
    for i, (base, y, typ, start, end) in enumerate(sorted(rows, key=lambda r: (r[3], r[0])), 1):
        projects.append(dict(id=i, name=f"{y} {base}", base=base, year=y, type=typ, start=start, end=end))
    return projects


MEMBER_RANGE = {  # (주관 과 인원, 협조 인원) — PM은 별도 1명
    "event": ((4, 6), (8, 12)), "regular": ((3, 6), (2, 5)), "special": ((5, 8), (4, 8)),
    "urgent": ((2, 4), (3, 5)),
}
# 협조는 여러 프로젝트를 돕는 지원 과에서 뽑는다 → 같은 날 프로젝트가 둘 이상인 사람이 생김
SUPPORT = {"홍보소통과", "디자인제작과", "행사지원과", "재무회계과"}


def assign_members(projects, dept_people, rng: random.Random):
    """→ [(project_id, person_id, start, end, role)]. 기간은 프로젝트 안에서 사람마다 다를 수 있다"""
    members = []
    for p in projects:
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
