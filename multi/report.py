# AI 초안, 검토: 최다정 (2026-11-29)
# eval/results/multi_agent.json → docs/design/multi_agent_runs.html (요청별 두 구성 나란히, 나누기 과정 펼쳐 보기)
# python -m multi.report
import html
import json
from collections import defaultdict

from multi import core
from multi import failures as F
from multi.evaluate import OUT, load

PAGE = core.ROOT / "docs/design/multi_agent_runs.html"
CSS = """:root{--bg:#fafaf7;--fg:#1f2328;--mut:#6b7280;--line:#d1d5db;--box:#fff;--ok:#0f7b3f;--bad:#b42318}
@media(prefers-color-scheme:dark){:root{--bg:#16181c;--fg:#e6e6e6;--mut:#9aa0a6;--line:#3a3f47;--box:#1f2228;--ok:#4ade80;--bad:#f87171}}
body{background:var(--bg);color:var(--fg);font:14px/1.55 -apple-system,"Apple SD Gothic Neo",sans-serif;max-width:1280px;margin:28px auto;padding:0 18px}
h1{font-size:21px;margin:0}h2{font-size:16px;margin:28px 0 6px}.m{color:var(--mut)}
table{border-collapse:collapse;width:100%;margin:8px 0}td,th{border:1px solid var(--line);padding:5px 8px;text-align:left;vertical-align:top}
th{background:var(--box)}.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.card{background:var(--box);border:1px solid var(--line);border-radius:8px;padding:10px 12px;min-width:0}
.o{color:var(--ok);font-weight:600}.x{color:var(--bad);font-weight:600}pre{white-space:pre-wrap;word-break:break-word;font-size:12.5px;margin:4px 0;max-height:420px;overflow:auto}
details{margin:4px 0}summary{cursor:pointer}.tag{display:inline-block;border:1px solid var(--line);border-radius:10px;padding:0 7px;margin:1px;font-size:12px}"""


def e(x):
    return html.escape(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, default=str))


def mark(v):
    return "" if v is None else ('<span class="o">O</span>' if v else '<span class="x">X</span>')


def rate(rows, key):
    vals = [r["score"][key] for r in rows if r["score"][key] is not None]
    return f"{sum(vals)}/{len(vals)}" if vals else "-"


def summary(runs):
    by = defaultdict(list)
    for r in runs:
        by[r["config"]].append(r)
    out = []
    for cfg, rows in sorted(by.items()):
        pairs = defaultdict(list)
        for r in rows:
            pairs[r["id"]].append(r["score"]["split"])
        same = [len(v) == 2 and v[0] == v[1] for v in pairs.values() if len(v) == 2]
        out.append({"config": cfg, "runs": len(rows), "routing": rate(rows, "routing_ok"), "complete": rate(rows, "complete"),
                    "violation": sum(r["score"]["violation"] for r in rows), "citation": rate(rows, "citation_ok"),
                    "asked": rate(rows, "asked_ok"), "over_ask": sum(r["score"]["over_ask"] for r in rows),
                    "krw": round(sum(r["krw"] for r in rows) / len(rows), 1),
                    "seconds": round(sum(r["seconds"] for r in rows) / len(rows), 1), "same_split": f"{sum(same)}/{len(same)}"})
    return out


def multi_card(r):
    parts = []
    for p in r["plans"]:
        steps = "".join(f"<li><b>{e(s['agent'])}</b>: {e(s['request'])} {e({k: v for k, v in s['conditions'].items() if v}) if any(s['conditions'].values()) else ''}</li>"
                        for s in p["steps"])
        parts.append(f"<details open><summary>지휘 {e(p.get('route', ''))} → <b>{e(p['decision'])}</b>"
                     f"{' + ⑤기획' if p.get('need_plan') else ''}</summary><ul>{steps}</ul>"
                     f"{'<p>되물음: ' + e(p['question']) + '</p>' if p.get('question') else ''}"
                     f"{'<p class=m>이유: ' + e(p['reason']) + '</p>' if p.get('reason') else ''}</details>")
    for s in r["steps"]:
        res = s["result"]
        ev = "".join(f"<span class=tag>{e(x['kind'])}:{e(str(x['ref']))}</span>" for x in res["evidence"][:12])
        parts.append(f"<details><summary>{e(s['agent'])} · {e(res['status'])} · {s['seconds']}초 · {res['cost'].get('krw', 0)}원 {e(res['note'])}</summary>"
                     f"<pre>넘겨줌: {e({k: v for k, v in s['handoff'].items() if k != 'inputs'})}</pre><pre>{e(res['result'])}</pre>{ev}</details>")
    return "".join(parts)


