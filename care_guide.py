"""Pull 60 days of the child's Huckleberry data and produce a caregiver care guide.

Outputs (written to data/, git-ignored):
  - data/child_care_guide.md  (the care guide, rendered from templates/care_guide.md.tmpl)
  - data/child_60day.json     (raw events, for re-cutting)
  - data/child_patterns.json  (computed pattern statistics)
"""

import asyncio
import json
import ssl
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import os
_HB_API = os.environ.get("HUCKLEBERRY_API_PATH")
if _HB_API:
    sys.path.insert(0, _HB_API)

import aiohttp
import certifi

from huckleberry_api.api import HuckleberryAPI

import config

LOOKBACK_DAYS = 60
TZ = ZoneInfo(config.TIMEZONE)
OUT_DIR = Path(__file__).parent / "data"
OUT_DIR.mkdir(exist_ok=True)


def _to_local(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, tz=TZ)


def _hhmm(dt: datetime) -> str:
    return dt.strftime("%-I:%M %p")


def _median_time_of_day(dts: list[datetime]) -> str:
    if not dts:
        return "—"
    # Convert each to minutes since local midnight, take median.
    mins = [d.hour * 60 + d.minute for d in dts]
    m = int(statistics.median(mins))
    h, mm = divmod(m, 60)
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{mm:02d} {suffix}"


