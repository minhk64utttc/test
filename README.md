# 🗺️ Trip Planner AI Agent

AI Agent lập kế hoạch du lịch tự động với FastAPI + LangChain + RabbitMQ + Redis.

## 📁 Cấu trúc project

```
trip_planner/
├── api_gateway/
│   ├── main.py           # FastAPI: /chat, /answer, /preferences, /session
│   ├── streaming.py      # SSE: GET /stream/{session_id}
│   └── Dockerfile
├── agent_worker/
│   ├── main.py           # Consumer RabbitMQ + điều phối agent
│   ├── agent.py          # LangChain AgentExecutor + streaming callback
│   ├── tools.py          # Tools: weather, hotel, restaurant, transport, budget
│   ├── prompts.py        # Prompt templates
│   ├── output_parser.py  # Parse output LLM → dict
│   └── Dockerfile
├── shared/
│   ├── models.py         # Draft, Activity, SessionData, Pydantic schemas
│   ├── config.py         # Settings từ .env
│   ├── redis_client.py   # CRUD session/draft/history/stream
│   └── rabbitmq_client.py # Publish/consume với retry
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

## ⚡ Cài đặt nhanh

### 1. Clone và setup env
```bash
cp .env.example .env
# Điền tất cả API keys vào .env
```

### 2. Chạy với Docker Compose
```bash
docker-compose up --build
```

### 3. Chạy thủ công (development)
```bash
pip install -r requirements.txt

# Terminal 1: API Gateway
uvicorn api_gateway.main:app --reload --port 8000

# Terminal 2: Agent Worker
python -m agent_worker.main
```

## 🔑 API Keys cần có

| Key | Đăng ký tại |
|-----|-------------|
| `ANTHROPIC_API_KEY` | console.anthropic.com |
| `OPENWEATHER_API_KEY` | openweathermap.org/api |
| `AMADEUS_CLIENT_ID/SECRET` | developers.amadeus.com (free tier) |
| `GOOGLE_PLACES_API_KEY` | console.cloud.google.com |

## 📡 API Endpoints

### POST /preferences — Bắt đầu lập kế hoạch
```json
{
  "user_id": "user_001",
  "session_id": "session_abc",
  "destination": "Đà Nẵng",
  "start_date": "2024-08-20",
  "end_date": "2024-08-22",
  "budget": 20000000,
  "num_travelers": 2,
  "preferences": ["beach", "seafood"]
}
```

### POST /chat — Chat tự do
```json
{
  "user_id": "user_001",
  "session_id": "session_abc",
  "message": "Tôi muốn đi Đà Nẵng 2 ngày, budget 20 triệu"
}
```

### POST /answer — Trả lời câu hỏi của agent
```json
{
  "user_id": "user_001",
  "session_id": "session_abc",
  "message": "Chúng tôi thích ăn hải sản và tắm biển"
}
```

### GET /stream/{session_id} — Nhận streaming (SSE)
```javascript
const es = new EventSource('http://localhost:8000/stream/session_abc');
es.onmessage = e => process.stdout.write(e.data);
es.addEventListener('done', () => es.close());
```

### GET /session/{session_id} — Xem trạng thái session

## 🔄 Luồng hoạt động

```
User → POST /preferences hoặc /chat
     → API Gateway tạo correlation_id
     → Publish → RabbitMQ (user_requests)
     → Agent Worker nhận message
     → run_agent_loop() với LangChain + Tools
     → Streaming chunks → Redis → SSE /stream/{id}
     → Kết quả: ask hoặc final
     → Publish → RabbitMQ (agent_responses)
     → API Gateway nhận → trả về response
```

## 🔁 Scale Agent Worker
```bash
docker-compose up --scale agent_worker=3
```
