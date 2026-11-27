# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m web.build_dashboard  → docs/dashboard.html (서버 없는 정적 현황판) + docs/weekly_report.md
# 2026-11월 기록을 규칙으로 매칭해 프로젝트별 주간 기록 수·참여 과·최근 변화를 보여 준다.
import html
import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from core.report import classify_changes, render, weekly_links
from core.rules import Matcher
from data.generator.generate import generate

DOCS = Path(__file__).resolve().parents[1] / "docs"
START, END = date(2026, 10, 26), date(2026, 11, 29)


def main():
    data = generate(42)
    m = Matcher(data["projects"], data["members"])
    names = {p["id"]: p["name"] for p in data["projects"]}
    types = {p["id"]: p["type"] for p in data["projects"]}
    unit_of = {}
    units = {u[0]: u for u in data["units"]}
    for _mid, pid, uid, kind, *_ in data["memberships"]:
        if kind == "주소속":
            u = units[uid]
            unit_of[pid] = units[u[1]][3] if u[2] == "팀" else u[3]
    logs = {lid: (person, date.fromisoformat(day)) for lid, person, day, _ in data["logs"]}
    links, depts, pending = [], defaultdict(Counter), 0
    for a in data["answers"]:
        person, day = logs[a["log_id"]]
        if not START <= day <= END:
            continue
        r = m.match(a["line_text"], day, person)
        if r.project_ids is None:
            pending += 1
            continue
        for pid in r.project_ids:
            links.append((pid, a["log_id"], day))
            depts[pid][unit_of.get(person, "기관")] += 1
    weeks = [START + timedelta(days=7 * i) for i in range(5)]
    per_week = {p: [0] * 5 for p in names}
    for pid, _lid, day in links:
        per_week[pid][(day - START).days // 7] += 1
    last = weeks[-1]
    this, before = weekly_links(links, last)
    live = [p["id"] for p in data["projects"] if p["start"] <= last <= p["end"] and p["type"] != "routine"]
    ch = classify_changes(this, before, live)
    report = render(ch, this, names, last, skip={p for p in names if types[p] == "routine"})
    (DOCS / "weekly_report.md").write_text(report + "\n", encoding="utf-8")
    rows = sorted((p for p in names if sum(per_week[p]) and types[p] != "routine"),
                  key=lambda p: -sum(per_week[p]))
    tag = {p: "신규" for p in ch["new"]} | {p: "정체" for p in ch["stalled"]}
    tr = "".join(
        f"<tr><td>{html.escape(names[p])}</td><td>{types[p]}</td>"
        + "".join(f"<td class=n><span style='--v:{min(v, 400) / 4}%'>{v}</span></td>" for v in per_week[p])
        + f"<td>{html.escape(', '.join(f'{d} {c}' for d, c in depts[p].most_common(3)))}</td>"
        + f"<td>{tag.get(p, '')}</td></tr>" for p in rows)
    head = "".join(f"<th>{w.strftime('%m/%d')}주</th>" for w in weeks)
    page = (DOCS.parent / "web/dashboard_template.html").read_text(encoding="utf-8")
    page = page.replace("{{HEAD}}", head).replace("{{ROWS}}", tr).replace(
        "{{SUMMARY}}", html.escape(f"{START}~{END} · 규칙 매칭 {len(links):,}건 · 확인 대기 {pending:,}줄")
    ).replace("{{REPORT}}", html.escape(report))
    (DOCS / "dashboard.html").write_text(page, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