def _iqr_time_of_day(dts: list[datetime]) -> str:
    if len(dts) < 4:
        return "—"
    mins = sorted(d.hour * 60 + d.minute for d in dts)
    q1 = mins[len(mins) // 4]
    q3 = mins[(3 * len(mins)) // 4]

    def fmt(m):
        h, mm = divmod(m, 60)
        suffix = "AM" if h < 12 else "PM"
        h12 = h % 12 or 12
        return f"{h12}:{mm:02d} {suffix}"

    return f"{fmt(q1)} – {fmt(q3)}"


async def fetch_all():
    ssl_ctx = ssl.create_default_context(cafile=certifi.where())
    connector = aiohttp.TCPConnector(ssl=ssl_ctx)
    async with aiohttp.ClientSession(connector=connector) as session:
        api = HuckleberryAPI(
            email=config.HUCKLEBERRY_EMAIL,
            password=config.HUCKLEBERRY_PASSWORD,
            timezone=config.TIMEZONE,
            websession=session,
        )
        await api.authenticate()
        child_uid = config.CHILD_UID
        if not child_uid:
            user = await api.get_user()
            child_uid = next(iter(user.hbChilds))

        end = datetime.now(TZ)
        start = end - timedelta(days=LOOKBACK_DAYS)

        sleep, feed, diaper, curated, custom = await asyncio.gather(
            api.list_sleep_intervals(child_uid, start, end),
            api.list_feed_intervals(child_uid, start, end),
            api.list_diaper_intervals(child_uid, start, end),
            api.list_solids_curated_foods(),
            api.list_solids_custom_foods(child_uid),
        )
        food_names: dict[str, str] = {}
        for c in curated:
            food_names[c.id] = c.name
        for c in custom:
            food_names[c.id] = c.name
        return sleep, feed, diaper, food_names, start, end


def serialize(sleep, feed, diaper):
    def s_sleep(x):
        return {
            "start": x.start,
            "duration": x.duration,
            "start_local": _to_local(x.start).isoformat(),
            "end_local": _to_local(x.start + x.duration).isoformat(),
            "duration_min": round(x.duration / 60, 1),
        }

    def s_feed(x):
        base = {
            "mode": x.mode,
            "start": x.start,
            "start_local": _to_local(x.start).isoformat(),
        }
        if x.mode == "bottle":
            base["amount"] = x.amount
            base["units"] = x.units
            base["bottleType"] = x.bottleType
        if x.mode == "solids":
            base["foods"] = list(x.foods.keys()) if x.foods else []
            base["notes"] = x.notes
        return base

    def s_diaper(x):
        return {
            "mode": x.mode,
            "start": x.start,
            "start_local": _to_local(x.start).isoformat(),
        }

    return {
        "sleep": [s_sleep(x) for x in sleep],
        "feed": [s_feed(x) for x in feed],
        "diaper": [s_diaper(x) for x in diaper],
    }


def analyze(sleep, feed, diaper, food_names: dict[str, str] | None = None):
    food_names = food_names or {}
    """Compute patterns suitable for a care guide."""
    # --- SLEEP ---
    # Wake events = end of a sleep interval. Bedtime = start of the long overnight sleep.
    wake_times: list[datetime] = []
    bedtimes: list[datetime] = []
    naps_per_day: defaultdict[str, int] = defaultdict(int)
    nap_starts: list[datetime] = []
    nap_durations: list[float] = []
    night_durations: list[float] = []

    for s in sleep:
        start_dt = _to_local(s.start)
        end_dt = _to_local(s.start + s.duration)
        dur_min = s.duration / 60
        # Heuristic: overnight sleep = duration >= 5h AND starts after 6pm or before 4am
        is_night = dur_min >= 300 and (start_dt.hour >= 18 or start_dt.hour < 4)
        if is_night:
            bedtimes.append(start_dt)
            wake_times.append(end_dt)
            night_durations.append(dur_min)
        else:
            # Treat as nap
            day_key = start_dt.date().isoformat()
            naps_per_day[day_key] += 1
            nap_starts.append(start_dt)
            nap_durations.append(dur_min)

    # --- FEED ---
    bottles = [f for f in feed if f.mode == "bottle"]
    solids = [f for f in feed if f.mode == "solids"]

    bottle_times = [_to_local(b.start) for b in bottles]
    bottle_amounts = [float(b.amount) for b in bottles if b.amount]
    bottles_per_day: defaultdict[str, int] = defaultdict(int)
    oz_per_day: defaultdict[str, float] = defaultdict(float)
    for b in bottles:
        d = _to_local(b.start).date().isoformat()
        bottles_per_day[d] += 1
        if b.units == "oz" and b.amount:
            oz_per_day[d] += float(b.amount)

    solid_times = [_to_local(s.start) for s in solids]
    food_counter: Counter = Counter()
    for s in solids:
        if s.foods:
            for fid in s.foods.keys():
                name = food_names.get(fid, fid)
                food_counter[name] += 1

    # --- DIAPER ---
    diaper_modes = Counter(d.mode for d in diaper)
    diapers_per_day: defaultdict[str, int] = defaultdict(int)
    for d in diaper:
        diapers_per_day[_to_local(d.start).date().isoformat()] += 1

    # Days between poo events
    poos = sorted(
        [_to_local(d.start) for d in diaper if d.mode in ("poo", "both")]
    )
    poo_gaps_hr = []
    for i in range(1, len(poos)):
        poo_gaps_hr.append((poos[i] - poos[i - 1]).total_seconds() / 3600)

    # Build summary dict
    def avg(xs):
        return round(statistics.mean(xs), 1) if xs else None

    return {
        "window_days": LOOKBACK_DAYS,
        "counts": {
            "sleep_intervals": len(sleep),
            "feed_intervals": len(feed),
            "bottles": len(bottles),
            "solids": len(solids),
            "diapers": len(diaper),
        },
        "sleep": {
            "median_wake_time": _median_time_of_day(wake_times),
            "wake_time_iqr": _iqr_time_of_day(wake_times),
            "median_bedtime": _median_time_of_day(bedtimes),
            "bedtime_iqr": _iqr_time_of_day(bedtimes),
            "avg_night_sleep_hours": round(statistics.mean(night_durations) / 60, 1) if night_durations else None,
            "avg_naps_per_day": avg(list(naps_per_day.values())),
            "avg_nap_duration_min": avg(nap_durations),
            "nap_start_iqr": _iqr_time_of_day(nap_starts),
            "median_nap_start": _median_time_of_day(nap_starts),
        },
        "feeding": {
            "avg_bottles_per_day": avg(list(bottles_per_day.values())),
            "avg_oz_per_day": avg(list(oz_per_day.values())),
            "avg_oz_per_bottle": avg(bottle_amounts),
            "bottle_time_iqr": _iqr_time_of_day(bottle_times),
            "avg_solid_meals_per_day": round(len(solids) / LOOKBACK_DAYS, 2),
            "solid_time_iqr": _iqr_time_of_day(solid_times),
            "top_foods": food_counter.most_common(20),
        },
        "diaper": {
            "modes": dict(diaper_modes),
            "avg_per_day": avg(list(diapers_per_day.values())),
            "avg_hours_between_poos": avg(poo_gaps_hr),
            "max_hours_between_poos": round(max(poo_gaps_hr), 1) if poo_gaps_hr else None,
        },
    }


TEMPLATE_PATH = Path(__file__).parent / "templates" / "care_guide.md.tmpl"


def render_markdown(patterns: dict, start: datetime, end: datetime) -> str:
    """Fill the markdown care-guide template with the computed patterns.

    The template lives in templates/care_guide.md.tmpl — edit that file to change
    the guide's wording or structure without touching this code.
    """
    p = patterns
    s = p["sleep"]
    f = p["feeding"]
    d = p["diaper"]

    top_foods_lines = "\n".join(
        f"- **{food}** — logged {n} times" for food, n in f["top_foods"]
    )

    context = {
        "child_name": config.CHILD_NAME,
        "timezone": config.TIMEZONE,
        "window_days": p["window_days"],
        "start_date": start.date(),
        "end_date": end.date(),
        "median_wake_time": s["median_wake_time"],
        "wake_time_iqr": s["wake_time_iqr"],
        "median_nap_start": s["median_nap_start"],
        "nap_start_iqr": s["nap_start_iqr"],
        "median_bedtime": s["median_bedtime"],
        "bedtime_iqr": s["bedtime_iqr"],
        "avg_naps_per_day": s["avg_naps_per_day"],
        "avg_nap_duration_min": s["avg_nap_duration_min"],
        "avg_night_sleep_hours": s["avg_night_sleep_hours"],
        "avg_bottles_per_day": f["avg_bottles_per_day"],
        "avg_oz_per_day": f["avg_oz_per_day"],
        "avg_oz_per_bottle": f["avg_oz_per_bottle"],
        "bottle_time_iqr": f["bottle_time_iqr"],
        "avg_solid_meals_per_day": f["avg_solid_meals_per_day"],
        "solid_time_iqr": f["solid_time_iqr"],
        "top_foods_lines": top_foods_lines,
        "diaper_avg_per_day": d["avg_per_day"],
        "diaper_modes": d["modes"],
        "avg_hours_between_poos": d["avg_hours_between_poos"],
        "max_hours_between_poos": d["max_hours_between_poos"],
        "sleep_count": p["counts"]["sleep_intervals"],
        "bottles_count": p["counts"]["bottles"],
        "solids_count": p["counts"]["solids"],
        "diapers_count": p["counts"]["diapers"],
    }

    return TEMPLATE_PATH.read_text().format(**context)


async def main():
    print(f"Pulling last {LOOKBACK_DAYS} days...")
    sleep, feed, diaper, food_names, start, end = await fetch_all()
    print(f"  sleep: {len(sleep)}, feed: {len(feed)}, diaper: {len(diaper)}, foods known: {len(food_names)}")

    raw = serialize(sleep, feed, diaper)
    raw_path = OUT_DIR / "child_60day.json"
    raw_path.write_text(json.dumps(raw, indent=2, default=str))
    print(f"Raw data → {raw_path}")

    patterns = analyze(sleep, feed, diaper, food_names)
    md = render_markdown(patterns, start, end)
    md_path = OUT_DIR / "child_care_guide.md"
    md_path.write_text(md)
    print(f"Care guide → {md_path}")

    patterns_path = OUT_DIR / "child_patterns.json"
    patterns_path.write_text(json.dumps(patterns, indent=2, default=str))
    print(f"Pattern stats → {patterns_path}")


if __name__ == "__main__":
    asyncio.run(main())
