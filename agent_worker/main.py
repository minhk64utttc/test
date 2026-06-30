import json
import logging
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent_worker.agent import run_agent_loop
from shared.config import settings
from shared.models import Draft
from shared.rabbitmq_client import AgentRabbitMQClient, agent_mq_client
from shared.redis_client import redis_client

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def process_message(ch, method, properties, body):
    correlation_id = properties.correlation_id or "unknown"
    reply_to       = properties.reply_to or settings.QUEUE_AGENT_RESPONSES

    # FIX: Dùng agent_mq_client (singleton) để publish — nhưng publish_response
    # đã được sửa để tạo connection riêng, không dùng channel của consumer.
    mq_publisher = agent_mq_client

    try:
        payload    = json.loads(body)
        user_id    = payload["user_id"]
        session_id = payload["session_id"]
        message: str = payload["message"]

        logger.info(f"[{correlation_id}] session={session_id} msg={message[:80]}")

        # 1. Session
        if not redis_client.get_session(session_id):
            redis_client.create_session(session_id, user_id)

        # 2. Xác định loại message
        is_preferences = message.startswith("PREFERENCES:")
        is_answer      = message.startswith("ANSWER:")

        # 3. Draft
        draft = redis_client.get_draft(session_id)

        if is_preferences:
            prefs_json = message[len("PREFERENCES:"):]
            prefs_dict = json.loads(prefs_json)
            redis_client.create_draft(session_id, preferences=prefs_dict)
            draft = redis_client.get_draft(session_id)
            user_input = (
                f"Tôi muốn lập kế hoạch chuyến đi đến {prefs_dict.get('destination','điểm đến')} "
                f"từ {prefs_dict.get('start_date','')} đến {prefs_dict.get('end_date','')}, "
                f"ngân sách {prefs_dict.get('budget',0):,.0f} VNĐ, "
                f"{prefs_dict.get('num_travelers',1)} người."
            )
        elif is_answer:
            user_input = message[len("ANSWER:"):]
        else:
            user_input = message

        if draft is None:
            draft = Draft(session_id=session_id)
            redis_client.create_draft(session_id)

        # ------------------------------------------------------------------ #
        #  Chọn is_refine dựa theo draft.status
        #  - waiting_for_user → user đang trả lời câu hỏi → REFINE
        #  - final → user muốn chỉnh lịch trình → REFINE
        #  - draft / mới → INITIAL
        # ------------------------------------------------------------------ #
        is_refine = (
            is_answer
            or draft.status == "waiting_for_user"
            or draft.status == "final"
        )

        # Clear stream buffer cũ trước khi agent chạy
        redis_client.clear_stream(session_id)

        # 4. Chat history
        chat_history = redis_client.get_chat_history(session_id)

        # 5. Chạy agent
        result = run_agent_loop(
            session_id=session_id,
            user_input=user_input,
            draft=draft,
            chat_history=chat_history,
            is_refine=is_refine,
        )

        # 6. Build response
        status = result.get("status")

        if status == "pending_question":
            question = result["question"]
            redis_client.set_status_waiting_for_user(session_id, question)
            response = {
                "status": "ask",
                "data": {
                    "type": "question",
                    "message": question,
                    "session_id": session_id,
                },
            }

        elif status == "final_plan":
            plan       = result["plan"]
            total_cost = result.get("total_cost", 0)
            redis_client.set_draft_as_final(session_id, plan)
            response = {
                "status": "final",
                "data": {
                    "type": "itinerary",
                    "message": plan,
                    "total_cost": total_cost,
                    "session_id": session_id,
                },
            }

        else:
            error_msg = result.get("error", "Unknown agent error")
            logger.error(f"[{correlation_id}] Agent error: {error_msg}")
            response = {
                "status": "error",
                "data": {"message": error_msg},
            }

        # 7. Gửi response — publish_response dùng connection riêng
        mq_publisher.publish_response(response, correlation_id, reply_to)

        # 8. Ack SAU KHI đã publish xong để tránh mất message
        ch.basic_ack(delivery_tag=method.delivery_tag)
        logger.info(f"[{correlation_id}] Done → {response['status']}")

    except json.JSONDecodeError as e:
        logger.error(f"[{correlation_id}] Invalid JSON: {e}")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)

    except Exception as e:
        logger.error(f"[{correlation_id}] Error: {e}", exc_info=True)
        try:
            mq_publisher.publish_response(
                {"status": "error", "data": {"message": str(e)}},
                correlation_id, reply_to,
            )
        except Exception:
            pass
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


def main():
    logger.info("Agent Worker starting...")
    mq = AgentRabbitMQClient()
    try:
        mq.start_consuming(settings.QUEUE_USER_REQUESTS, process_message)
    except KeyboardInterrupt:
        logger.info("Agent Worker stopped.")
    finally:
        mq.close()


if __name__ == "__main__":
    main()