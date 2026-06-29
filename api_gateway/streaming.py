import asyncio
import logging

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from shared.redis_client import redis_client

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/stream/{session_id}")
async def stream_session(session_id: str):
    """
    Server-Sent Events endpoint.
    Client connect vào đây để nhận streaming chunks từ agent theo thời gian thực.

    Ví dụ JS:
        const es = new EventSource('/stream/abc-123');
        es.onmessage = e => console.log(e.data);
    """
    async def event_generator():
        max_empty = 60      # tối đa 60s không có chunk thì đóng
        empty_count = 0

        while empty_count < max_empty:
            # pop_stream_chunk chạy blocking trong thread pool
            chunk = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: redis_client.pop_stream_chunk(session_id, timeout=1),
            )

            if chunk is None:
                empty_count += 1
                # Gửi heartbeat mỗi 5s để giữ kết nối
                if empty_count % 5 == 0:
                    yield "event: ping\ndata: {}\n\n"
                continue

            empty_count = 0

            # Chunk đặc biệt báo kết thúc
            if chunk == "__DONE__":
                yield f"event: done\ndata: {{}}\n\n"
                break

            yield f"data: {chunk}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
