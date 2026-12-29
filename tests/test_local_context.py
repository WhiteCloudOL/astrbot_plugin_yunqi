"""Exercise regional context without internet access, model calls or a running host."""

import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from types import SimpleNamespace

from active_roles import create_active

from yunqi.domain.core import Target, clock, pack, zone
from yunqi.domain.policy import calendar_window
from yunqi.domain.regions import cities
from yunqi.domain.settings import Rules, WorldConfig
from yunqi.services import local_context
from yunqi.storage.database import Database


def test_official_adjustment_is_local_and_optional():
    """A workday switch must not be inferred from the server's day or lunar festivals."""
    moment = int(datetime(2026, 1, 4, 0, 15, tzinfo=zone("Asia/Shanghai")).timestamp())
    info = local_context.calendar_info
    assert "调休上班日" in info(moment, WorldConfig())["日历"]
    assert "假期" in info(moment, WorldConfig(timezone="America/New_York"))["日历"]
    assert not info(moment, WorldConfig(calendar_mode="festivals"))
    assert not info(moment, WorldConfig(calendar_mode="off"))
    assert len({entry["province"] for entry in cities().values()}) == 34
    window = [Rules(holiday_mode="only_cn", quiet_start="00:00", quiet_end="00:00")]
    # January 3 is part of the holiday, January 4 is a makeup workday.
    assert calendar_window(window, "Asia/Shanghai", moment)[0] == "calendar"
    assert calendar_window(window, "America/New_York", moment)[0] == "eligible"
    assert (
        calendar_window([Rules(holiday_mode="only")], "America/New_York", moment)[0]
        == "calendar"
    )
    window[0].holidays = ["2026-01-04"]
    assert calendar_window(window, "Asia/Shanghai", moment)[0] == "eligible"


def test_calendar_rechecks_midnight_exceptions_and_local_clock_changes():
    """A clock jump can end quiet hours before the nominal local boundary."""
    tz = zone("Asia/Shanghai")
    start = int(datetime(2026, 12, 31, 23, 45, tzinfo=tz).timestamp())
    midnight = int(datetime(2027, 1, 1, tzinfo=tz).timestamp())
    rules = [Rules(exceptions=["2027-01-01"])]
    assert calendar_window(rules, "Asia/Shanghai", start) == ("quiet", midnight)
    assert calendar_window(rules, "Asia/Shanghai", midnight) == ("eligible", midnight)
    rules.append(Rules(quiet_end="08:00"))
    assert calendar_window(rules, "Asia/Shanghai", midnight) == (
        "quiet",
        midnight + 8 * 3600,
    )

    tz = zone("America/New_York")
    start = int(datetime(2026, 3, 8, 1, 55, tzinfo=tz).timestamp())
    end = int(datetime(2026, 3, 8, 3, 0, tzinfo=tz).timestamp())
    rules = [Rules(quiet_end="02:30")]
    assert calendar_window(rules, "America/New_York", start) == ("quiet", end)
    assert calendar_window(rules, "America/New_York", end) == ("eligible", end)


def test_weather_uses_only_opted_in_city_centers_and_expires(tmp_path, monkeypatch):
    """Two active roles share one reading. Pauses and deactivation must stop use."""
    now = clock()
    requests = []
    fetched = asyncio.Event()

    async def chunks(_size):
        yield pack(
            {
                "current": {
                    "time": now,
                    "weather_code": 61,
                    "temperature_2m": 16.2,
                    "wind_speed_10m": 2.0,
                    "extra": "ignore",
                }
            }
        ).encode()
        fetched.set()

    @asynccontextmanager
    async def get(_self, _url, *, params, allow_redirects):
        requests.append((params, allow_redirects))
        yield SimpleNamespace(
            status=200,
            raise_for_status=lambda: None,
            content=SimpleNamespace(iter_chunked=chunks),
        )

    monkeypatch.setattr(local_context.aiohttp.ClientSession, "get", get)

    def seed(c):
        for name, city in (("A", "330100"), ("B", "330100"), ("C", "110000")):
            target = Target("test", "local", "instance", "bot", name, name)
            w = create_active(c, target, "", "Asia/Shanghai", now)
            c.execute(
                "UPDATE world_settings SET settings=? WHERE world_id=?",
                (pack({"weather_city": city}), w),
            )
            if name == "C":
                c.execute("UPDATE binding_head SET state='paused' WHERE world_id=?", (w,))

    async def run():
        db = Database(tmp_path)
        await db.open()
        service = local_context.Weather()
        await db.write(seed)
        task = asyncio.create_task(service.run(db))
        try:
            await asyncio.wait_for(fetched.wait(), 8)
            [(params, redirects)] = requests
            city = cities()["330100"]
            assert params["latitude"] == city["lat"] and params["longitude"] == city["lon"]
            assert not redirects
            cfg = WorldConfig(weather_city="330100", calendar_mode="off")
            snap = local_context.snapshot
            current = snap(now, cfg)["天气"]
            assert "杭州市" in current and "小雨" in current and "ignore" not in current
            assert snap(now, cfg, compact=True)["天气"] == current.removesuffix(
                "（Open-Meteo 估算）"
            )
            assert not snap(now + 5400, cfg) and not snap(now - 1, cfg)
            assert not snap(now, WorldConfig(calendar_mode="off"))
            fetched.clear()
            await db.write(
                lambda c: (
                    c.execute(
                        "UPDATE binding_head SET state=CASE state WHEN 'active' THEN 'paused' ELSE 'active' END"
                    ).rowcount
                )
            )
            service.wake()
            await asyncio.wait_for(fetched.wait(), 2)
            assert len(requests) == 2 and not snap(now, cfg)
            assert "北京市" in snap(now, WorldConfig(weather_city="110000"))["天气"]
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            await db.close()

    asyncio.run(run())
