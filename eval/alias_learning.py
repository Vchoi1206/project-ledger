# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m eval.alias_learning
# 확인 카드 + 별칭 학습(R-12) 시뮬레이션: 2026년 1~26주. 매주 규칙이 못 정한 줄을 작성자에게 묻고,
# 답에서 새 이름을 별칭으로 저장 → 다음 주부터 같은 이름은 묻지 않는다. (LLM 없이 규칙 + 사람만)
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

from core.rules import Matcher, norm
from data.generator.generate import generate

OUT = Path(__file__).parent / "results"


def card(line, candidates, names):
    """텔레그램 확인 카드 모양 (터미널 시뮬레이션)"""
    opts = "  ".join(f"[{i}] {names[c]}" for i, c in enumerate(candidates, 1))
    return f"이 줄은 어느 프로젝트인가요?\n  \"{line}\"\n  {opts}  [0] 프로젝트 아님"


def learn(line, gold, m, series):
    """사람이 고른 정답으로 줄 안의 모르는 이름을 별칭으로 저장한다.
    'AI컨·하반기 워크숍 공통 견적' → 'AI컨'이 아직 모르는 이름이면 AI 컨퍼런스 시리즈의 별칭으로"""
    head = line.split(" 공통 ")[0] if "·" in line else None
    if not head:
        return 0
    added = 0
    for seg in head.split("·"):
        known = any(a in norm(seg) for a in m.alias) or any(norm(p["name"]) in norm(seg) for p in m.projects.values())
        if known:
            continue
        unmatched = [g for g in gold if not any(a in norm(head) for a in m.alias if g in m.alias[a])]
        if len(unmatched) == 1:
            for pid in series[m.projects[unmatched[0]]["base"]]:   # 해마다 같은 이름이라 시리즈 전체에
                m.alias.setdefault(norm(seg), set()).add(pid)
            added += 1
    return added


def main():
    data = generate(42)
    m = Matcher(data["projects"], data["members"])
    series = defaultdict(list)
    for p in data["projects"]:
        series[p["base"]].append(p["id"])
    names = {p["id"]: p["name"] for p in data["projects"]}
    logs = {lid: (person, date.fromisoformat(day)) for lid, person, day, _ in data["logs"]}
    weeks = defaultdict(list)
    for a in data["answers"]:
        person, day = logs[a["log_id"]]
        if day.year == 2026 and day.isocalendar().week <= 26:
            weeks[day.isocalendar().week].append((a, person, day))
    out, example = [], None
    for wk in sorted(weeks):
        asked = learned = named = 0
        for a, person, day in weeks[wk]:
            r = m.match(a["line_text"], day, person)
            if r.project_ids is None:
                asked += 1
                named += a["line_kind"] != "noname"   # 이름이 있는 줄 = 별칭 학습으로 줄일 수 있는 요청
                gold = frozenset(int(x) for x in a["project_ids"].split(";") if x)
                if example is None and "·" in a["line_text"]:
                    example = card(a["line_text"], list(r.candidates) or sorted(gold), names)
                learned += learn(a["line_text"], gold, m, series)
        out.append(dict(week=wk, lines=len(weeks[wk]), asked=asked,
                        ask_rate=round(asked / len(weeks[wk]), 4), named_asks=named, learned=learned))
        print(f"{wk:>2}주  줄 {len(weeks[wk]):>5}  확인 요청 {asked:>4} ({asked / len(weeks[wk]):.2%})  그중 이름 있는 줄 {named:>3}  새 별칭 {learned}")
    (OUT / "alias_learning.json").write_text(json.dumps({"weeks": out, "card_example": example},
                                                        ensure_ascii=False, indent=1))
    print("\n확인 카드 예:\n" + (example or ""))


if __name__ == "__main__":
    main()
