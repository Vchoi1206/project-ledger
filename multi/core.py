# AI 초안, 검토: 최다정 (2026-11-29)
# 멀티에이전트 최소 버전의 공통 부품: 넘겨주기·돌려받기 형식, 호출 계량기, 검색어 검사, 인용 검사, LLM 호출.
# 설계: docs/design/multi_agent.md 2·3·5장, ADR 016
import json
import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data/generated/ledger.db"          # ledger.db 복사본 (worktree 안, 가상 데이터)
DRAFT_DB = ROOT / "data/generated/multi_drafts.db"   # 착수 '자동 확정' 결과가 가는 초안 DB (실제 DB 아님)
DATA = ROOT / "data/multi"
TODAY = date(2026, 11, 29)

CLAUDE = "claude-opus-5-5"     # 지휘·⑤·단일 에이전트 (최다정 선택: Claude, 2026-11-29)
TERRA = "gpt-6.1-terra"        # ①②③④ (ADR 016 결정 5)
ORCH_LIMIT, AGENT_LIMIT = 3, 6   # 호출 상한: 지휘 3 + 하위 각 6 (구현 후 운영 데이터로 조정)
STALE_DAYS = 90                  # 리서치 출처 재확인 기준
STATUSES = ("ok", "partial", "refused", "unknown", "failed")


# ---------- 넘겨주기 / 돌려받기 ----------
def handoff(task, request, requester, conditions=None, inputs=None, limit=AGENT_LIMIT):
    """requester는 하네스가 넣는다. 지휘 LLM이 만든 값은 여기 들어오지 않는다"""
    return {"task": task, "request": request, "conditions": conditions or {},
            "requester": dict(requester), "inputs": inputs or [], "limits": {"calls": limit}}


def result(status, result=None, evidence=None, cost=None, note=""):
    """예: result("ok", {...}, [{"kind": "문서", "ref": "a.md"}]) → 돌려받기 형식.
    근거 없는 ok는 failed로 바꾼다 (설계서 3장)"""
    if status not in STATUSES:
        raise ValueError(f"모르는 status: {status}")
    if status == "ok" and not evidence:
        status, note = "failed", (note + " 근거 없음").strip()
    return {"status": status, "result": result, "evidence": evidence or [],
            "cost": cost or {}, "note": note}


# ---------- 호출 계량기 ----------
class LimitHit(Exception):
    pass


@dataclass
class Meter:
    """에이전트 하나의 호출 수·토큰·비용. 상한을 넘으면 LimitHit"""
    name: str
    limit: int
    calls: int = 0
    usage: dict = field(default_factory=dict)    # model → [calls, tin, tout]

    def tick(self):
        if self.calls >= self.limit:
            raise LimitHit(f"{self.name} 호출 상한 {self.limit}회")
        self.calls += 1

    def add(self, model, tin, tout):
        u = self.usage.setdefault(model, [0, 0, 0])
        u[0] += 1; u[1] += tin; u[2] += tout

    def krw(self):
        from ai.llm import USD_KRW, cost_usd
        return round(sum(cost_usd(m, ti, to, False) for m, (_, ti, to) in self.usage.items()) * USD_KRW, 1)

    def summary(self):
        return {"calls": self.calls, "krw": self.krw(),
                "by_model": {m: {"calls": c, "tokens_in": ti, "tokens_out": to} for m, (c, ti, to) in self.usage.items()}}


def log_meters(run, meters):
    """요청 하나가 끝난 뒤 모델별로 묶어 eval/cost_log.csv에 남긴다"""
    from ai.llm import log_cost
    total = {}
    for m in meters:
        for model, (c, ti, to) in m.usage.items():
            t = total.setdefault(model, [0, 0, 0])
            t[0] += c; t[1] += ti; t[2] += to
    return sum(log_cost(run, model, "sync", c, ti, to) for model, (c, ti, to) in total.items())


# ---------- 외부 유출 방지: 검색어 검사 ----------
_PATTERNS = [(r"\d{6,}", "숫자 6자리 이상"), (r"[\w.+-]+@[\w-]+\.[\w.]+", "이메일"),
             (r"01[016789]-?\d{3,4}-?\d{4}", "전화번호")]


