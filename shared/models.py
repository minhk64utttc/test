from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import uuid


@dataclass
class Activity:
    name: str
    description: str
    cost: float
    duration: int          # phút
    location: str
    activity_type: str     # hotel | restaurant | transport | tour | attraction
    start_time: Optional[str] = None
    id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "cost": self.cost,
            "duration": self.duration,
            "location": self.location,
            "activity_type": self.activity_type,
            "start_time": self.start_time,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Activity":
        return cls(
            id=data.get("id", str(uuid.uuid4())[:8]),
            name=data["name"],
            description=data.get("description", ""),
            cost=float(data.get("cost", 0)),
            duration=int(data.get("duration", 60)),
            location=data.get("location", ""),
            activity_type=data.get("activity_type", "attraction"),
            start_time=data.get("start_time"),
        )


@dataclass
class Draft:
    session_id: str
    activities: List[Activity] = field(default_factory=list)
    total_cost: float = 0.0
    itinerary: str = ""
    status: str = "draft"           # draft | waiting_for_user | final
    pending_question: Optional[str] = None
    preferences: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "activities": [a.to_dict() for a in self.activities],
            "total_cost": self.total_cost,
            "itinerary": self.itinerary,
            "status": self.status,
            "pending_question": self.pending_question,
            "preferences": self.preferences,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Draft":
        activities = [Activity.from_dict(a) for a in data.get("activities", [])]
        return cls(
            session_id=data["session_id"],
            activities=activities,
            total_cost=float(data.get("total_cost", 0)),
            itinerary=data.get("itinerary", ""),
            status=data.get("status", "draft"),
            pending_question=data.get("pending_question"),
            preferences=data.get("preferences"),
        )

    def calculate_total_cost(self) -> float:
        self.total_cost = sum(a.cost for a in self.activities)
        return self.total_cost


@dataclass
class SessionData:
    user_id: str
    session_id: str
    created_at: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "user_id": self.user_id,
            "session_id": self.session_id,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SessionData":
        return cls(
            user_id=data["user_id"],
            session_id=data["session_id"],
            created_at=data["created_at"],
        )


# ---- Pydantic schemas cho FastAPI ----
from pydantic import BaseModel


class ChatRequest(BaseModel):
    user_id: str
    session_id: str
    message: str


class AnswerRequest(BaseModel):
    user_id: str
    session_id: str
    message: str


class PreferencesRequest(BaseModel):
    user_id: str
    session_id: str
    destination: str
    start_date: str          # YYYY-MM-DD
    end_date: str            # YYYY-MM-DD
    budget: float
    num_travelers: int = 1
    preferences: Optional[List[str]] = None       # ["beach", "hiking", ...]
    budget_preferences: Optional[Dict[str, float]] = None  # {"hotel": 0.4, ...}


class ChatResponse(BaseModel):
    status: str              # ok | error
    data: Optional[Any] = None
    error: Optional[str] = None
