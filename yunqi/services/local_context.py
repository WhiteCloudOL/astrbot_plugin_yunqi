"""Small, deterministic role-local facts. No network or database access on the chat path."""

from __future__ import annotations

import asyncio
import json
import re
from collections import deque
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import TYPE_CHECKING

import aiohttp
import chinese_calendar as cn
from lunardate import LunarDate

from ..domain.core import clock, zone
from ..domain.regions import cities

WEATHER_TOPIC = re.compile(
    r"天气|气温|气象|降温|升温|寒潮|下雨|雨天|暴雨|下雪|雪天|刮风|台风|雷雨|雾霾|晴天|阴天|"
    r"冷不冷|热不热|外面冷|外面热|好冷|好热|冷得|热得|冻手|保暖"
)

if TYPE_CHECKING:
    from ..domain.settings import WorldConfig
    from ..storage.database import DB, Database

_HOLIDAYS = {
    "New Year's Day": "元旦",
    "Spring Festival": "春节",
    "Tomb-sweeping Day": "清明节",
    "Labour Day": "劳动节",
    "Dragon Boat Festival": "端午节",
    "Mid-autumn Festival": "中秋节",
    "National Day": "国庆节",
}
_FIXED = {
    (1, 1): "元旦",
    (2, 14): "情人节",
    (3, 8): "妇女节",
    (3, 12): "植树节",
    (4, 1): "愚人节",
    (5, 1): "劳动节",
    (5, 4): "青年节",
    (6, 1): "儿童节",
    (9, 10): "教师节",
    (10, 1): "国庆节",
    (12, 24): "平安夜",
    (12, 25): "圣诞节",
    (12, 31): "跨年夜",
}
_LUNAR = {
    (1, 1): "春节",
    (1, 15): "元宵节",
    (2, 2): "龙抬头",
    (5, 5): "端午节",
    (7, 7): "七夕",
    (8, 15): "中秋节",
    (9, 9): "重阳节",
    (12, 8): "腊八节",
}


@lru_cache(maxsize=128)
def _calendar(day: date, official: bool) -> tuple[str, str]:
    festivals = [_FIXED.get((day.month, day.day), "")]
    if day.weekday() == 6:
        if day.month == 5 and 8 <= day.day <= 14:
            festivals.append("母亲节")
        elif day.month == 6 and 15 <= day.day <= 21:
            festivals.append("父亲节")
    if 1901 <= day.year <= 2099:
        lunar = LunarDate.from_solar_date(day.year, day.month, day.day)
        if not lunar.is_leap_month:
            festivals.append(_LUNAR.get((lunar.month, lunar.day), ""))
            if lunar.month == 12 and lunar.day >= 29:
                tomorrow = day + timedelta(days=1)
                if (
                    LunarDate.from_solar_date(
                        tomorrow.year, tomorrow.month, tomorrow.day
                    ).month
                    == 1
                ):
                    festivals.append("除夕")
        festivals.extend(name for _, name in cn.get_solar_terms(day, day))
    schedule = ""
    if official:
        try:
            off, holiday = cn.get_holiday_detail(day)
        except (ValueError, NotImplementedError):
            # Never extrapolate future statutory changes from a previous year.
            holiday = None
        else:
            if holiday is None:
                schedule = "中国大陆周末休息日" if off else "中国大陆通常工作日"
        if holiday in _HOLIDAYS:
            schedule = "中国大陆" + _HOLIDAYS[holiday] + ("假期" if off else "调休上班日")
    return "、".join(dict.fromkeys(filter(None, festivals))), schedule


def calendar_info(now: int, cfg: WorldConfig) -> dict[str, str]:
    """Return special dates in the role's own time zone, independent of the server.

    Args:
        now: Unix timestamp for the requested date.
        cfg: Effective role preferences.

    Returns:
        Known holidays and workday adjustments without inferring user availability.
    """
    day = datetime.fromtimestamp(now, zone(cfg.timezone)).date()
    facts = {}
    if cfg.calendar_mode != "off":
        festive, schedule = _calendar(day, cfg.calendar_mode == "cn")
        facts = {k: v for k, v in (("节日", festive), ("日历", schedule)) if v}
    birthday = re.fullmatch(r"(?:\d{4}[-/年])?(\d{1,2})[-/月](\d{1,2})日?", cfg.birthday)
    if birthday and tuple(map(int, birthday.groups())) == (day.month, day.day):
        facts["角色生日"] = "当日是角色设定的生日"
    return facts


def snapshot(
    now: int, cfg: WorldConfig, *, public: bool = False, compact: bool = False
) -> dict[str, str]:
    """Get role-local facts for one turn without a provider request.

    Args:
        now: Current epoch seconds.
        cfg: Effective role preferences.
        public: Omit the configured city name in shared conversation context.
        compact: Use concise presentation labels in the dashboard.

    Returns:
        Date-specific facts for private contextual use.
    """
    facts = calendar_info(now, cfg)
    if compact and "日历" in facts:
        if facts["日历"] == "中国大陆周末休息日":
            facts["日历"] = "休息日 周末"
        elif facts["日历"] == "中国大陆通常工作日":
            weekday = datetime.fromtimestamp(now, zone(cfg.timezone)).weekday()
            facts["日历"] = "工作日 周" + "一二三四五六日"[weekday]
        else:
            facts["日历"] = facts["日历"].removeprefix("中国大陆")
    reading = _readings.get(cfg.weather_city)
    if reading:
        at, city, weather = reading
        if 0 <= now - at < _MAX_AGE:
            local = datetime.fromtimestamp(at, zone(cfg.timezone)).strftime("%m-%d %H:%M")
            facts["天气"] = f"{'' if public else city + ' '}{local} {weather}" + (
                "" if compact else "（Open-Meteo 估算）"
            )
    return facts


