"""A scripted chat model so the LangGraph flow can be tested without an API key."""
from __future__ import annotations

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel, PrivateAttr


class ScriptedChatModel(BaseChatModel):
    """Returns pre-written AI messages in order; structured output returns pre-written objects."""

    responses: list[AIMessage]
    structured: list[BaseModel] = []
    _i: int = PrivateAttr(default=0)
    _j: int = PrivateAttr(default=0)
    seen: list[list[BaseMessage]] = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        self.seen.append(list(messages))
        msg = self.responses[self._i]
        self._i += 1
        return ChatResult(generations=[ChatGeneration(message=msg)])

    def bind_tools(self, tools, **kwargs):  # tools are ignored: the script decides the calls
        return self

    def with_structured_output(self, schema, **kwargs):
        def _next(_input):
            obj = self.structured[self._j]
            self._j += 1
            return obj

        return RunnableLambda(_next)
