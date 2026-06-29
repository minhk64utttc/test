import json
import logging
import random
from datetime import datetime, timedelta
from typing import Any, Dict, List

import httpx
from langchain_core.tools import tool

from shared.config import settings

logger = logging.getLogger(__name__)


# ================================================================
#  MOCK DATA — khách sạn & vé máy bay Việt Nam
# ================================================================

_HOTELS_VN: Dict[str, List[Dict]] = {
    "default": [
        {"name": "Khách sạn Mường Thanh",   "stars": 4, "price_night": 950_000,  "amenities": "hồ bơi, gym, nhà hàng"},
        {"name": "Vinpearl Resort",           "stars": 5, "price_night": 2_800_000,"amenities": "bãi biển riêng, spa, hồ bơi vô cực"},
        {"name": "ibis Styles",               "stars": 3, "price_night": 680_000,  "amenities": "wifi, buffet sáng"},
        {"name": "Homestay Phố Cổ",           "stars": 2, "price_night": 380_000,  "amenities": "wifi, bếp chung, vị trí trung tâm"},
        {"name": "Bamboo Green Hotel",        "stars": 3, "price_night": 720_000,  "amenities": "wifi, nhà hàng, lễ tân 24h"},
    ],
    "đà nẵng": [
        {"name": "Fusion Maia Da Nang",       "stars": 5, "price_night": 4_200_000,"amenities": "bãi biển, spa all-inclusive, hồ bơi"},
        {"name": "Hyatt Regency Đà Nẵng",     "stars": 5, "price_night": 3_500_000,"amenities": "hồ bơi, bãi biển, nhà hàng fine dining"},
        {"name": "Mường Thanh Luxury Đà Nẵng","stars": 4, "price_night": 1_100_000,"amenities": "hồ bơi tầng thượng, spa, nhà hàng"},
        {"name": "Brilliant Hotel",           "stars": 4, "price_night": 890_000,  "amenities": "view biển, hồ bơi, buffet sáng"},
        {"name": "Da Nang Backpacker Hostel", "stars": 1, "price_night": 220_000,  "amenities": "wifi, bar rooftop, tour free"},
    ],
    "hà nội": [
        {"name": "Sofitel Legend Metropole",  "stars": 5, "price_night": 5_800_000,"amenities": "lịch sử 100 năm, spa, nhà hàng Pháp"},
        {"name": "JW Marriott Hà Nội",        "stars": 5, "price_night": 3_900_000,"amenities": "hồ bơi, spa, view Hồ Tây"},
        {"name": "Melia Hà Nội",              "stars": 5, "price_night": 2_100_000,"amenities": "trung tâm, gym, nhà hàng"},
        {"name": "án Boutique Hotel",         "stars": 3, "price_night": 750_000,  "amenities": "phố cổ, wifi, bữa sáng"},
        {"name": "Hanoi Hostel",              "stars": 1, "price_night": 180_000,  "amenities": "wifi, beer corner, tour giá rẻ"},
    ],
    "hội an": [
        {"name": "Anantara Hội An Resort",    "stars": 5, "price_night": 3_200_000,"amenities": "sông Thu Bồn, hồ bơi, spa"},
        {"name": "Vinh Hung Heritage Hotel",  "stars": 3, "price_night": 850_000,  "amenities": "nhà cổ 300 năm, vị trí trung tâm"},
        {"name": "Hội An Historic Hotel",     "stars": 4, "price_night": 1_200_000,"amenities": "hồ bơi, nhà hàng, xe đạp miễn phí"},
        {"name": "Làng Hoa Hội An",           "stars": 3, "price_night": 680_000,  "amenities": "vườn, yên tĩnh, xe đạp"},
        {"name": "Hội An Eco Lodge",          "stars": 2, "price_night": 420_000,  "amenities": "nhà tre, trải nghiệm địa phương"},
    ],
    "sapa": [
        {"name": "Hotel de la Coupole MGallery","stars":5,"price_night":3_800_000, "amenities": "view Fansipan, spa, nhà hàng Pháp"},
        {"name": "Sapa Jade Hill Resort",     "stars": 4, "price_night": 1_800_000,"amenities": "view thung lũng, hồ bơi vô cực"},
        {"name": "Sapa Elegance Hotel",       "stars": 3, "price_night": 780_000,  "amenities": "view núi, nhà hàng, wifi"},
        {"name": "Hmong Homestay",            "stars": 1, "price_night": 250_000,  "amenities": "trải nghiệm văn hóa bản địa, bữa ăn gia đình"},
        {"name": "Sapa Backpacker",           "stars": 1, "price_night": 150_000,  "amenities": "wifi, tủ đồ, tour trekking giá rẻ"},
    ],
    "phú quốc": [
        {"name": "JW Marriott Phú Quốc",      "stars": 5, "price_night": 6_500_000,"amenities": "bãi biển riêng, hồ bơi, casino"},
        {"name": "InterContinental Phú Quốc", "stars": 5, "price_night": 5_200_000,"amenities": "bãi Kem, spa, nhà hàng"},
        {"name": "Premier Residences Phú Quốc","stars":5,"price_night":2_800_000,  "amenities": "hồ bơi vô cực, bãi biển, spa"},
        {"name": "Mango Bay Resort",          "stars": 3, "price_night": 1_100_000,"amenities": "eco resort, bãi biển, lặn biển"},
        {"name": "Sunset Beach Resort",       "stars": 3, "price_night": 850_000,  "amenities": "view hoàng hôn, hồ bơi"},
    ],
}

