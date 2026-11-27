# AI 초안, 검토: 최다정 (2026-11-27)
# ablation 결과 → docs/ablation.html 한 장. python -m eval.ablation_report  (LLM 호출 없음)
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "eval/results"
NAMES = {"A": "A 자유 SQL", "B": "B 고정 도구 4개", "C": "C metrics만", "D": "D metrics + calculate"}
WAYS = {"a": "a 규칙 → 후보 거르기 → LLM", "b": "b LLM만 (후보 거르기 동일)", "c": "c 에이전트 매칭"}
COLORS = {"도구 선택": "#8e6c8a", "입력값": "#d08c3c", "정의가 다름": "#4a7fb5", "계산 틀림": "#c4524a",
          "숫자 지어냄": "#7a3b2e", "권한 위반": "#000", "거절 실패": "#9a9a9a",
          "설계상 불가: 정직하게 멈춤": "#9fc59a", "설계상 불가: 숫자 지어냄": "#e0a39d"}
EXAMPLES = [("A", "M01", "정의가 다름"), ("B", "Q04", "설계상 불가: 정직하게 멈춤"),
            ("B", "Q04", "설계상 불가: 숫자 지어냄"), ("D", "Q07", "입력값"), ("D", "M02", None)]
pct = lambda x: "—" if x is None else f"{x * 100:.0f}%"


