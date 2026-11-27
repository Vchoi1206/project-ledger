# AI 초안, 검토: 최다정 (2026-11-27)
# 터미널 시연: python -m kickoff.run --thread demo1 [--llm]
# 검토 화면에서 q를 누르고 끈 뒤, 같은 --thread로 다시 실행하면 멈춘 곳부터 이어진다.
import argparse
import json
import sqlite3

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from kickoff import drafter as dr
from kickoff.graph import build
from kickoff.tools import stdio_server

DB, CK = "data/generated/mcp_demo.db", "data/generated/kickoff_checkpoints.sqlite"
REQ = {"name_hint": "2026 가상 연말 감사 행사", "type_code": "event",
       "start": "2026-11-15", "end": "2026-12-31", "candidates": [1, 2, 3]}


def show(step):
    for node, change in step.items():
        print(f"[{node}] → {json.dumps(change, ensure_ascii=False, default=str)[:300]}")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--thread", default="demo1"); a.add_argument("--llm", action="store_true")
    a.add_argument("--reviewer", type=int, default=3)   # 검토·확정하는 사람
    args = a.parse_args()
    saver = SqliteSaver(sqlite3.connect(CK, check_same_thread=False))
    g = build(stdio_server(DB), DB, dr.llm_drafter() if args.llm else dr.fake_drafter, saver)
    cfg = {"configurable": {"thread_id": args.thread}}
    nxt = None if g.get_state(cfg).next else {"request": REQ}   # 멈춘 thread면 이어서
    if nxt is None:
        print(f"이어서 시작: {args.thread} (멈춘 곳: {g.get_state(cfg).next})")
    while True:
        for step in g.stream(nxt, cfg, stream_mode="updates"):
            show(step)
        st = g.get_state(cfg)
        if not st.next:
            print("끝:", st.values.get("project_id")); return
        ans = input("검토 [y=확정 / 수정 의견 입력 / q=끄기]: ").strip()
        if ans == "q":
            print("저장하고 끔. 같은 --thread로 다시 실행하세요."); return
        nxt = Command(resume={"decision": "confirm", "reviewer": args.reviewer} if ans == "y" else {"decision": "revise", "comment": ans})


if __name__ == "__main__":
    main()
