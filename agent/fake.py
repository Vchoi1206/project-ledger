# AI 초안, 검토: 최다정 (2026-11-27)
# 가짜 LLM: 정해 둔 순서대로 도구를 부르고 마지막에 정해 둔 답을 낸다. 비용 0, 테스트용.
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class ScriptedLLM(BaseChatModel):
    """plan: [("도구", {입력}), ...], answer: 최종 답. 차례로 한 단계씩 낸다."""
    plan: list = []
    answer: str = ""

    def bind_tools(self, tools, **kw):
        return self                              # 도구 목록은 안 본다 (흉내)

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        done = sum(len(getattr(m, "tool_calls", []) or []) for m in messages)
        if done < len(self.plan):
            name, args = self.plan[done]
            msg = AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"c{done}"}])
        else:
            msg = AIMessage(content=self.answer)
        return ChatResult(generations=[ChatGeneration(message=msg)])

    @property
    def _llm_type(self):
        return "scripted"