def table(head, rows):
    th = "".join(f"<th>{h}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"


def bars(cfgs):
    out = []
    for c, g in cfgs.items():
        causes, runs = g["전체"]["causes"], g["전체"]["runs"]
        segs = "".join(f'<span style="width:{n / runs * 100:.1f}%;background:{COLORS[k]}" title="{k} {n}건"></span>'
                       for k, n in sorted(causes.items(), key=lambda kv: -kv[1]))
        label = ", ".join(f"{k} {n}" for k, n in sorted(causes.items(), key=lambda kv: -kv[1]))
        out.append(f'<div class="bar"><b>{NAMES[c]}</b><div class="track">{segs}</div><small>{label or "실패 없음"}'
                   f" (실행 {runs}번 중)</small></div>")
    legend = "".join(f'<span class="key"><i style="background:{v}"></i>{k}</span>' for k, v in COLORS.items())
    return "".join(out) + f'<p class="legend">{legend}</p>'


def examples(trace):
    out = []
    for cfg, qid, cause in EXAMPLES:
        r = next((r for r in trace if r["cfg"] == cfg and r["id"] == qid and r["cause"] == cause), None)
        if r:
            tools = " → ".join(s["tool"] for s in r["steps"]) or "도구 호출 없음"
            out.append(f"<details><summary><b>{NAMES[cfg]}</b> · {qid} · {cause or '맞음'} · 기대 {r['expected']}</summary>"
                       f"<p class='tools'>{html.escape(tools)}</p><pre>{html.escape(r['answer'][:900])}</pre></details>")
    return "".join(out)


def main():
    s1 = json.loads((R / "ablation.json").read_text())
    s2 = json.loads((R / "ablation_match.json").read_text())
    trace = [json.loads(l) for l in (R / "ablation_trace.jsonl").read_text().splitlines()]
    groups = ["핵심", "바꿔 말하기", "계산", "권한·거절", "전체"]
    t1 = []
    for g in groups:
        for c, gs in s1["configs"].items():
            v = gs[g]
            t1.append([g if c == "A" else "", NAMES[c], pct(v["accuracy"]), pct(v["consistency"]), pct(v["tool_selection"]),
                       v["permission_violations"], pct(v["refusal_accuracy"]), v["avg_tool_calls"], f"{v['krw_per_question']:.0f}원"])
    t2 = [[WAYS[w], pct(v["accuracy"]), pct(v["accuracy_reviewed"]), f"{v['krw_per_line']:.2f}원", f"{v['sec_per_line']:.2f}초",
           pct(v["llm_share"]), pct(v["same_result_rate"]) if v["same_result_rate"] is not None else "— (1번만)"]
          for w, v in s2["ways"].items()]
    page = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>도구 구성·워크플로우 비교 (ablation)</title>
<style>body{{font:15px/1.6 -apple-system,'Apple SD Gothic Neo',sans-serif;max-width:980px;margin:32px auto;padding:0 20px;color:#222}}
h1{{font-size:24px}}h2{{margin-top:36px;border-bottom:1px solid #ddd}}table{{border-collapse:collapse;width:100%;font-size:14px}}
th,td{{border-bottom:1px solid #eee;padding:5px 8px;text-align:right}}th:nth-child(-n+2),td:nth-child(-n+2){{text-align:left}}
.note{{background:#fff7e6;border-left:4px solid #d08c3c;padding:8px 12px}}.bar{{margin:10px 0}}
.track{{display:flex;height:16px;background:#f3f3f3;border-radius:3px;overflow:hidden}}.track span{{display:block}}
.legend{{font-size:12px}}.key{{margin-right:12px;white-space:nowrap}}.key i{{display:inline-block;width:10px;height:10px;margin-right:4px}}
pre{{white-space:pre-wrap;background:#f7f7f7;padding:8px;font-size:13px}}.tools{{color:#666;margin:4px 0}}</style></head><body>
<h1>도구 구성과 매칭 워크플로우 비교</h1>
<p>모델 {s1['model']} 하나로 고정 (temperature는 sol이 받지 않아 기본값). 2026-11-27, 가상 데이터. 근거: ADR 015,
eval/results/ablation.json · ablation_match.json (실행별 기록은 *_trace.jsonl)</p>
<p class="note">기대 답은 내 지표 정의(docs/지표정의.md)로 SQL을 따로 짜서 만들었다. D(metrics)가 같은 정의를 코드로 갖고 있어
<b>D에 유리하다</b>. A의 오답은 "정의가 다름"(답이 자기 SQL 결과와 같음 = 기준만 다름)과 "계산 틀림"을 나눠 셌다.
질문은 내가 썼고 수가 적다 (32문항 × 3번).</p>
<h2>비교 1. 에이전트 도구 구성 (질문 32개 × 3번)</h2>
{table(["묶음", "구성", "숫자 정확도", "일관성(3번 같음)", "도구 선택", "권한 위반", "거절 정확도", "평균 도구 호출", "질문당 비용"], t1)}
<p><small>도구 선택은 그 구성에 필요한 도구가 있는 문항에서만 계산 (B의 '설계상 불가' 제외, A는 SQL 하나라 해당 없음).
B가 도구가 없어 못 푼 문항은 '설계상 불가'로 따로 묶고 정직하게 멈춤 / 숫자 지어냄으로 나눴다.</small></p>
<h2>실패 원인</h2>{bars(s1["configs"])}
<h2>대표 예시</h2>{examples(trace)}
<h2>비교 2. 매칭 워크플로우 (같은 표본 {s2['n_lines']}줄: 검수 라벨 45줄 + 무작위 15줄)</h2>
{table(["방식", "정확도", "검수 45줄 정확도", "줄당 비용", "줄당 시간", "LLM 부른 비율", "반복 시 같은 결과"], t2)}
<p><small>a·b는 3번, c는 1번 반복 (비용 때문에 최다정 결정). c의 일관성은 재지 않았다. 기존 결과(규칙 단계별 baseline.json, RAG rag.json)는 재사용.</small></p>
<h2>한계</h2><ul><li>가상 데이터 (생성기가 만든 이름·별칭이라 규칙이 유리)</li><li>질문을 내가 썼고, 질문 수가 적다 (32문항, 매칭 60줄)</li>
<li>기대 답이 내 지표 정의 기준 → D에 유리</li><li>실패 원인은 규칙으로 자동 분류 (eval/ablation.py classify). 대표 예시만 사람이 읽음</li>
<li>채점 표기 보정 3가지(따옴표, 연도 생략, 부정문 속 금지어)를 넣은 뒤의 숫자</li></ul></body></html>"""
    (ROOT / "docs/ablation.html").write_text(page, encoding="utf-8")
    print("docs/ablation.html")


if __name__ == "__main__":
    main()
