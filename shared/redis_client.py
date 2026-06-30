import json
import logging
import time
import uuid
from functools import wraps
from typing import Any, Callable, Optional

import pika
from pika.exceptions import AMQPConnectionError, AMQPChannelError

from shared.config import settings

logger = logging.getLogger(__name__)


def retry_on_connection_error(max_retries: int = 5, backoff: float = 2.0):
    def decorator(func: Callable):
        @wraps(func)
        def wrapper(self, *args, **kwargs):
            for attempt in range(max_retries):
                try:
                    return func(self, *args, **kwargs)
                except (AMQPConnectionError, AMQPChannelError, Exception) as e:
                    if attempt == max_retries - 1:
                        logger.error(f"{func.__name__} failed after {max_retries} retries: {e}")
                        raise
                    wait = backoff ** attempt
                    logger.warning(f"{func.__name__} attempt {attempt+1} failed, retry in {wait}s: {e}")
                    self._reset_connection()
                    time.sleep(wait)
        return wrapper
    return decorator


def _get_connection_params() -> pika.ConnectionParameters:
    return pika.ConnectionParameters(
        host=settings.RABBITMQ_HOST,
        port=settings.RABBITMQ_PORT,
        credentials=pika.PlainCredentials(
            settings.RABBITMQ_USER,
            settings.RABBITMQ_PASSWORD,
        ),
        heartbeat=600,
        blocked_connection_timeout=300,
    )


# ================================================================
#  API GATEWAY CLIENT
#  Mỗi request tạo connection riêng → tránh xung đột channel
# ================================================================
class RabbitMQClient:
    """
    Dùng cho API Gateway: publish request + chờ response.
    Mỗi instance tạo connection độc lập, đóng sau khi dùng xong.
    """

    def __init__(self):
        self._connection: Optional[pika.BlockingConnection] = None
        self._channel = None

    def _ensure_connection(self):
        if self._connection is None or self._connection.is_closed:
            self._connection = pika.BlockingConnection(_get_connection_params())
            self._channel    = self._connection.channel()
            # Chỉ khai báo queue chính — không khai báo reply queue ở đây
            self._channel.queue_declare(
                queue=settings.QUEUE_USER_REQUESTS, durable=True
            )

    def _reset_connection(self):
        try:
            if self._connection and not self._connection.is_closed:
                self._connection.close()
        except Exception:
            pass
        self._connection = None
        self._channel    = None

    # ------------------------------------------------------------------ #
    #  RPC: publish request + chờ reply trên exclusive queue
    # ------------------------------------------------------------------ #
    @retry_on_connection_error()
    def call(
        self,
        user_id: str,
        session_id: str,
        message: str,
        correlation_id: str,
        timeout: int = None,
    ) -> Optional[dict]:
        """
        Gửi request lên user_requests và chờ response trên reply queue riêng.
        Đây là chuẩn RabbitMQ RPC pattern — tránh miss message hoàn toàn.
        """
        timeout = timeout or settings.RESPONSE_TIMEOUT
        self._ensure_connection()

        # Tạo exclusive reply queue — tự xoá khi connection đóng
        result_method = self._channel.queue_declare(queue='', exclusive=True)
        reply_queue   = result_method.method.queue

        result    = None
        timed_out = False

        def on_response(ch, method, properties, body):
            nonlocal result
            if properties.correlation_id == correlation_id:
                result = json.loads(body)
                ch.basic_ack(delivery_tag=method.delivery_tag)

        self._channel.basic_consume(
            queue=reply_queue,
            on_message_callback=on_response,
            auto_ack=False,
        )

        # Gửi request, reply_to trỏ về exclusive queue
        payload = json.dumps({
            "user_id":    user_id,
            "session_id": session_id,
            "message":    message,
        })
        self._channel.basic_publish(
            exchange='',
            routing_key=settings.QUEUE_USER_REQUESTS,
            body=payload,
            properties=pika.BasicProperties(
                correlation_id=correlation_id,
                reply_to=reply_queue,
                delivery_mode=2,
            ),
        )
        logger.info(f"RPC sent [{correlation_id}] session={session_id} reply_to={reply_queue}")

        # Chờ response với timeout
        start = time.time()
        while result is None:
            if time.time() - start > timeout:
                timed_out = True
                break
            self._connection.process_data_events(time_limit=1)

        if timed_out:
            logger.error(f"RPC timeout [{correlation_id}] after {timeout}s")

        return result

    def close(self):
        self._reset_connection()


# ================================================================
#  AGENT WORKER CLIENT
#  Long-lived connection cho consumer loop
# ================================================================
class AgentRabbitMQClient:
    """
    Dùng cho Agent Worker: consume user_requests + publish response về reply_to.
    """

    def __init__(self):
        self._connection: Optional[pika.BlockingConnection] = None
        self._channel = None

    def _ensure_connection(self):
        if self._connection is None or self._connection.is_closed:
            self._connection = pika.BlockingConnection(_get_connection_params())
            self._channel    = self._connection.channel()
            self._channel.queue_declare(
                queue=settings.QUEUE_USER_REQUESTS, durable=True
            )
            self._channel.basic_qos(prefetch_count=1)

    def _reset_connection(self):
        try:
            if self._connection and not self._connection.is_closed:
                self._connection.close()
        except Exception:
            pass
        self._connection = None
        self._channel    = None

    def publish_response(
        self,
        response: Any,
        correlation_id: str,
        reply_to: str,
    ) -> None:
        """
        FIX: Tạo connection MỚI mỗi lần publish để tránh dùng channel stale
        từ singleton. Channel của consumer loop KHÔNG được dùng để publish.
        """
        conn = None
        try:
            conn = pika.BlockingConnection(_get_connection_params())
            ch   = conn.channel()
            ch.basic_publish(
                exchange='',
                routing_key=reply_to,
                body=json.dumps(response),
                properties=pika.BasicProperties(
                    correlation_id=correlation_id,
                    delivery_mode=1,  # non-persistent vì reply queue là exclusive
                ),
            )
            logger.info(f"Response sent [{correlation_id}] → {reply_to}")
        except Exception as e:
            logger.error(f"publish_response error: {e}", exc_info=True)
            raise
        finally:
            if conn and not conn.is_closed:
                try:
                    conn.close()
                except Exception:
                    pass

    @retry_on_connection_error()
    def start_consuming(self, queue: str, callback: Callable) -> None:
        """Vòng lặp consume liên tục."""
        self._ensure_connection()
        self._channel.basic_consume(
            queue=queue,
            on_message_callback=callback,
            auto_ack=False,
        )
        logger.info(f"Agent Worker consuming queue: {queue}")
        self._channel.start_consuming()

    def close(self):
        self._reset_connection()


# Singleton chỉ dùng cho consumer loop — KHÔNG dùng để publish
agent_mq_client = AgentRabbitMQClient()