import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    # Anthropic
    ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")

    # Redis
    REDIS_HOST: str = os.getenv("REDIS_HOST", "localhost")
    REDIS_PORT: int = int(os.getenv("REDIS_PORT", 6379))
    REDIS_DB: int = int(os.getenv("REDIS_DB", 0))

    # RabbitMQ
    RABBITMQ_HOST: str = os.getenv("RABBITMQ_HOST", "localhost")
    RABBITMQ_PORT: int = int(os.getenv("RABBITMQ_PORT", 5672))
    RABBITMQ_USER: str = os.getenv("RABBITMQ_USER", "guest")
    RABBITMQ_PASSWORD: str = os.getenv("RABBITMQ_PASSWORD", "guest")

    # External APIs
    OPENWEATHER_API_KEY: str = os.getenv("OPENWEATHER_API_KEY", "")
    RAPIDAPI_KEY: str = os.getenv("RAPIDAPI_KEY", "")          # thay Amadeus
    GOOGLE_PLACES_API_KEY: str = os.getenv("GOOGLE_PLACES_API_KEY", "")

    # RabbitMQ queues
    QUEUE_USER_REQUESTS: str = "user_requests"
    QUEUE_AGENT_RESPONSES: str = "agent_responses"
    QUEUE_AGENT_STREAM: str = "agent_stream"

    # Redis TTL (giây)
    SESSION_TTL: int = 86400        # 24h
    DRAFT_TTL: int = 86400
    RESPONSE_TIMEOUT: int = 120     # chờ agent tối đa 2 phút


settings = Settings()


def get_llm():
    """Khởi tạo ChatAnthropic với streaming."""
    from langchain_anthropic import ChatAnthropic
    return ChatAnthropic(
        model="claude-sonnet-4-6",
        anthropic_api_key=settings.ANTHROPIC_API_KEY,
        max_tokens=4096,
        streaming=True,
    )
