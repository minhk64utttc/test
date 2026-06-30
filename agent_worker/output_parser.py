import json
import logging
import re
from typing import Any, Dict, List, Union

logger = logging.getLogger(__name__)


class AgentOutputParser:
    """
    Parse output từ LLM — hỗ trợ:
      - str thuần
      - list (tool_use + text blocks từ Anthropic)
      - dict (JSON trực tiếp)
    Trả về:
      - {"status": "pending_question", "question": "..."}
      - {"status": "final_plan", "plan": "...", "activities": [...], "total_cost": 0}
      - {"status": "error", "error": "..."}
    """

    ASK_KEYWORDS    = {"asking_user", "ask", "need_info", "need_more_info", "clarify"}
    FINAL_KEYWORDS  = {"finalize", "final", "done", "complete", "finished"}

    # ------------------------------------------------------------------ #
    #  PUBLIC
    # ------------------------------------------------------------------ #
    def parse(self, output: Any) -> Dict[str, Any]:
        """Nhận output thô từ AgentExecutor (str | list | dict)."""
        text = self._normalize_to_str(output)

        if not text:
            return {"status": "error", "error": "Empty response from LLM"}

        json_data = self._extract_json(text)
        if json_data:
            return self._parse_json(json_data, text)

        # Không có JSON → phân tích text thuần
        # Nếu text kết thúc bằng câu hỏi → pending_question
        if self._looks_like_question(text):
            return {
                "status": "pending_question",
                "question": text.strip(),
            }

        # Còn lại → coi là final plan
        return {
            "status": "final_plan",
            "plan": text.strip(),
            "activities": [],
            "total_cost": 0,
        }

    # ------------------------------------------------------------------ #
    #  NORMALIZE — đây là chỗ fix lỗi chính
    # ------------------------------------------------------------------ #
    def _normalize_to_str(self, output: Any) -> str:
        """
        Chuyển bất kỳ kiểu output nào về str.
        - str  → giữ nguyên
        - list → ghép các text block (bỏ qua tool_use, tool_result blocks)
        - dict → json.dumps
        - else → str()
        """
        if isinstance(output, str):
            return output

        if isinstance(output, list):
            parts = []
            for block in output:
                if isinstance(block, str):
                    parts.append(block)
                elif isinstance(block, dict):
                    block_type = block.get("type", "")
                    # Chỉ lấy text block, bỏ tool_use / tool_result
                    if block_type == "text":
                        parts.append(block.get("text", ""))
                    elif block_type not in ("tool_use", "tool_result", "image", "document"):
                        # Block không rõ type → thử lấy text field
                        text_val = block.get("text") or block.get("content") or ""
                        if text_val:
                            parts.append(str(text_val))
                elif hasattr(block, "text"):
                    # LangChain content block object
                    parts.append(str(block.text))
                elif hasattr(block, "content"):
                    parts.append(str(block.content))
            return "\n".join(p for p in parts if p).strip()

        if isinstance(output, dict):
            # Nếu dict đã có cấu trúc hợp lệ → trả thẳng
            if "NEXT_STEP" in output or "status" in output:
                return json.dumps(output, ensure_ascii=False)
            # Thử lấy field text/content
            for key in ("text", "content", "output", "answer"):
                if key in output:
                    return self._normalize_to_str(output[key])
            return json.dumps(output, ensure_ascii=False)

        return str(output)

    # ------------------------------------------------------------------ #
    #  EXTRACT JSON
    # ------------------------------------------------------------------ #
    def _extract_json(self, text: str) -> Dict | None:
        # Xoá markdown fences
        cleaned = re.sub(r"```(?:json)?", "", text).replace("```", "").strip()

        # Thử parse toàn bộ
        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        # Tìm {} block đầu tiên
        match = re.search(r"\{[\s\S]*?\}", cleaned)
        if match:
            try:
                parsed = json.loads(match.group())
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass

        # Tìm {} block lớn nhất (greedy)
        match = re.search(r"\{[\s\S]*\}", cleaned)
        if match:
            try:
                parsed = json.loads(match.group())
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass

        return None

    # ------------------------------------------------------------------ #
    #  PARSE JSON
    # ------------------------------------------------------------------ #
    def _parse_json(self, data: Dict, raw_text: str) -> Dict[str, Any]:
        next_step = str(data.get("NEXT_STEP", "")).lower().strip()

        if next_step in self.ASK_KEYWORDS:
            question = data.get("QUESTION") or data.get("question") or raw_text
            return {
                "status": "pending_question",
                "question": self._to_str(question),
            }

        if next_step in self.FINAL_KEYWORDS:
            plan       = data.get("PLAN") or data.get("plan") or raw_text
            activities = data.get("ACTIVITIES") or data.get("activities") or []
            total_cost = self._to_float(data.get("TOTAL_COST") or data.get("total_cost"))
            return {
                "status": "final_plan",
                "plan": self._to_str(plan),
                "activities": activities if isinstance(activities, list) else [],
                "total_cost": total_cost,
            }

        # NEXT_STEP không xác định → fallback final
        logger.warning(f"Unknown NEXT_STEP='{next_step}' → fallback final_plan")
        plan = data.get("PLAN") or data.get("plan") or raw_text
        return {
            "status": "final_plan",
            "plan": self._to_str(plan),
            "activities": [],
            "total_cost": 0,
        }

    # ------------------------------------------------------------------ #
    #  HELPERS
    # ------------------------------------------------------------------ #
    @staticmethod
    def _looks_like_question(text: str) -> bool:
        """
        Kiểm tra xem text thuần có phải đang hỏi user không.
        Điều kiện: câu cuối cùng (không rỗng) kết thúc bằng dấu ?
        hoặc text chứa cụm từ hỏi phổ biến ở cuối.
        """
        sentences = [s.strip() for s in re.split(r'[\n.!]', text) if s.strip()]
        if not sentences:
            return False
        last = sentences[-1]
        if last.endswith('?'):
            return True
        question_endings = [
            'không?', 'chưa?', 'nhé?', 'được không', 'có muốn',
            'would you like', 'do you want', 'shall i',
        ]
        last_lower = last.lower()
        return any(last_lower.endswith(q) or q in last_lower[-60:] for q in question_endings)

    @staticmethod
    def _to_str(val: Any) -> str:
        if isinstance(val, str):
            return val.strip()
        if isinstance(val, list):
            # list of content blocks
            parts = []
            for item in val:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict):
                    parts.append(item.get("text") or item.get("content") or "")
            return "\n".join(p for p in parts if p).strip()
        return str(val).strip()

    @staticmethod
    def _to_float(val: Any) -> float:
        try:
            return float(val or 0)
        except (TypeError, ValueError):
            return 0.0


parser = AgentOutputParser()