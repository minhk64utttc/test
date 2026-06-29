import json
import logging
from datetime import datetime
from typing import Optional

import redis

from shared.config import settings
from shared.models import Draft, SessionData

logger = logging.getLogger(__name__)


class RedisClient:
    def __init__(self):
        self._client: Optional[redis.Redis] = None

    @property
    def client(self) -> redis.Redis:
        if self._client is None:
            self._client = redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB,
                decode_responses=True,
            )
        return self._client

    # ------------------------------------------------------------------ #
    #  SESSION
    # ------------------------------------------------------------------ #
    def _session_key(self, session_id: str) -> str:
        return f"session:{session_id}"

    def get_session(self, session_id: str) -> Optional[SessionData]:
        try:
            raw = self.client.get(self._session_key(session_id))
            if raw:
                return SessionData.from_dict(json.loads(raw))
            return None
        except Exception as e:
            logger.error(f"get_session error: {e}")
            return None

    def create_session(self, session_id: str, user_id: str) -> bool:
        try:
            session = SessionData(
                user_id=user_id,
                session_id=session_id,
                created_at=datetime.utcnow().isoformat(),
            )
            self.client.setex(
                self._session_key(session_id),
                settings.SESSION_TTL,
                json.dumps(session.to_dict()),
            )
            return True
        except Exception as e:
            logger.error(f"create_session error: {e}")
            return False

    # ------------------------------------------------------------------ #
    #  DRAFT
    # ------------------------------------------------------------------ #
    def _draft_key(self, session_id: str) -> str:
        return f"draft:{session_id}"

    def get_draft(self, session_id: str) -> Optional[Draft]:
        try:
            raw = self.client.get(self._draft_key(session_id))
            if raw:
                return Draft.from_dict(json.loads(raw))
            return None
        except Exception as e:
            logger.error(f"get_draft error: {e}")
            return None

    def create_draft(self, session_id: str, preferences: Optional[dict] = None) -> bool:
        try:
            draft = Draft(session_id=session_id, preferences=preferences)
            self.client.setex(
                self._draft_key(session_id),
                settings.DRAFT_TTL,
                json.dumps(draft.to_dict()),
            )
            return True
        except Exception as e:
            logger.error(f"create_draft error: {e}")
            return False

    def update_draft(self, session_id: str, draft: Draft) -> bool:
        try:
            draft.calculate_total_cost()
            self.client.setex(
                self._draft_key(session_id),
                settings.DRAFT_TTL,
                json.dumps(draft.to_dict()),
            )
            return True
        except Exception as e:
            logger.error(f"update_draft error: {e}")
            return False

    def set_status_waiting_for_user(self, session_id: str, question: str) -> bool:
        try:
            draft = self.get_draft(session_id)
            if draft:
                draft.status = "waiting_for_user"
                draft.pending_question = question
                return self.update_draft(session_id, draft)
            return False
        except Exception as e:
            logger.error(f"set_status_waiting error: {e}")
            return False

    def set_draft_as_final(self, session_id: str, itinerary: str) -> bool:
        try:
            draft = self.get_draft(session_id)
            if draft:
                draft.status = "final"
                draft.itinerary = itinerary
                draft.pending_question = None
                return self.update_draft(session_id, draft)
            return False
        except Exception as e:
            logger.error(f"set_draft_as_final error: {e}")
            return False

    # ------------------------------------------------------------------ #
    #  CHAT HISTORY (lưu lịch sử hội thoại cho agent)
    # ------------------------------------------------------------------ #
    def _history_key(self, session_id: str) -> str:
        return f"history:{session_id}"

    def get_chat_history(self, session_id: str) -> list:
        try:
            raw = self.client.get(self._history_key(session_id))
            return json.loads(raw) if raw else []
        except Exception as e:
            logger.error(f"get_chat_history error: {e}")
            return []

    def append_chat_history(self, session_id: str, role: str, content: str) -> bool:
        try:
            history = self.get_chat_history(session_id)
            history.append({"role": role, "content": content})
            # Giữ tối đa 20 lượt gần nhất
            if len(history) > 20:
                history = history[-20:]
            self.client.setex(
                self._history_key(session_id),
                settings.SESSION_TTL,
                json.dumps(history),
            )
            return True
        except Exception as e:
            logger.error(f"append_chat_history error: {e}")
            return False

    # ------------------------------------------------------------------ #
    #  STREAMING BUFFER (agent ghi từng chunk, SSE đọc)
    # ------------------------------------------------------------------ #
    def _stream_key(self, session_id: str) -> str:
        return f"stream:{session_id}"

    def push_stream_chunk(self, session_id: str, chunk: str) -> None:
        try:
            self.client.rpush(self._stream_key(session_id), chunk)
            self.client.expire(self._stream_key(session_id), 300)
        except Exception as e:
            logger.error(f"push_stream_chunk error: {e}")

    def pop_stream_chunk(self, session_id: str, timeout: int = 30) -> Optional[str]:
        try:
            result = self.client.blpop(self._stream_key(session_id), timeout=timeout)
            if result:
                return result[1]
            return None
        except Exception as e:
            logger.error(f"pop_stream_chunk error: {e}")
            return None

    def clear_stream(self, session_id: str) -> None:
        try:
            self.client.delete(self._stream_key(session_id))
        except Exception:
            pass


redis_client = RedisClient()