_FLIGHTS_VN: List[Dict] = [
    {"airline": "Vietnam Airlines", "class": "Phổ thông",     "price_pp": 1_200_000, "duration": "1h15m"},
    {"airline": "Vietjet Air",       "class": "Phổ thông",    "price_pp": 850_000,   "duration": "1h20m"},
    {"airline": "Bamboo Airways",    "class": "Phổ thông",    "price_pp": 990_000,   "duration": "1h15m"},
    {"airline": "Vietnam Airlines",  "class": "Thương gia",   "price_pp": 3_500_000, "duration": "1h15m"},
    {"airline": "Pacific Airlines",  "class": "Phổ thông",    "price_pp": 720_000,   "duration": "1h25m"},
]

_TRAINS_VN: List[Dict] = [
    {"name": "SE1/SE2 (Thống Nhất)", "class": "Giường nằm điều hoà", "price_pp": 580_000,  "duration": "~14h"},
    {"name": "SE3/SE4",              "class": "Ghế ngồi mềm",        "price_pp": 320_000,  "duration": "~15h"},
    {"name": "SE7/SE8",              "class": "Giường nằm cứng",     "price_pp": 420_000,  "duration": "~16h"},
]

_BUS_VN: List[Dict] = [
    {"name": "Phương Trang (FUTA)", "class": "Giường nằm",      "price_pp": 280_000, "duration": "~10h"},
    {"name": "Hoàng Long",          "class": "Ghế ngồi",        "price_pp": 200_000, "duration": "~11h"},
    {"name": "Camellia Limousine",  "class": "Limousine 9 chỗ", "price_pp": 380_000, "duration": "~9h"},
]


def _find_hotels(location: str) -> List[Dict]:
    key = location.lower().strip()
    for k, hotels in _HOTELS_VN.items():
        if k in key or key in k:
            return hotels
    return _HOTELS_VN["default"]


# ================================================================
#  TOOLS
# ================================================================

