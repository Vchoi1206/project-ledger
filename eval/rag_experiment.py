# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m eval.rag_experiment   (terra, 3규모 × 2방식 × 300줄, Batch)
# 프로젝트가 30/100/300개일 때 "전체 목록 넣기" vs "후보 검색 상위 k개"를 비교한다.
# 검색 재현율(recall@k: 정답이 후보 안에 들었나)과 판정 정확도를 따로 잰다.
import json
import random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import sys
from datetime import date, timedelta
from pathlib import Path

from ai.context import World
from ai.judge import build_messages, request_body, validate
from ai.llm import check_budget, log_cost, run_batch
from core.rules import norm
from eval.llm_compare import unresolved_sample

MODEL, SCALES, K = "gpt-6.1-terra", [30, 100, 300], 10
OUT = Path(__file__).parent / "results"
THINGS = ["청소년 캠프", "사진 공모전", "야간 개장", "북콘서트", "시민 강좌", "공예 전시", "영화제",
          "합창 대회", "플리마켓", "청소년 워크숍", "AI 교육 세미나", "신입 수료식", "봉사 활동",
          "가족 음악회", "어린이 체험전", "기록물 정리", "지역 축제", "명사 특강", "학술 포럼", "후원의 밤"]
PLACES = ["가람", "누리", "다솜", "라온", "마루", "바다", "새솔", "아라", "온새", "한빛"]


def distractors(rng, n):
    """헷갈리게 만든 가짜 프로젝트 (실제 이름과 단어가 겹치는 것 포함)"""
    out = []
    for i in range(n):
        y = rng.choice([2024, 2025, 2026])
        start = f"{y}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
        name = f"{y} {rng.choice(PLACES)} {rng.choice(THINGS)}"
        out.append(dict(id=10000 + i, name=name, start=start, end=None, days=rng.randint(20, 120)))
    for d in out:
        s = date.fromisoformat(d["start"])
        d["start"], d["end"] = s.isoformat(), (s + timedelta(days=d.pop("days"))).isoformat()
    return out


def bigrams(text):
    t = norm(text)
    return Counter(t[i:i + 2] for i in range(len(t) - 1))


def cosine(a, b):
    num = sum(a[k] * b[k] for k in a if k in b)
    den = (sum(v * v for v in a.values()) * sum(v * v for v in b.values())) ** 0.5
    return num / den if den else 0.0


def retrieve(line, day, catalog, member_of, k=K, w_date=0.3, w_member=0.5):
    """점수 = 글자 2-gram 유사도 + 그날 진행(마무리 포함) 0.3 + 작성자 참여 0.5 → 상위 k개"""
    q = bigrams(line)
    def score(c):
        s, e = date.fromisoformat(c["start"]), date.fromisoformat(c["end"])
        live = s <= day <= e + timedelta(days=21)
        last_year = "작년" in line and s.year <= day.year - 1 <= e.year
        name = c["name"].split(" ", 1)[1]
        return cosine(q, bigrams(name)) + w_date * (live or last_year) + w_member * (c["id"] in member_of)
    return sorted(catalog, key=score, reverse=True)[:k]


def main():
    data, _rows, _res, items, _pool = unresolved_sample()
    w = World(data)
    real = w.all_candidates()
    rng = random.Random(42)
    pool = real + distractors(rng, 300)
    plans, recall = {}, {}
    for n in SCALES:
        for i, r in enumerate(items):
            mem = w.member_of(r["person_id"], r["date"])
            need = [c for c in pool if c["id"] in r["gold"] or c["id"] in mem]
            rest = [c for c in pool if c not in need]
            catalog = need + random.Random(f"{n}-{i}").sample(rest, max(0, n - len(need)))
            top = retrieve(r["line_text"], r["date"], catalog, mem)
            plans[(n, "full", i)] = (catalog, mem)
            plans[(n, "rag", i)] = (top, mem)
            for variant, wd, wm in (("text", 0, 0), ("text+date", 0.3, 0), ("all", 0.3, 0.5)):
                got = top if variant == "all" else retrieve(r["line_text"], r["date"], catalog, mem,
                                                            w_date=wd, w_member=wm)
                for k in (1, 3, 5, 10):
                    hit = r["gold"] <= {c["id"] for c in got[:k]}
                    recall.setdefault((n, variant, k), []).append(hit)
    if "--dry" in sys.argv:  # LLM 없이 검색 재현율만
        for (n, v, k), hits in recall.items():
            print(n, v, k, round(sum(hits) / len(hits), 3))
        return
    calls = len(plans)
    print(f"예상 호출 {calls}회, 누적+예상 {check_budget(calls * 3):,.0f}원")

    def go(key):
        n, mode = key
        bodies = {str(i): request_body(MODEL, build_messages(
            r["line_text"], r["date"].isoformat(), plans[(n, mode, i)][0], plans[(n, mode, i)][1]))
            for i, r in enumerate(items)}
        out = run_batch(bodies, f"rag_{n}_{mode}")
        krw = log_cost(f"rag_{n}_{mode}", MODEL, "batch", len(out),
                       sum(v[1] for v in out.values()), sum(v[2] for v in out.values()))
        ok = 0
        for i, r in enumerate(items):
            allowed = [c["id"] for c in plans[(n, mode, i)][0]]
            p, _ = validate(out.get(str(i), (None,))[0], allowed)
            ok += bool(p) and p["project_ids"] == r["gold"]
        tin = sum(v[1] for v in out.values()) / max(len(out), 1)
        return key, dict(accuracy=round(ok / len(items), 4), cost_krw=round(krw), avg_input_tokens=round(tin))

    keys = [(n, m) for n in SCALES for m in ("full", "rag")]
    with ThreadPoolExecutor(6) as ex:
        judged = dict(ex.map(go, keys))
    summary = {"n_lines": len(items), "k": K,
               "recall": {f"{n}|{v}@{k}": round(sum(h) / len(h), 4) for (n, v, k), h in recall.items()},
               "judge": {f"{n}_{m}": v for (n, m), v in judged.items()}}
    OUT.mkdir(exist_ok=True)
    (OUT / "rag.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    for n in SCALES:
        print(f"프로젝트 {n:>3}개  recall@5 글자 {summary['recall'][f'{n}|text@5']:.1%} 전체신호 {summary['recall'][f'{n}|all@5']:.1%}  "
              f"전체 {judged[(n, 'full')]['accuracy']:.1%} ({judged[(n, 'full')]['avg_input_tokens']}토큰)  "
              f"후보 {judged[(n, 'rag')]['accuracy']:.1%} ({judged[(n, 'rag')]['avg_input_tokens']}토큰)")


if __name__ == "__main__":
    main()
