import json
import logging
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from shared.config import settings
from shared.models import AnswerRequest, ChatRequest, ChatResponse, PreferencesRequest
from shared.rabbitmq_client import RabbitMQClient
from shared.redis_client import redis_client

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Trip Planner API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ------------------------------------------------------------------ #
#  POST /chat
# ------------------------------------------------------------------ #
@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    correlation_id = str(uuid.uuid4())
    mq = RabbitMQClient()
    try:
        if not redis_client.get_session(req.session_id):
            redis_client.create_session(req.session_id, req.user_id)

        redis_client.append_chat_history(req.session_id, "user", req.message)

        # Dùng RPC call — gửi + chờ reply trên exclusive queue
        response = mq.call(
            user_id=req.user_id,
            session_id=req.session_id,
            message=req.message,
            correlation_id=correlation_id,
        )

        if response is None:
            raise HTTPException(status_code=504, detail="Agent timeout")

        # Ghi lịch sử assistant
        if response.get("status") in ("ask", "final"):
            content = response.get("data", {}).get("message", "")
            redis_client.append_chat_history(req.session_id, "assistant", content)

        return ChatResponse(status="ok", data=response)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"/chat error: {e}", exc_info=True)
        return ChatResponse(status="error", error=str(e))
    finally:
        mq.close()


# ------------------------------------------------------------------ #
#  POST /answer
# ------------------------------------------------------------------ #
@app.post("/answer", response_model=ChatResponse)
async def answer(req: AnswerRequest):
    correlation_id = str(uuid.uuid4())
    mq = RabbitMQClient()
    try:
        if not redis_client.get_session(req.session_id):
            raise HTTPException(status_code=404, detail="Session not found")

        draft = redis_client.get_draft(req.session_id)
        if not draft or draft.status != "waiting_for_user":
            raise HTTPException(status_code=400, detail="No pending question for this session")

        redis_client.append_chat_history(req.session_id, "user", req.message)

        response = mq.call(
            user_id=req.user_id,
            session_id=req.session_id,
            message=f"ANSWER:{req.message}",
            correlation_id=correlation_id,
        )

        if response is None:
            raise HTTPException(status_code=504, detail="Agent timeout")

        if response.get("status") in ("ask", "final"):
            content = response.get("data", {}).get("message", "")
            redis_client.append_chat_history(req.session_id, "assistant", content)

        return ChatResponse(status="ok", data=response)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"/answer error: {e}", exc_info=True)
        return ChatResponse(status="error", error=str(e))
    finally:
        mq.close()


# ------------------------------------------------------------------ #
#  POST /preferences
# ------------------------------------------------------------------ #
@app.post("/preferences", response_model=ChatResponse)
async def set_preferences(req: PreferencesRequest):
    correlation_id = str(uuid.uuid4())
    mq = RabbitMQClient()
    try:
        if not redis_client.get_session(req.session_id):
            redis_client.create_session(req.session_id, req.user_id)

        prefs_dict = req.model_dump()
        redis_client.create_draft(req.session_id, preferences=prefs_dict)

        prefs_json = json.dumps(prefs_dict, ensure_ascii=False)

        response = mq.call(
            user_id=req.user_id,
            session_id=req.session_id,
            message=f"PREFERENCES:{prefs_json}",
            correlation_id=correlation_id,
        )

        if response is None:
            raise HTTPException(status_code=504, detail="Agent timeout")

        return ChatResponse(status="ok", data=response)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"/preferences error: {e}", exc_info=True)
        return ChatResponse(status="error", error=str(e))
    finally:
        mq.close()


# ------------------------------------------------------------------ #
#  GET /session/{session_id}
# ------------------------------------------------------------------ #
@app.get("/session/{session_id}")
async def get_session(session_id: str):
    session = redis_client.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    draft   = redis_client.get_draft(session_id)
    history = redis_client.get_chat_history(session_id)
    return {
        "session": session.to_dict(),
        "draft":   draft.to_dict() if draft else None,
        "history": history,
    }


# ------------------------------------------------------------------ #
#  DELETE /session/{session_id}
# ------------------------------------------------------------------ #
@app.delete("/session/{session_id}")
async def delete_session(session_id: str):
    redis_client.client.delete(
        f"session:{session_id}",
        f"draft:{session_id}",
        f"history:{session_id}",
        f"stream:{session_id}",
    )
    return {"status": "deleted"}


@app.get("/health")
async def health():
    return {"status": "ok"}