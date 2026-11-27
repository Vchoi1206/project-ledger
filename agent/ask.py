# AI 초안, 검토: 최다정 (2026-11-27)
# 실행: python -m agent.ask "질문" --role manager --person 3   (실제 LLM: 비용 발생)
#       python -m agent.ask "질문" --fake workload '{"start":"2026-11-01","end":"2026-11-30"}'
import argparse
import asyncio
import json

from agent import qa

p = argparse.ArgumentParser()
p.add_argument("question")
p.add_argument("--role", default="member", choices=["member", "manager", "all"])
p.add_argument("--person", type=int, default=1)
p.add_argument("--fake", nargs=2, metavar=("TOOL", "ARGS_JSON"), help="가짜 LLM으로 도구 하나 부르기")
a = p.parse_args()

model = None
if a.fake:
    from agent.fake import ScriptedLLM
    model = ScriptedLLM(plan=[(a.fake[0], json.loads(a.fake[1]))], answer="(가짜 LLM 답)")
else:
    from ai import llm
    print(f"예상: LLM 호출 최대 {qa.MAX_TOOL_CALLS + 1}번 ({qa.MODEL})")
    llm.check_budget(50)

r = asyncio.run(qa.ask(a.question, a.role, a.person, model=model))
for i, s in enumerate(r["steps"], 1):
    print(f"[{i}] {s['tool']}({json.dumps(s['args'], ensure_ascii=False)}) → {qa.summarize(s['result'])}")
print("\n답:", r["answer"])
if not a.fake:
    krw = llm.log_cost("qa_ask", qa.MODEL, "sync", r["tool_calls"] + 1, *r["tokens"])
    print(f"비용: {krw:.1f}원")
