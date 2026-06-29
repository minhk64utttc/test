import json
import logging
import time
from typing import Any, Dict, List, Optional

from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import LLMResult
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from agent_worker.output_parser import parser as output_parser
from agent_worker.prompts import INITIAL_PLANNING_PROMPT, REFINE_PLAN_PROMPT
from agent_worker.tools import get_all_tools
from shared.config import get_llm
from shared.models import Draft
from shared.redis_client import redis_client

logger = logging.getLogger(__name__)


class StreamingCallbackHandler(BaseCallbackHandler):
    """
    Push nội dung LLM vào Redis để SSE đọc.

    Anthropic tool-calling agent không trigger on_llm_new_token token-by-token,
    nên ta dùng on_llm_end để lấy full text rồi chunk theo câu/đoạn.
    """

    def __init__(self, session_id: str):
        self.session_id = session_id

    # on_llm_new_token — chỉ chạy nếu LLM hỗ trợ true streaming
    def on_llm_new_token(self, token: str, **kwargs: Any) -> None:
        if token and token.strip():
            redis_client.push_stream_chunk(self.session_id, token)

    # on_llm_end — fallback: lấy full text, chia nhỏ rồi push từng chunk
    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        try:
            # Lấy text từ generation cuối cùng
            generations = response.generations
            if not generations:
                return
            last_gen = generations[-1]
            if not last_gen:
                return

            gen = last_gen[0]
            text = ""
            if hasattr(gen, "text") and gen.text:
                text = gen.text
            elif hasattr(gen, "message"):
                msg = gen.message
                if hasattr(msg, "content"):
                    content = msg.content
                    if isinstance(content, str):
                        text = content
                    elif isinstance(content, list):
                        # Anthropic trả list blocks — lấy text blocks
                        parts = [
                            b.get("text", "") for b in content
                            if isinstance(b, dict) and b.get("type") == "text"
                        ]
                        text = "\n".join(p for p in parts if p)

            if not text or not text.strip():
                return

            # Kiểm tra xem on_llm_new_token đã push chưa
            # Nếu chưa có gì trong stream buffer → push từng đoạn
            self._push_chunks(text)

        except Exception as e:
            logger.error(f"StreamingCallback.on_llm_end error: {e}")

    def _push_chunks(self, text: str) -> None:
        """Chia text thành chunks nhỏ, push lên Redis với delay nhỏ để giả lập typewriter."""
        # Chia theo câu (dấu . ! ? \n)
        import re
        sentences = re.split(r'(?<=[.!?\n])\s*', text)
        for sentence in sentences:
            if sentence.strip():
                redis_client.push_stream_chunk(self.session_id, sentence + " ")
                time.sleep(0.02)  # 20ms delay giữa các câu

    def on_agent_finish(self, finish, **kwargs: Any) -> None:
        # Signal kết thúc stream
        redis_client.push_stream_chunk(self.session_id, "__DONE__")


def _build_prompt(is_refine: bool) -> ChatPromptTemplate:
    system_template = REFINE_PLAN_PROMPT if is_refine else INITIAL_PLANNING_PROMPT
    return ChatPromptTemplate.from_messages([
        ("system", system_template),
        MessagesPlaceholder(variable_name="chat_history", optional=True),
        ("human", "{user_input}"),
        MessagesPlaceholder(variable_name="agent_scratchpad"),
    ])


def _build_chat_history(raw_history: List[Dict]) -> List:
    messages = []
    for item in raw_history[-10:]:
        role    = item.get("role", "user")
        content = item.get("content", "")
        if role == "user":
            messages.append(HumanMessage(content=content))
        else:
            messages.append(AIMessage(content=content))
    return messages


def run_agent_loop(
    session_id: str,
    user_input: str,
    draft: Draft,
    chat_history: List[Dict],
    is_refine: bool = False,
) -> Dict[str, Any]:
    try:
        llm      = get_llm()
        tools    = get_all_tools()
        prompt   = _build_prompt(is_refine)
        callback = StreamingCallbackHandler(session_id)

        agent    = create_tool_calling_agent(llm, tools, prompt)
        executor = AgentExecutor(
            agent=agent,
            tools=tools,
            verbose=True,
            max_iterations=10,
            handle_parsing_errors=True,
            callbacks=[callback],
        )

        preferences_str = json.dumps(draft.preferences or {}, ensure_ascii=False, indent=2)
        draft_str       = json.dumps(draft.to_dict(),       ensure_ascii=False, indent=2)
        lc_history      = _build_chat_history(chat_history)

        result = executor.invoke({
            "user_input":   user_input,
            "preferences":  preferences_str,
            "draft":        draft_str,
            "chat_history": lc_history,
        })

        raw_output = result.get("output", "")
        logger.debug(f"Agent output type={type(raw_output).__name__}: {str(raw_output)[:300]}")
        return output_parser.parse(raw_output)

    except Exception as e:
        logger.error(f"run_agent_loop error: {e}", exc_info=True)
        redis_client.push_stream_chunk(session_id, "__DONE__")
        return {"status": "error", "error": str(e)}
