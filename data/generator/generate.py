# AI 초안, 검토: 최다정 (2026-11-26)
# 실행: python -m data.generator.generate --seed 42
# 결과: data/generated/ledger.db (원본만), answers.csv (줄별 정답), members.csv (참여자 정답)
import argparse
import csv
import random
import sqlite3
from collections import Counter
from datetime import date
from pathlib import Path

from . import catalog as C
from .logs import build_logs
from .world import assign_members, build_org, build_projects

ROOT = Path(__file__).resolve().parents[2]
TYPES = [("event", "특별·기념 행사", 1), ("regular", "정기 사업", 1),
         ("special", "대규모 콘텐츠·기록 사업", 1), ("urgent", "긴급 업무", 1)]   # ADR 006
CATEGORIES = [("meeting", "회의"), ("report", "보고"), ("study", "학습"), ("admin", "행정"),
              ("planning", "기획"), ("production", "제작"), ("event_ops", "행사 운영"),
              ("promotion", "홍보"), ("other", "기타")]


def generate(seed=42, start=C.START, end=C.END):
    """같은 seed면 같은 결과. → dict(units, persons, memberships, projects, members, logs, answers)"""
    rng = random.Random(seed)  # 전역 random을 쓰지 않아야 다른 코드가 결과를 흔들지 않는다
    units, persons, memberships, dept_people = build_org(rng)
    projects = build_projects()
    members = assign_members(projects, dept_people, rng)
    names = {u[0]: u[3] for u in units}
    dept_of = {pid: names[dept] for dept, people in dept_people.items() for pid in people}
    logs, answers, clocks = build_logs(persons, projects, members,
                               date.fromisoformat(start), date.fromisoformat(end), rng, dept_of)
    return dict(units=units, persons=persons, memberships=memberships, projects=projects,
                members=members, logs=logs, answers=answers, clocks=clocks)


def write_db(data, path):
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    con.executescript((ROOT / "db/schema.sql").read_text(encoding="utf-8"))
    pm = {pid: person for pid, person, _s, _e, role in data["members"] if role == "PM"}
    from core.stages import seed
    con.executemany("INSERT INTO units VALUES (?,?,?,?,?,?)", data["units"])
    con.executemany("INSERT INTO persons VALUES (?,?,?)", data["persons"])
    con.executemany("INSERT INTO memberships VALUES (?,?,?,?,?,?)", data["memberships"])
    con.executemany("INSERT INTO project_types VALUES (?,?,?)", TYPES)
    con.executemany("INSERT INTO work_categories VALUES (?,?)", CATEGORIES)
    con.executemany(
        "INSERT INTO projects (project_id, official_name, type_code, start_date, end_date,"
        " created_by) VALUES (?,?,?,?,?,?)",
        [(p["id"], p["name"], p["type"], p["start"].isoformat(), p["end"].isoformat(),
          pm[p["id"]]) for p in data["projects"]])
    con.executemany("INSERT INTO project_members VALUES (?,?,?,?,?)",          # ADR 010
                    [(pid, person, "pm" if role == "PM" else "member", s.isoformat(), e.isoformat())
                     for pid, person, s, e, role in data["members"]])
    seed(con)                                                                    # ADR 008
    con.executemany("INSERT INTO worklogs (log_id, person_id, work_date, raw_text, clock_in, clock_out)"
                    " VALUES (?,?,?,?,?,?)", [(*lg, *data["clocks"][lg[0]]) for lg in data["logs"]])
    con.commit()
    con.close()


def write_csv(rows, path, header):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def stats(answers):
    n = len(answers)
    kinds = Counter(a["line_kind"] for a in answers)
    mods = Counter(m for a in answers for m in a["modifiers"].split(";") if m)
    out = {f"kind:{k}": round(v / n, 3) for k, v in kinds.items()}
    out.update({f"mod:{k}": round(v / n, 3) for k, v in mods.items()})
    return n, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--start", default=C.START)
    ap.add_argument("--end", default=C.END)
    ap.add_argument("--out", default=str(ROOT / "data/generated"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    data = generate(args.seed, args.start, args.end)
    write_db(data, out / "ledger.db")
    a = data["answers"]
    write_csv([list(r.values()) for r in a], out / "answers.csv", list(a[0]))
    write_csv([(p, s, st.isoformat(), e.isoformat(), r) for p, s, st, e, r in data["members"]],
              out / "members.csv", ["project_id", "person_id", "start_date", "end_date", "role"])
    n, ratios = stats(a)
    print(f"기록 {len(data['logs'])}건, 줄 {n}개, 프로젝트 {len(data['projects'])}개")
    for k, v in sorted(ratios.items()):
        print(f"  {k}: {v:.1%}")


if __name__ == "__main__":
    main()