_MAX_AGE = 90 * 60
_readings: dict[str, tuple[int, str, str]] = {}
_CONDITIONS = {
    0: "晴",
    1: "大部晴朗",
    2: "多云",
    3: "阴",
    45: "雾",
    48: "雾凇",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "较浓毛毛雨",
    56: "冻毛毛雨",
    57: "冻毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "冻雨",
    67: "冻雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "米雪",
    80: "小阵雨",
    81: "阵雨",
    82: "强阵雨",
    85: "阵雪",
    86: "较强阵雪",
    95: "雷雨",
    96: "雷雨伴冰雹",
    99: "雷雨伴冰雹",
}


def _selected(c: DB) -> set[str]:
    """Read only explicit city selections belonging to active roles."""
    return {
        row[0]
        for row in c.execute(
            """SELECT DISTINCT json_extract(s.settings,'$.weather_city') AS city
               FROM world_settings s JOIN enabled_binding b USING(world_id)
               WHERE b.state='active' AND json_valid(s.settings)
                 AND json_type(s.settings,'$.weather_city')='text' AND city!=''
                 AND COALESCE((SELECT json_extract(settings,'$.enabled')
                   FROM install_preferences ORDER BY revision DESC LIMIT 1),1)=1"""
        )
    }


async def _fetch(client: aiohttp.ClientSession, city: dict) -> tuple[int, str, str]:
    """Send only bundled city coordinates and keep typed numeric fields from a bounded response."""
    async with client.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": city["lat"],
            "longitude": city["lon"],
            "current": "temperature_2m,weather_code,wind_speed_10m",
            "timeformat": "unixtime",
            "temperature_unit": "celsius",
            "wind_speed_unit": "ms",
        },
        allow_redirects=False,
    ) as response:
        response.raise_for_status()
        if response.status != 200:
            raise ValueError("Unexpected weather response")
        raw = bytearray()
        async for chunk in response.content.iter_chunked(4096):
            raw.extend(chunk)
            if len(raw) > 32768:
                raise ValueError("Weather response too large")
    current = json.loads(raw)["current"]
    at, code = current["time"], current["weather_code"]
    temperature, wind = current["temperature_2m"], current["wind_speed_10m"]
    if (
        type(at) is not int
        or not 0 <= clock() - at < _MAX_AGE
        or type(code) is not int
        or code not in _CONDITIONS
        or type(temperature) not in (int, float)
        or not -100 <= temperature <= 70
        or type(wind) not in (int, float)
        or not 0 <= wind <= 150
    ):
        raise ValueError("Invalid or outdated weather data")
    text = f"{_CONDITIONS[code]}，气温 {temperature:.1f}℃，风速 {wind:.1f} 米/秒"
    return at, city["city"], text


class Weather:
    """Refresh current weather by opted-in city, independent of any chat or model request."""

    def __init__(self):
        self._signal = asyncio.Event()

    def wake(self) -> None:
        """Reconcile settings promptly without resetting quotas or refetching fresh cities."""
        self._signal.set()

    async def run(self, db: Database) -> None:
        """Maintain one cancellable worker and a bounded in-memory cache.

        Args:
            db: Plugin database, used only to resolve the current set of active cities.
        """
        from astrbot.api import logger

        catalog = await asyncio.to_thread(cities)
        loop = asyncio.get_running_loop()
        due: dict[str, float] = {}
        requests: deque[float] = deque()
        blocked_until = 0.0
        try:
            async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=8, connect=4),
                cookie_jar=aiohttp.DummyCookieJar(),
                trust_env=False,
            ) as client:
                while True:
                    self._signal.clear()
                    try:
                        selected = await db.read(_selected) & catalog.keys()
                    except Exception as exc:
                        logger.debug(
                            "Yunqi weather settings unavailable error=%s",
                            type(exc).__name__,
                        )
                        selected = set()
                    for code in _readings.keys() - selected:
                        del _readings[code]
                    due = {code: due.get(code, 0.0) for code in selected}
                    now = loop.time()
                    # Six requests in any rolling minute keep the daily rate below 10,000.
                    while requests and requests[0] <= now - 60:
                        requests.popleft()
                    for code in sorted(due, key=lambda item: (due[item], item)):
                        if (
                            self._signal.is_set()
                            or len(requests) >= 6
                            or now < max(due[code], blocked_until)
                        ):
                            break
                        requests.append(loop.time())
                        try:
                            reading = await _fetch(client, catalog[code])
                        except Exception as exc:
                            due[code] = loop.time() + 600
                            if (
                                isinstance(exc, aiohttp.ClientResponseError)
                                and exc.status == 429
                            ):
                                blocked_until = loop.time() + 1800
                            logger.debug(
                                "Yunqi weather refresh skipped error=%s", type(exc).__name__
                            )
                        else:
                            _readings[code] = reading
                            due[code] = loop.time() + 1800
                    next_due = max(
                        min(due.values(), default=loop.time() + 300),
                        blocked_until,
                        requests[0] + 60 if len(requests) >= 6 else 0.0,
                    )
                    try:
                        async with asyncio.timeout(
                            min(300, max(0.1, next_due - loop.time()))
                        ):
                            await self._signal.wait()
                    except TimeoutError:
                        pass
        finally:
            _readings.clear()