def internal_names(db=DB):
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
        people = [r[0] for r in c.execute("SELECT name FROM persons")]
        units = [r[0] for r in c.execute("SELECT name FROM units WHERE unit_type != '기관'")]
    return people, units


def check_query(q, names=None):
    """검색어 → 막을 이유 목록 (빈 목록이면 통과).
    예: '최성호 수료식 사례' → ['사람 이름: 최성호'],  '수료식 운영 사례' → []"""
    people, units = names or internal_names()
    why = [f"사람 이름: {p}" for p in people if p in q]
    why += [f"내부 조직: {u}" for u in units if u in q]
    why += [label for pat, label in _PATTERNS if re.search(pat, q)]
    return why


# ---------- 인용 검사 ----------
CITE = re.compile(r"\[(문서|출처|DB):([^\]]+)\]")
NUM_UNIT = re.compile(r"\d[\d,.]*\s*(명|시간|원|만 원|%|건|회|분)")


def check_citations(text, docs, sources, db_refs):
    """⑤ 초안의 인용이 넘겨받은 자료에 있는지, 숫자 줄에 인용이 있는지 본다.
    docs: 파일 이름 집합, sources: 출처 번호 집합(str), db_refs: DB 근거 이름 집합.
    예: '- 약 80명 [문서:a.md]' + docs={'a.md'} → ok"""
    errors, n = [], 0
    allowed = {"문서": set(docs), "출처": {str(s) for s in sources}, "DB": set(db_refs)}
    for line in text.splitlines():
        cites = CITE.findall(line)
        n += len(cites)
        for kind, ref in cites:
            if ref.strip() not in allowed[kind]:
                errors.append(f"없는 인용 [{kind}:{ref}]")
        if NUM_UNIT.search(line) and not cites:
            errors.append(f"숫자에 인용 없음: {line.strip()[:40]}")
    return {"ok": not errors and n > 0, "errors": errors if n else errors + ["인용이 하나도 없음"], "citations": n}


# ---------- LLM 호출 ----------
def anthropic_client(async_=False):
    """키는 .env 값을 쓴다 (셸에 남은 예전 ANTHROPIC_API_KEY가 있어도 .env가 이긴다, 2026-11-29 401 원인).
    gzip만 받는다: OpenAI 쪽과 같은 Brotli 1.0.9 문제 (ai/llm.py)"""
    import anthropic
    from dotenv import dotenv_values
    kw = {"api_key": dotenv_values(ROOT / ".env").get("ANTHROPIC_API_KEY"),
          "default_headers": {"Accept-Encoding": "gzip"}}
    return anthropic.AsyncAnthropic(**kw) if async_ else anthropic.Anthropic(**kw)


def claude_json(meter, system, user, schema, max_tokens=4000):
    """Claude 한 번 → JSON. output_config.format으로 형식을 강제한다"""
    meter.tick()
    r = anthropic_client().messages.create(
        model=CLAUDE, max_tokens=max_tokens, system=system, output_config={
            "effort": "low", "format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": user}])
    meter.add(CLAUDE, r.usage.input_tokens, r.usage.output_tokens)
    text = next(b.text for b in r.content if b.type == "text")
    return json.loads(text)


def terra_json(meter, system, user, schema, name="out"):
    """terra 한 번 → JSON (strict json_schema)"""
    from ai.llm import client
    meter.tick()
    r = client().chat.completions.create(
        model=TERRA,     # terra는 temperature 0을 받지 않는다 (400, 2026-11-29 확인). 기본값으로
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        response_format={"type": "json_schema", "json_schema": {"name": name, "schema": schema, "strict": True}})
    meter.add(TERRA, r.usage.prompt_tokens, r.usage.completion_tokens)
    return json.loads(r.choices[0].message.content)


def load_env():
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")


def timed(fn, *a, **kw):
    t0 = time.monotonic()
    out = fn(*a, **kw)
    return out, round(time.monotonic() - t0, 1)
