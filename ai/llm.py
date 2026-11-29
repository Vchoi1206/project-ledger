# AI 초안, 검토: 최다정 (2026-11-27)
# OpenAI 호출(동기·Batch), 비용 기록, 비용 상한 확인. 키는 .env에서만 읽고 출력하지 않는다.
import csv
import io
import json
import os
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
COST_LOG = ROOT / "eval/cost_log.csv"
PRICES = json.loads((ROOT / "ai/prices.json").read_text())   # USD / 1M 토큰
BUDGET_KRW, STOP_RATIO = 80000, 0.8
USD_KRW = PRICES["_usd_krw"]


def client():
    from openai import OpenAI
    load_dotenv(ROOT / ".env")
    # gzip만 받는다: 설치된 Brotli 1.0.9가 httpx2의 brotli 해제와 안 맞아 응답을 못 읽는다 (2026-11-27)
    return OpenAI(default_headers={"Accept-Encoding": "gzip"})  # OPENAI_API_KEY 환경 변수를 읽는다


def spent_krw():
    if not COST_LOG.exists():
        return 0.0
    with open(COST_LOG, encoding="utf-8") as f:
        return sum(float(r["cost_krw"]) for r in csv.DictReader(f))


def check_budget(estimate_krw):
    """실행 전에 부른다: 써 온 돈 + 이번 예상이 상한의 80%를 넘으면 멈춘다"""
    total = spent_krw() + estimate_krw
    if total > BUDGET_KRW * STOP_RATIO:
        raise SystemExit(f"비용 멈춤: 누적+예상 {total:,.0f}원 > 상한 80% {BUDGET_KRW*STOP_RATIO:,.0f}원")
    return total


def cost_usd(model, tin, tout, batch):
    p = PRICES[model]
    return (tin * p["input"] + tout * p["output"]) / 1e6 * (0.5 if batch else 1.0)


def provider_of(model):
    """모델 이름 → 제공사. 예: 'claude-opus-5-5' → 'anthropic', 'gpt-6.1-terra' → 'openai' (ADR 016 결과)"""
    return "anthropic" if model.startswith("claude") else "openai"


def spent_by_provider():
    """제공사별 누적 원화. provider 칸이 생기기 전 줄은 모델 이름으로 정한다"""
    out = {}
    if COST_LOG.exists():
        with open(COST_LOG, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                k = r.get("provider") or provider_of(r["model"])
                out[k] = out.get(k, 0.0) + float(r["cost_krw"])
    return out


def log_cost(run, model, mode, calls, tin, tout, reused=False):
    """비용을 cost_log에 한 줄 남기고 원화로 돌려준다.
    reused=True: 이미 기록된 일괄 처리 결과를 다시 받은 것 → 새로 청구되지 않으므로 기록하지 않고 0원"""
    if reused:
        return 0.0
    usd = cost_usd(model, tin, tout, mode == "batch")
    new = not COST_LOG.exists()
    with open(COST_LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "run", "model", "mode", "calls", "input_tokens",
                        "output_tokens", "cost_usd", "cost_krw", "provider"])
        w.writerow([datetime.now().isoformat(timespec="seconds"), run, model, mode, calls,
                    tin, tout, round(usd, 4), round(usd * USD_KRW), provider_of(model)])
    return usd * USD_KRW


def run_batch(bodies, run, poll=20, timeout=3 * 3600, batch_id=None):
    """bodies: {custom_id: request_body}. → {custom_id: (답 문자열 또는 None, 입력 토큰, 출력 토큰)}
    batch_id: 이미 보낸 일괄 처리의 결과만 받아 온다 (다시 보내지 않아 비용이 다시 들지 않음)"""
    c = client()
    if batch_id:
        job, start = c.batches.retrieve(batch_id), time.time()
        return _wait_and_read(c, job, start, poll, timeout)
    lines = "\n".join(json.dumps({"custom_id": k, "method": "POST", "url": "/v1/chat/completions",
                                  "body": b}, ensure_ascii=False) for k, b in bodies.items())
    f = c.files.create(file=("batch.jsonl", io.BytesIO(lines.encode())), purpose="batch")
    job = c.batches.create(input_file_id=f.id, endpoint="/v1/chat/completions",
                           completion_window="24h", metadata={"run": run})
    return _wait_and_read(c, job, time.time(), poll, timeout)


def _wait_and_read(c, job, start, poll, timeout):
    while job.status not in ("completed", "failed", "expired", "cancelled"):
        if time.time() - start > timeout:
            c.batches.cancel(job.id)
            raise TimeoutError(f"batch {job.id} 시간 초과")
        time.sleep(poll)
        job = c.batches.retrieve(job.id)
    if job.status != "completed":
        raise RuntimeError(f"batch {job.status}: {job.errors}")
    out = {}
    for line in c.files.content(job.output_file_id).text.splitlines():
        r = json.loads(line)
        body = (r.get("response") or {}).get("body") or {}
        u = body.get("usage") or {}
        try:
            text = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            text = None
        out[r["custom_id"]] = (text, u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
    return out


def run_sync(bodies):
    """Batch가 안 될 때 대체. 같은 반환 형식"""
    c = client()
    out = {}
    for k, b in bodies.items():
        try:
            r = c.chat.completions.create(**b)
            out[k] = (r.choices[0].message.content, r.usage.prompt_tokens, r.usage.completion_tokens)
        except Exception as e:  # 호출 실패도 결과로 남기고 계속 (그 줄은 사람에게)
            out[k] = (None, 0, 0)
            print("호출 실패", k, type(e).__name__)
    return out