@tool
def get_weather_forecast(location: str, date: str) -> str:
    """
    Lấy dự báo thời tiết tại một địa điểm vào ngày cụ thể.
    Args:
        location: Tên thành phố (ví dụ: "Đà Nẵng", "Hanoi")
        date: Ngày dự báo YYYY-MM-DD
    Returns:
        Mô tả thời tiết dạng text
    """
    try:
        resp = httpx.get(
            "https://api.openweathermap.org/data/2.5/forecast",
            params={
                "q": location,
                "appid": settings.OPENWEATHER_API_KEY,
                "units": "metric",
                "lang": "vi",
                "cnt": 40,
            },
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()

        target = date[:10]
        forecasts = [f for f in data.get("list", []) if f["dt_txt"].startswith(target)]

        if not forecasts:
            return f"Không có dự báo cho {location} vào {date} (chỉ dự báo được 5 ngày tới)."

        mid = next((f for f in forecasts if "12:00" in f["dt_txt"]), forecasts[0])
        desc     = mid["weather"][0]["description"]
        temp_min = min(f["main"]["temp_min"] for f in forecasts)
        temp_max = max(f["main"]["temp_max"] for f in forecasts)
        humidity = mid["main"]["humidity"]
        wind     = mid["wind"]["speed"]
        rain     = mid.get("rain", {}).get("3h", 0)

        return (
            f"Thời tiết tại {location} ngày {date}:\n"
            f"- Thời tiết: {desc}\n"
            f"- Nhiệt độ: {temp_min:.0f}°C – {temp_max:.0f}°C\n"
            f"- Độ ẩm: {humidity}%\n"
            f"- Gió: {wind} m/s\n"
            f"- Lượng mưa: {rain} mm\n"
        )
    except Exception as e:
        logger.error(f"get_weather_forecast error: {e}")
        return f"Không lấy được thời tiết cho {location}: {e}"


@tool
def search_hotels(location: str, checkin: str, checkout: str, guests: int = 1) -> str:
    """
    Tìm kiếm khách sạn qua RapidAPI Hotels4. Tự fallback sang mock data nếu API lỗi/hết quota.
    Args:
        location: Tên thành phố (Đà Nẵng, Hà Nội, Hội An, Sapa, Phú Quốc...)
        checkin:  Ngày check-in  YYYY-MM-DD
        checkout: Ngày check-out YYYY-MM-DD
        guests:   Số khách
    Returns:
        Danh sách khách sạn với giá và tiện ích
    """
    try:
        d1 = datetime.strptime(checkin[:10], "%Y-%m-%d")
        d2 = datetime.strptime(checkout[:10], "%Y-%m-%d")
        nights = max((d2 - d1).days, 1)
    except Exception:
        nights = 1

    headers = {
        "x-rapidapi-key":  settings.RAPIDAPI_KEY,
        "x-rapidapi-host": "hotels4.p.rapidapi.com",
    }

    try:
        if not settings.RAPIDAPI_KEY:
            raise ValueError("RAPIDAPI_KEY chưa được cấu hình")

        # Bước 1: lấy destinationId
        loc_resp = httpx.get(
            "https://hotels4.p.rapidapi.com/locations/v3/search",
            headers=headers,
            params={"q": location, "locale": "vi_VN", "langid": "1040"},
            timeout=10,
        )
        loc_resp.raise_for_status()
        suggestions = loc_resp.json().get("sr", [])

        dest_id = None
        for s in suggestions:
            if s.get("type") == "CITY":
                dest_id = s.get("gaiaId") or s.get("regionId")
                break
        if not dest_id and suggestions:
            dest_id = suggestions[0].get("gaiaId") or suggestions[0].get("regionId")
        if not dest_id:
            raise ValueError(f"Không tìm thấy destination: {location}")

        # Bước 2: tìm danh sách khách sạn
        hotel_resp = httpx.post(
            "https://hotels4.p.rapidapi.com/properties/v2/list",
            headers={**headers, "content-type": "application/json"},
            json={
                "currency": "VND",
                "eapid": 1,
                "locale": "vi_VN",
                "siteId": 300000001,
                "destination": {"regionId": str(dest_id)},
                "checkInDate":  {"day": d1.day, "month": d1.month, "year": d1.year},
                "checkOutDate": {"day": d2.day, "month": d2.month, "year": d2.year},
                "rooms": [{"adults": guests}],
                "resultsStartingIndex": 0,
                "resultsSize": 5,
                "sort": "RECOMMENDED",
            },
            timeout=15,
        )
        hotel_resp.raise_for_status()
        properties = (
            hotel_resp.json()
            .get("data", {})
            .get("propertySearch", {})
            .get("properties", [])
        )
        if not properties:
            raise ValueError("API trả về không có kết quả")

        result = f"🏨 Khách sạn tại {location} ({checkin} → {checkout}, {nights} đêm, {guests} khách):\n\n"
        for i, p in enumerate(properties, 1):
            name      = p.get("name", "N/A")
            score     = p.get("reviews", {}).get("score", "N/A")
            price_fmt = p.get("price", {}).get("lead", {}).get("formatted", "Liên hệ")
            stars     = int(p.get("star", 0))
            star_str  = "⭐" * stars if stars else ""
            result += (
                f"{i}. **{name}** {star_str}\n"
                f"   💰 {price_fmt} ({nights} đêm) | 🌟 Điểm: {score}\n\n"
            )
        result += "💡 *Đặt phòng thực tế qua Booking.com / Agoda / Hotels.com*"
        return result

    except Exception as e:
        logger.warning(f"RapidAPI Hotels lỗi ({e}) → dùng mock data")
        hotels = _find_hotels(location)
        result = f"🏨 Khách sạn tại {location} ({checkin} → {checkout}, {nights} đêm) — *dữ liệu tham khảo*:\n\n"
        for i, h in enumerate(hotels, 1):
            total = h["price_night"] * nights
            stars = "⭐" * h["stars"]
            result += (
                f"{i}. **{h['name']}** {stars}\n"
                f"   💰 {h['price_night']:,.0f} VNĐ/đêm → **{total:,.0f} VNĐ** ({nights} đêm)\n"
                f"   ✅ {h['amenities']}\n\n"
            )
        result += "💡 *Giá ước tính, đặt phòng thực tế qua Booking.com / Agoda*"
        return result


@tool
def find_restaurants(location: str, cuisine: str = "") -> str:
    """
    Tìm nhà hàng tại địa điểm, có thể lọc theo loại ẩm thực.
    Args:
        location: Tên địa điểm / thành phố
        cuisine:  Loại ẩm thực (optional): "seafood", "vietnamese", "bbq", "vegetarian"...
    Returns:
        Danh sách nhà hàng dạng text
    """
    try:
        query = f"{cuisine} restaurant in {location}" if cuisine else f"restaurant in {location}"
        resp = httpx.get(
            "https://maps.googleapis.com/maps/api/place/textsearch/json",
            params={
                "query": query,
                "key": settings.GOOGLE_PLACES_API_KEY,
                "language": "vi",
            },
            timeout=10,
        )
        resp.raise_for_status()
        places = resp.json().get("results", [])[:5]

        if not places:
            return f"Không tìm thấy nhà hàng tại {location}"

        result = f"🍽️ Nhà hàng tại {location}" + (f" ({cuisine})" if cuisine else "") + ":\n\n"
        for i, p in enumerate(places, 1):
            name       = p.get("name", "N/A")
            rating     = p.get("rating", "N/A")
            address    = p.get("formatted_address", "N/A")
            price_lv   = p.get("price_level", 0)
            price_str  = "💰" * price_lv if price_lv else "Chưa có giá"
            result += f"{i}. **{name}** (⭐ {rating}) {price_str}\n   📍 {address}\n\n"

        return result
    except Exception as e:
        logger.error(f"find_restaurants error: {e}")
        return f"Không tìm được nhà hàng tại {location}: {e}"


@tool
def search_attractions(location: str, category: str = "") -> str:
    """
    Tìm địa điểm tham quan tại một nơi.
    Args:
        location: Tên thành phố hoặc địa điểm
        category: Loại (optional): "beach", "temple", "museum", "market", "hiking"
    Returns:
        Danh sách địa điểm dạng text
    """
    try:
        query = f"{category} in {location}" if category else f"tourist attraction in {location}"
        resp = httpx.get(
            "https://maps.googleapis.com/maps/api/place/textsearch/json",
            params={
                "query": query,
                "key": settings.GOOGLE_PLACES_API_KEY,
                "language": "vi",
                "type": "tourist_attraction",
            },
            timeout=10,
        )
        resp.raise_for_status()
        places = resp.json().get("results", [])[:6]

        if not places:
            return f"Không tìm thấy địa điểm tham quan tại {location}"

        result = f"📍 Địa điểm tham quan tại {location}" + (f" ({category})" if category else "") + ":\n\n"
        for i, p in enumerate(places, 1):
            name    = p.get("name", "N/A")
            rating  = p.get("rating", "N/A")
            address = p.get("formatted_address", "N/A")
            result += f"{i}. **{name}** (⭐ {rating})\n   📍 {address}\n\n"

        return result
    except Exception as e:
        logger.error(f"search_attractions error: {e}")
        return f"Không tìm được địa điểm tại {location}: {e}"


@tool
def search_transport(origin: str, destination: str, date: str, transport_type: str = "all") -> str:
    """
    Tìm phương tiện di chuyển giữa hai địa điểm tại Việt Nam.
    Dữ liệu mock thực tế (máy bay, tàu, xe khách).
    Args:
        origin:         Điểm xuất phát
        destination:    Điểm đến
        date:           Ngày đi YYYY-MM-DD
        transport_type: "flight" | "train" | "bus" | "all"
    Returns:
        Thông tin phương tiện và giá ước tính
    """
    sections = []

    if transport_type in ("flight", "all"):
        # Lấy 3 chuyến bay ngẫu nhiên (giả lập kết quả search)
        sample = random.sample(_FLIGHTS_VN, min(3, len(_FLIGHTS_VN)))
        lines = [f"✈️ **Vé máy bay** {origin} → {destination} ({date}):"]
        for i, f in enumerate(sample, 1):
            lines.append(
                f"  {i}. {f['airline']} ({f['class']}) — "
                f"**{f['price_pp']:,.0f} VNĐ/người** | ⏱ {f['duration']}"
            )
        lines.append("  💡 Đặt vé: vemaybay.vn · traveloka.com · vietnam-airlines.com")
        sections.append("\n".join(lines))

    if transport_type in ("train", "all"):
        lines = [f"\n🚂 **Tàu hỏa** {origin} → {destination}:"]
        for t in _TRAINS_VN:
            lines.append(
                f"  • {t['name']} ({t['class']}) — "
                f"**{t['price_pp']:,.0f} VNĐ/người** | ⏱ {t['duration']}"
            )
        lines.append("  💡 Đặt vé: dsvn.vn · baolau.vn")
        sections.append("\n".join(lines))

    if transport_type in ("bus", "all"):
        lines = [f"\n🚌 **Xe khách** {origin} → {destination}:"]
        for b in _BUS_VN:
            lines.append(
                f"  • {b['name']} ({b['class']}) — "
                f"**{b['price_pp']:,.0f} VNĐ/người** | ⏱ {b['duration']}"
            )
        lines.append("  💡 Đặt vé: vexere.com · baolau.vn")
        sections.append("\n".join(lines))

    if not sections:
        return f"Không tìm được phương tiện {origin} → {destination}"

    return "\n".join(sections)


@tool
def validate_trip_budget(
    total_budget: float,
    num_days: int,
    num_travelers: int,
    estimated_costs: str,
) -> str:
    """
    Kiểm tra và phân tích ngân sách cho chuyến đi.
    Args:
        total_budget:    Tổng ngân sách (VNĐ)
        num_days:        Số ngày
        num_travelers:   Số người
        estimated_costs: JSON string với chi phí ước tính từng hạng mục
    Returns:
        Phân tích ngân sách dạng text
    """
    try:
        costs = json.loads(estimated_costs) if estimated_costs else {}
    except Exception:
        costs = {}

    total_estimated = sum(float(v) for v in costs.values())
    remaining  = total_budget - total_estimated
    per_person = total_budget / max(num_travelers, 1)
    per_day    = total_budget / max(num_days, 1)

    status = "✅ Trong ngân sách" if remaining >= 0 else "⚠️ Vượt ngân sách"
    result = (
        f"**Phân tích ngân sách:**\n"
        f"{status}\n"
        f"- Tổng ngân sách: **{total_budget:,.0f} VNĐ**\n"
        f"- Chi phí ước tính: **{total_estimated:,.0f} VNĐ**\n"
        f"- {'Còn lại' if remaining >= 0 else 'Vượt'}: **{abs(remaining):,.0f} VNĐ**\n"
        f"- Trung bình/người: {per_person:,.0f} VNĐ\n"
        f"- Trung bình/ngày: {per_day:,.0f} VNĐ\n"
    )

    if costs:
        result += "\n**Chi tiết từng hạng mục:**\n"
        for cat, amount in costs.items():
            pct = float(amount) / total_budget * 100 if total_budget > 0 else 0
            result += f"  - {cat}: {float(amount):,.0f} VNĐ ({pct:.1f}%)\n"

    if remaining < 0:
        over = abs(remaining)
        result += (
            f"\n**💡 Gợi ý giảm chi phí:**\n"
            f"  - Chọn khách sạn 3 sao thay 4-5 sao: tiết kiệm ~{over*0.4:,.0f} VNĐ\n"
            f"  - Ăn quán địa phương thay nhà hàng: tiết kiệm ~{over*0.25:,.0f} VNĐ\n"
            f"  - Đi xe khách/tàu thay máy bay: tiết kiệm ~{over*0.35:,.0f} VNĐ\n"
        )

    return result


def get_all_tools():
    """Trả về danh sách tất cả tools cho LangChain agent."""
    return [
        get_weather_forecast,
        search_hotels,
        find_restaurants,
        search_attractions,
        search_transport,
        validate_trip_budget,
    ]