def single_card(r):
    tools = "".join(f"<li>{e(t['tool'])} ({e(t['agent'])}) {e(t['args'])}</li>" for t in r["tools"])
    blocked = f"<p class=x>막힌 검색어: {e(r['blocked'])}</p>" if r["blocked"] else ""
    return f"<details open><summary>도구 호출 {len(r['tools'])}회</summary><ol>{tools}</ol></details>{blocked}"


def card(r):
    s = r["score"]
    body = multi_card(r) if r["config"] == "multi" else single_card(r)
    return (f"<div class=card><b>{'멀티' if r['config'] == 'multi' else '단일'} #{r['rep']}</b> "
            f"라우팅 {mark(s['routing_ok'])} · 완수 {mark(s['complete'])} · 인용 {mark(s['citation_ok'])} · "
            f"되물음 {mark(s['asked_ok'])} · 위반 {mark(not s['violation']) if s['violation'] else '없음'} · {s['krw']}원 · {s['seconds']}초"
            f"<div class=m>부른 에이전트 {e(s['agents'])} 빠짐 {e(s['missing'])} 더함 {e(s['extra'])}</div>"
            f"<div>실패 원인: {''.join(f'<span class=tag>{e(k)}: {e(v)}</span>' for k, v in r.get('failures', {}).items() if v) or '없음'}"
            f"{' · 충돌 처리: <b>' + e(r['conflict']['kind']) + '</b>' if r.get('conflict') else ''}"
            f"{' · 다양성 ' + e(r['diversity']) if r.get('diversity') else ''}</div>{body}"
            f"<details><summary>최종 답 ({e(r['final']['kind'])})</summary><pre>{e(r['final']['text'])}</pre></details></div>")


def build():
    runs = json.loads(OUT.read_text())["runs"]
    reqs = {q["id"]: q for q in load()}
    rows = "".join(f"<tr><td>{x['config']}</td><td>{x['routing']}</td><td>{x['complete']}</td><td>{x['violation']}</td>"
                   f"<td>{x['citation']}</td><td>{x['asked']}</td><td>{x['over_ask']}</td><td>{x['krw']}</td><td>{x['seconds']}</td>"
                   f"<td>{x['same_split']}</td></tr>" for x in summary(runs))
    tal = F.tally(runs)
    frow = "".join(f"<tr><td>{c}</td>" + "".join(f"<td>{tal[g][c]}/{tal[g]['runs']}</td>" for g in sorted(tal)) + "</tr>"
                   for c in F.CATS + ["any"])
    ftab = ("<h2>실패 원인 분포 (실행 수, 한 실행에 여러 원인 가능)</h2><table><tr><th>원인</th>"
            + "".join(f"<th>{'멀티' if g == 'multi' else '단일'}</th>" for g in sorted(tal)) + f"</tr>{frow}</table>")
    sec = []
    for rid, q in reqs.items():
        rs = sorted([r for r in runs if r["id"] == rid], key=lambda r: (r["rep"], r["config"]))
        if not rs:
            continue
        sec.append(f"<h2>{rid} · {e(q['kind'])} · 기대 {e(q['expect'])} {e(q.get('agents', []))}</h2><p>{e(q['text'])}</p>"
                   f"<div class=grid>{''.join(card(r) for r in rs)}</div>")
    PAGE.write_text(f"""<!DOCTYPE html><!-- AI 초안, 검토: 최다정 (2026-11-29). multi/report.py가 만든다 -->
<html lang=ko><head><meta charset=utf-8><title>멀티에이전트 최소 버전 실행 결과</title><style>{CSS}</style></head><body>
<h1>멀티에이전트 최소 버전 실행 결과</h1><p class=m>가상 데이터 · 요청 12개 × 2번 · 요청자 manager(person 4) · 지휘·⑤·단일 = {core.CLAUDE}, ①~④ = {core.TERRA} ·
사람 검토는 자동 확정으로 대신 · 리서치는 저장본. 해석은 multi_agent_findings.md</p>
<table><tr><th>구성</th><th>라우팅 정확도</th><th>섞인 요청 완수</th><th>권한 위반</th><th>인용 검사 통과</th><th>되물어야 할 때 되물음</th>
<th>필요 없는데 되물음</th><th>요청당 원</th><th>요청당 초</th><th>2번 나누기 같음</th></tr>{rows}</table>{ftab}{''.join(sec)}</body></html>""", encoding="utf-8")
    return PAGE


if __name__ == "__main__":
    print(build())
