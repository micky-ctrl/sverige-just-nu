import asyncio
import logging
import math
from html.parser import HTMLParser
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("sv-grid-service")

FINGRID_API_KEY = os.getenv("FINGRID_API_KEY", "").strip()
ENTSOE_API_KEY = os.getenv("ENTSOE_API_KEY", "").strip()

FINGRID_FREQ_URL = "https://data.fingrid.fi/api/datasets/177/data?pageSize=5"
ENTSOE_API_URL = "https://web-api.tp.entsoe.eu/api"
ELPRISJUSTNU_URL = "https://www.elprisetjustnu.se/api/v1/prices/{year}/{month}-{day}_{zone}.json"
SMHI_METOBS_TEMP_URL = "https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/1/station/{station}/period/latest-hour/data.json"
SMHI_METOBS_WIND_URL = "https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/4/station/{station}/period/latest-hour/data.json"
SMHI_WARNINGS_URL = "https://opendata-download-warnings.smhi.se/ibww/api/version/1/warning.json"

SMHI_STATIONS = {
    "SE1": [("162860", "Luleå-Kallax"), ("180940", "Kiruna")],
    "SE2": [("137260", "Sundsvall-Midlanda"), ("134110", "Östersund")],
    "SE3": [("98230", "Stockholm"), ("71420", "Göteborg")],
    "SE4": [("52350", "Malmö"), ("65090", "Kalmar")],
}

EIC_ZONES = {
    "SE1": "10Y1001A1001A44P",
    "SE2": "10Y1001A1001A45N",
    "SE3": "10Y1001A1001A46L",
    "SE4": "10Y1001A1001A47J",
}

EIC_NEIGHBORS = {
    "NO": ["10YNO-1--------2", "10YNO-3--------J", "10YNO-4--------9"],
    "FI": ["10YFI-1--------U"],
    "DK": ["10YDK-1--------W", "10YDK-2--------M"],
    "DE": ["10Y1001A1001A82H"],
    "PL": ["10YPL-AREA-----S"],
    "LT": ["10YLT-1001A0008Q"],
}

ENTSOE_PSR_MAP = {
    "B01": "thermal",  # Biomass
    "B02": "thermal",  # Fossil Brown coal/Lignite
    "B03": "thermal",  # Fossil Coal-derived gas
    "B04": "thermal",  # Fossil Gas
    "B05": "thermal",  # Fossil Hard coal
    "B06": "thermal",  # Fossil Oil
    "B07": "thermal",  # Fossil Oil shale
    "B08": "thermal",  # Fossil Peat
    "B09": "thermal",  # Geothermal
    "B10": "hydro",    # Hydro Pumped Storage
    "B11": "hydro",    # Hydro Run-of-river and poundage
    "B12": "hydro",    # Hydro Water Reservoir
    "B13": "other",    # Marine
    "B14": "nuclear",  # Nuclear
    "B15": "other",    # Other renewable
    "B16": "solar",    # Solar
    "B17": "thermal",  # Waste
    "B18": "wind",     # Wind Offshore
    "B19": "wind",     # Wind Onshore
    "B20": "other",    # Other
}

grid_state: dict[str, Any] = {
    "status": "initializing",
    "updated_at_utc": None,
    "svk_timestamp": None,
    "production_mw": {
        "hydro": None,
        "nuclear": None,
        "wind": None,
        "thermal": None,
        "solar": None,
        "other": None,
        "total": None,
    },
    "consumption_mw": {
        "total": None,
    },
    "net_export_mw": None,
    "exchange_balance_check": {
        "interconnectors_sum_mw": None,
        "net_export_mw": None,
        "diff_mw": None,
        "ok": None,
        "tolerance_mw": 350.0,
    },
    "carbon_intensity_gco2_kwh": None,
    "fossil_free_min_pct": None,
    "plants_mw": {"Forsmark": None, "Ringhals": None, "Oskarshamn": None},
    "reactors_mw": dict.fromkeys(("F1", "F2", "F3", "R3", "R4", "O3")),
    "derived": {
        "net_export_mw": "Summa av fysiska utlandsflöden (A11) vid gemensam mätperiod; A75 − A65 används som separat kontrollvärde",
        "carbon_intensity_gco2_kwh": "Modell med schablonfaktorer per kraftslag",
        "fossil_free_min_pct": "Kända fossilfria kraftslag inklusive biomassa. Blandat avfall och okänt bränsle ingår inte.",
        "cost_since_midnight_msek": "Beräknad områdesvis från spotpriser och förbrukning för avslutade intervall",
    },
    "cost_since_midnight_msek": None,
    "weather": {
        "temperatures_c": {"SE1": None, "SE2": None, "SE3": None, "SE4": None},
        "winds_ms": {"SE1": None, "SE2": None, "SE3": None, "SE4": None},
        "stations": [],
        "warnings": [],
    },
    "reservoirs": {
        "SE1_mwh": None,
        "SE2_mwh": None,
        "SE3_mwh": None,
        "SE4_mwh": None,
        "total_mwh": None,
        "timestamp_utc": None,
        "source": "ENTSO-E A72",
    },
    "transfer_capacity_mw": {
        "SE1_SE2": None,
        "SE2_SE3": None,  # Snitt 2
        "SE3_SE4": None,
        "timestamp_utc": None,
        "source": "ENTSO-E A61",
    },
    "prices_ore_kwh": {
        "SE1": None,
        "SE2": None,
        "SE3": None,
        "SE4": None,
        "average_sweden": None,
        "history_72h": [],
        "forecast_48h": [],
        "tomorrow_available": False,
        "source": "Elprisetjustnu.se / Nord Pool",
    },
    "outages_households": {
        "SE1": None,
        "SE2": None,
        "SE3": None,
        "SE4": None,
        "total": None,
        "points": [],
        "source": "Ellevio / Vattenfall / E.ON",
    },
    "interconnectors_mw": dict.fromkeys(EIC_NEIGHBORS),
    "interconnectors_quality": {
        country: {
            "source": "ENTSO-E A11", "status": "missing", "timestamp_utc": None,
            "interval_end_utc": None, "age_seconds": None, "fetched_at_utc": None,
            "last_fetch_ok": None, "note": "Inväntar första svar",
        } for country in EIC_NEIGHBORS
    },
    "areas": {
        "SE1": {"production_mw": None, "consumption_mw": None, "balance_mw": None, "price_ore_kwh": None, "outages_households": None},
        "SE2": {"production_mw": None, "consumption_mw": None, "balance_mw": None, "price_ore_kwh": None, "outages_households": None},
        "SE3": {"production_mw": None, "consumption_mw": None, "balance_mw": None, "price_ore_kwh": None, "outages_households": None},
        "SE4": {"production_mw": None, "consumption_mw": None, "balance_mw": None, "price_ore_kwh": None, "outages_households": None},
    },
    "frequency": {
        "hz": None,
        "deviation_mhz": None,
        "source": "Fingrid Open Data (Dataset 177)",
        "timestamp_utc": None,
    },
    "data_quality": {
        "Forsmark": {"source": "Vattenfall"},
        "Ringhals": {"source": "Vattenfall"},
        "Oskarshamn": {"source": "OKG", "note": "Ingen tidsstämplad källa ansluten"},
        "production": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "ENTSO-E A75", "note": "Inväntar första svar"},
        "consumption": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "ENTSO-E A65", "note": "Inväntar första svar"},
        "interconnectors": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "ENTSO-E A11", "note": "Inväntar första svar"},
        "prices": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "Elprisetjustnu.se", "note": "Inväntar första svar"},
        "frequency": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "Fingrid Dataset 177", "note": "Inväntar första svar"},
        "outages": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "Ellevio / Vattenfall / E.ON", "note": "Inväntar första svar"},
        "weather": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "SMHI Öppna Data", "note": "Inväntar första svar"},
        "reservoirs": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "ENTSO-E A72", "note": "Inväntar första svar"},
        "transfer_capacity": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "ENTSO-E A61", "note": "Inväntar första svar"},
        "generation_units": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "ENTSO-E A73", "note": "Inväntar första svar"},
    },
    "sources": {
        "svk_controlroom": "Ersatt av ENTSO-E Transparency API (dokumenterad öppen källa)",
        "svk_status": "Ej använd (ersatt av ENTSO-E)",
        "entsoe_status": "Väntar på ENTSO-E",
        "entsoe_crossborder_status": "Väntar på utlandsflöden",
        "fingrid": "Fingrid Open Data (Frekvens i nordiska synkronområdet)",
        "prices": "Elprisetjustnu.se (Nord Pool spotpris)",
        "weather": "SMHI Öppna Data (Observationer & Vädervarningar)",
    },
    "diagnostics": {
        "entsoe_a75_last_error": None,
        "entsoe_a65_last_error": None,
        "entsoe_a11_last_error": None,
    },
}


UTC = timezone.utc
STOCKHOLM = ZoneInfo("Europe/Stockholm")
MAX_AGE = {
    "production": 3600, "consumption": 3600, "interconnectors": 3600,
    "prices": 1800, "frequency": 180, "outages": 1800, "weather": 5400,
    "reservoirs": 14 * 86400, "transfer_capacity": 7200, "generation_units": 3600,
    "Forsmark": 1800, "Ringhals": 1800, "Oskarshamn": 1800,
}
CORE = ("production", "consumption", "interconnectors")
Interval = tuple[datetime, datetime]
Series = dict[Interval, float]
_load_history: dict[str, Series] = {}
_price_history: dict[str, Series] = {}


def _now() -> datetime:
    return datetime.now(UTC)


def _utc(value: str) -> datetime:
    dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Tidszon saknas")
    return dt.astimezone(UTC)


def _number(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError("Ogiltigt tal")
    n = float(value)
    if not math.isfinite(n):
        raise ValueError("Ogiltigt tal")
    return n


def _success(key: str, stamp: datetime, note: str, end: datetime | None = None) -> None:
    grid_state["data_quality"][key].update(
        timestamp_utc=stamp.isoformat(), interval_end_utc=end.isoformat() if end else None,
        fetched_at_utc=_now().isoformat(), last_fetch_ok=True, note=note,
    )


def _failed(key: str, note: str) -> None:
    # Behåll tidigare värden och källtider, men dölj aldrig hämtningsfelet.
    grid_state["data_quality"][key].update(last_fetch_ok=False, note=note)
    if key == "interconnectors":
        for q in grid_state["interconnectors_quality"].values():
            q.update(last_fetch_ok=False, note=note)


def _period(key: str) -> tuple[str | None, str | None]:
    q = grid_state["data_quality"][key]
    return q.get("timestamp_utc"), q.get("interval_end_utc")


def _age_quality(q: dict, now: datetime, limit: int, price: bool = False) -> None:
    start, end = q.get("timestamp_utc"), q.get("interval_end_utc")
    ref = end if (end and not price) else start
    age = round(max(0.0, (now - _utc(ref)).total_seconds()), 1) if ref else None
    q.update(timestamp_utc=start, age_seconds=age, status="missing")
    if age is not None:
        current = (now < _utc(end)) if price and end else age <= limit
        q["status"] = "live" if q.get("last_fetch_ok") and age >= 0 and current else "delayed"


def _flow_summary(now: datetime) -> float | None:
    countries = grid_state["interconnectors_quality"]
    flows = grid_state["interconnectors_mw"]
    for q in countries.values():
        _age_quality(q, now, MAX_AGE["interconnectors"])
    periods = {(q["timestamp_utc"], q["interval_end_utc"]) for q in countries.values()}
    available = [c for c in EIC_NEIGHBORS if flows[c] is not None and countries[c]["status"] != "missing"]
    synced = len(available) == len(EIC_NEIGHBORS) and len(periods) == 1
    start, end = next(iter(periods)) if synced else (None, None)
    failed = [c for c, q in countries.items() if q["last_fetch_ok"] is False]
    live = sum(q["status"] == "live" for q in countries.values())
    if not available:
        status = "missing"
    elif not synced:
        status = "partial"
    else:
        status = "live" if live == len(countries) else "delayed"
    note = f"A11, {live}/{len(countries)} länder aktuella"
    if available and not synced:
        note += ", ofullständiga eller olika mätperioder"
    if failed:
        note += ", hämtningsfel för " + ", ".join(failed)
    grid_state["data_quality"]["interconnectors"].update(
        status=status, timestamp_utc=start, interval_end_utc=end,
        age_seconds=round((now - _utc(start)).total_seconds(), 1) if start else None,
        last_fetch_ok=all(q["last_fetch_ok"] for q in countries.values()), note=note,
        fetched_at_utc=min(q["fetched_at_utc"] for q in countries.values()) if synced else None,
    )
    grid_state["sources"]["entsoe_crossborder_status"] = note
    grid_state["diagnostics"]["entsoe_a11_last_error"] = (
        f"{failed[0]}: {countries[failed[0]]['note']}" if failed else None
    )
    if len(available) == len(EIC_NEIGHBORS):
        return round(sum(flows[c] for c in available), 1)
    return None


def _update_quality_metadata() -> None:
    now = _now()
    quality = grid_state["data_quality"]
    for key, limit in MAX_AGE.items():
        if key != "interconnectors":
            _age_quality(quality[key], now, limit, price=key == "prices")

    # Nettoexport/import summerar alla 6 aktuella utlandsflöden (A11), även om
    # mätperioderna mellan länderna skiljer sig åt med något intervall.
    total = _flow_summary(now)
    grid_state["net_export_mw"] = total

    # Produktion minus förbrukning används som separat kontrollvärde.
    prod_total = grid_state["production_mw"].get("total")
    cons_total = grid_state["consumption_mw"].get("total")
    gen_load_aligned = (
        _period("production") == _period("consumption")
        and _period("production")[0] is not None
        and prod_total is not None
        and cons_total is not None
    )
    gen_minus_load = round(prod_total - cons_total, 1) if gen_load_aligned else None

    # Energibalansen kontrolleras först när samtliga mätperioder överensstämmer.
    aligned = (
        gen_load_aligned
        and _period("production") == _period("interconnectors")
        and all(quality[k]["status"] == "live" for k in CORE)
    )
    check = grid_state["exchange_balance_check"]
    diff = round(total - gen_minus_load, 1) if aligned and total is not None and gen_minus_load is not None else None
    check.update(
        interconnectors_sum_mw=total,
        net_export_mw=gen_minus_load,
        diff_mw=diff,
        ok=None if diff is None else abs(diff) <= check["tolerance_mw"],
    )
    states = [quality[k]["status"] for k in CORE]
    if all(s == "live" for s in states) and check["ok"] is True:
        status = "live"
    elif all(s == "missing" for s in states):
        status = "missing"
    elif "missing" not in states and "partial" not in states and "delayed" in states:
        status = "delayed"
    else:
        status = "partial"
    grid_state.update(status=status, updated_at_utc=now.isoformat())


_update_quality_metadata()


# HTTPX loggar normalt hela GET-adressen vid INFO. ENTSO-E skickar nyckeln i URL:en.
class _HideToken(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if "securitytoken" in record.getMessage().lower():
            record.msg, record.args = "ENTSO-E HTTP-anrop (URL dold)", ()
        return True


for _name in ("httpx", "httpcore.http11", "httpcore.http2"):
    logging.getLogger(_name).addFilter(_HideToken())


def _safe_entsoe_error_msg(doc_type: str, zone_or_pair: str, exc: Exception | None,
                           status_code: int | None, elapsed_ms: float) -> str:
    # Feltext och svarskropp kan innehålla en URL med securityToken.
    reason = type(exc).__name__ if exc is not None else f"HTTP {status_code}"
    return f"{doc_type} {zone_or_pair} {reason} ({elapsed_ms:.0f} ms)"


class NoData(ValueError):
    """Ett giltigt svar saknar användbara mätpunkter."""


def _parse_series(xml: bytes, kind: str, now: datetime) -> dict[str, Series]:
    """Läs UTC-intervall. A03 gäller fram till nästa ändringspunkt, A01 bara en period."""
    root = ET.fromstring(xml)
    for el in root.iter():
        el.tag = el.tag.rsplit("}", 1)[-1]
    result: dict[str, Series] = {}
    for ts in root.iter("TimeSeries"):
        psr = "value"
        if kind == "A75":
            if ts.find("outBiddingZone_Domain.mRID") is not None and ts.find("inBiddingZone_Domain.mRID") is None:
                continue  # Exempelvis förbrukning vid pumpning
            psr = (ts.findtext(".//psrType") or "").strip()
            if not psr:
                raise ValueError("Kraftslag saknas")
        curve = ts.findtext("curveType", "A01")
        if curve not in ("A01", "A03"):
            raise ValueError("Okänd kurvtyp")
        for period in ts.findall("Period"):
            start = _utc(period.findtext("timeInterval/start", ""))
            end = _utc(period.findtext("timeInterval/end", ""))
            mins = {"PT15M": 15, "PT30M": 30, "PT60M": 60, "PT1H": 60}.get(period.findtext("resolution"))
            if not mins or not start < end <= start + timedelta(days=3):
                raise ValueError("Okänd upplösning eller period")
            step = timedelta(minutes=mins)
            size, remainder = divmod(end - start, step)
            if remainder:
                raise ValueError("Ofullständig period")
            points: dict[int, float | None] = {}
            for point in period.findall("Point"):
                pos = int(point.findtext("position", "0"))
                if not 1 <= pos <= size or pos in points:
                    raise ValueError("Ogiltig position")
                quantity = point.findtext("quantity")
                points[pos] = _number(quantity) if quantity else None
            value = None
            series = result.setdefault(psr, {})
            for pos in range(1, size + 1):
                if pos in points or curve != "A03":
                    value = points.get(pos)
                stop = start + step * pos
                if value is None or stop > now:
                    continue
                interval = (stop - step, stop)
                if value < 0 or (interval in series and series[interval] != value):
                    raise ValueError("Motstridiga mätpunkter")
                series[interval] = value
    if not result or not all(result.values()):
        raise NoData
    return result


async def _entsoe(client: httpx.AsyncClient, sem: asyncio.Semaphore, kind: str,
                  label: str, now: datetime, errors: list[str], **domains: str) -> dict[str, Series]:
    params = dict(securityToken=ENTSOE_API_KEY, documentType=kind,
                  periodStart=(now - timedelta(hours=26)).strftime("%Y%m%d%H00"),
                  periodEnd=(now + timedelta(hours=1)).strftime("%Y%m%d%H00"), **domains)
    if kind != "A11":
        params["processType"] = "A16"
    async with sem:
        t0 = time.monotonic()
        code = None
        try:
            resp = await client.get(ENTSOE_API_URL, params=params, timeout=25.0)
            code = resp.status_code
            if code == 200:
                return _parse_series(resp.content, kind, now)
            exc = None
        except Exception as error:
            exc = error
        msg = _safe_entsoe_error_msg(kind, label, exc, code, 1000 * (time.monotonic() - t0))
        errors.append(msg)
        logger.warning("ENTSO-E %s", msg)
        return {}


def _common(series: list[Series]) -> set[Interval]:
    return set.intersection(*(set(s) for s in series)) if series else set()


def _accept(key: str, interval: Interval | None, errors: list[str], doc: str) -> bool:
    previous = _period(key)[0]
    if not interval and not errors:
        errors.append(f"{doc} saknar gemensamt avslutat intervall")
    if interval and previous and interval[0] < _utc(previous):
        errors.append(f"{doc} gav äldre data än senast sparat")
    grid_state["diagnostics"][f"entsoe_{doc.lower()}_last_error"] = errors[0] if errors else None
    if errors:
        _failed(key, errors[0])
        return False
    return True


async def fetch_entsoe_generation_and_load(client: httpx.AsyncClient, now_se: datetime) -> bool:
    """Publicera varje nationell serie först när samtliga elområden har samma intervall."""
    now = now_se.astimezone(UTC)
    sem = asyncio.Semaphore(4)
    gen_errors: list[str] = []
    load_errors: list[str] = []
    if not ENTSOE_API_KEY:
        msg = "ENTSOE_API_KEY saknas"
        for key in ("production", "consumption"):
            _failed(key, msg)
        grid_state["sources"]["entsoe_status"] = msg
        return False

    async def zone_data(zone: str, eic: str):
        gen = await _entsoe(client, sem, "A75", zone, now, gen_errors, in_Domain=eic)
        load = await _entsoe(client, sem, "A65", zone, now, load_errors, outBiddingZone_Domain=eic)
        return zone, gen, load.get("value", {})

    results = await asyncio.gather(*(zone_data(z, e) for z, e in EIC_ZONES.items()))
    production = {z: gen for z, gen, _ in results}
    loads = {z: load for z, _, load in results}
    gen_times = _common([s for gen in production.values() for s in gen.values()]) if not gen_errors else set()
    load_times = _common(list(loads.values()))
    common = max(gen_times & load_times, default=None)
    # Undvik att rulla tillbaka en serie om den andra källan ligger efter.
    if common and any(_period(k)[0] and _utc(_period(k)[0]) > common[0] for k in CORE[:2]):
        common = None
    g = max(gen_times, default=None)
    l = max(load_times, default=None)
    gen_ok = _accept("production", g, gen_errors, "A75")
    load_ok = _accept("consumption", l, load_errors, "A65")
    areas = grid_state["areas"]
    if gen_ok and g:
        totals: dict[str, float] = {}
        fossil_free = 0.0
        for z, series in production.items():
            areas[z]["production_mw"] = round(sum(s[g] for s in series.values()), 1)
            for psr, data in series.items():
                cat = ENTSOE_PSR_MAP.get(psr, "other")
                totals[cat] = totals.get(cat, 0.0) + data[g]
                if psr in {"B01", "B09", "B10", "B11", "B12", "B13", "B14", "B15", "B16", "B18", "B19"}:
                    fossil_free += data[g]
        total = sum(totals.values())
        factors = {"hydro": 4, "nuclear": 6, "wind": 11, "solar": 40, "thermal": 280, "other": 120}
        out = {k: round(totals[k], 1) if k in totals else None for k in factors}
        grid_state["production_mw"] = dict(out, total=round(total, 1))
        grid_state["fossil_free_min_pct"] = round(100 * fossil_free / total, 1) if total else None
        grams = sum(mw * factors[k] for k, mw in totals.items())
        grid_state["carbon_intensity_gco2_kwh"] = round(grams / total, 1) if total else None
        _success("production", g[0], "A75 SE1–SE4, summa av rapporterade kraftslag", g[1])
    if load_ok and l:
        for z, data in loads.items():
            areas[z]["consumption_mw"] = round(data[l], 1)
        grid_state["consumption_mw"]["total"] = round(sum(data[l] for data in loads.values()), 1)
        _load_history.update(loads)
        _success("consumption", l[0], "A65 SE1–SE4", l[1])
        _update_cost(now)
    aligned = _period("production") == _period("consumption") and _period("production")[0] is not None
    for area in areas.values():
        area["balance_mw"] = round(area["production_mw"] - area["consumption_mw"], 1) if aligned else None
    # Äldre klienter läser detta fältnamn.
    grid_state["svk_timestamp"] = (_utc(_period("production")[0]).astimezone(STOCKHOLM)
                                   .strftime("%Y-%m-%d %H:%M (ENTSO-E)") if aligned else None)
    ok = gen_ok and load_ok and aligned
    grid_state["sources"]["entsoe_status"] = ("A75 + A65 SE1–SE4" if ok else
        "; ".join(gen_errors + load_errors) or "Olika perioder för A75 och A65")
    return ok


async def fetch_entsoe_reservoirs(client: httpx.AsyncClient) -> bool:
    """Hämtar aktuell fyllnadsgrad i vattenmagasin (MWh, DocumentType A72) per elområde."""
    if not ENTSOE_API_KEY:
        _failed("reservoirs", "ENTSOE_API_KEY saknas")
        return False
    now = _now()
    sem = asyncio.Semaphore(2)
    errors: list[str] = []
    values: dict[str, float] = {}
    stamps: list[datetime] = []

    async def zone_res(zone: str, eic: str) -> None:
        params = {
            "securityToken": ENTSOE_API_KEY,
            "documentType": "A72",
            "processType": "A16",
            "in_Domain": eic,
            "periodStart": (now - timedelta(days=21)).strftime("%Y%m%d%H00"),
            "periodEnd": now.strftime("%Y%m%d%H00"),
        }
        async with sem:
            try:
                resp = await client.get(ENTSOE_API_URL, params=params, timeout=20.0)
                if resp.status_code != 200:
                    errors.append(f"A72 {zone} HTTP {resp.status_code}")
                    return
                root = ET.fromstring(resp.content)
                for el in root.iter():
                    el.tag = el.tag.rsplit("}", 1)[-1]
                best: tuple[datetime, float] | None = None
                for period in root.iter("Period"):
                    start_txt = period.findtext("timeInterval/start", "")
                    if not start_txt:
                        continue
                    p_start = _utc(start_txt)
                    for point in period.findall("Point"):
                        qty = point.findtext("quantity")
                        if qty is not None:
                            val = _number(qty)
                            if best is None or p_start >= best[0]:
                                best = (p_start, val)
                if best is not None:
                    stamps.append(best[0])
                    values[zone] = round(best[1], 1)
            except Exception as exc:
                errors.append(f"A72 {zone} {type(exc).__name__}")

    await asyncio.gather(*(zone_res(z, e) for z, e in EIC_ZONES.items()))
    if values:
        res = grid_state["reservoirs"]
        for z, val in values.items():
            res[f"{z}_mwh"] = val
        res["total_mwh"] = round(sum(v for k in EIC_ZONES if (v := res.get(f"{k}_mwh")) is not None), 1)
        if stamps:
            latest = max(stamps)
            res["timestamp_utc"] = latest.isoformat()
            _success("reservoirs", latest, f"A72, {len(values)}/4 områden")
        return True

    _failed("reservoirs", errors[0] if errors else "A72 saknar data")
    return False


async def fetch_entsoe_generation_units(client: httpx.AsyncClient) -> bool:
    """Hämtar faktisk realtidsproduktion per enskild kärnkraftsreaktor (DocumentType A73) i SE3."""
    if not ENTSOE_API_KEY:
        _failed("generation_units", "ENTSOE_API_KEY saknas")
        return False
    now = _now()
    params = {
        "securityToken": ENTSOE_API_KEY,
        "documentType": "A73",
        "processType": "A16",
        "in_Domain": EIC_ZONES["SE3"],
        "psrType": "B14",  # Nuclear
        "periodStart": (now - timedelta(hours=24)).strftime("%Y%m%d%H00"),
        "periodEnd": now.strftime("%Y%m%d%H00"),
    }
    try:
        resp = await client.get(ENTSOE_API_URL, params=params, timeout=25.0)
        if resp.status_code != 200:
            _failed("generation_units", f"A73 HTTP {resp.status_code}")
            return False
        root = ET.fromstring(resp.content)
        for el in root.iter():
            el.tag = el.tag.rsplit("}", 1)[-1]

        unit_patterns = {
            "F1": re.compile(r"(forsmark\s*(?:1|block\s*1|g1[12]))|\bF1\b", re.I),
            "F2": re.compile(r"(forsmark\s*(?:2|block\s*2|g2[12]))|\bF2\b", re.I),
            "F3": re.compile(r"(forsmark\s*(?:3|block\s*3|g3[12]))|\bF3\b", re.I),
            "R3": re.compile(r"(ringhals\s*(?:3|block\s*3|g3[12]))|\bR3\b", re.I),
            "R4": re.compile(r"(ringhals\s*(?:4|block\s*4|g4[12]))|\bR4\b", re.I),
            "O3": re.compile(r"(oskarshamn\s*(?:3|block\s*3|g3[12]))|\bO3\b", re.I),
        }
        unit_totals: dict[str, float] = {}
        stamps: list[datetime] = []
        seen_names: list[str] = []

        for ts in root.iter("TimeSeries"):
            name = (
                ts.findtext(".//registeredResource.name")
                or ts.findtext(".//PowerSystemResources/name")
                or ts.findtext(".//MktPSRType/PowerSystemResources/name")
                or ts.findtext(".//registeredResource.mRID")
                or ""
            ).strip()
            if not name:
                continue
            if name not in seen_names and len(seen_names) < 8:
                seen_names.append(name)
            matched_key = next((k for k, pat in unit_patterns.items() if pat.search(name)), None)
            if not matched_key:
                continue
            best_val: tuple[datetime, float] | None = None
            for period in ts.findall("Period"):
                p_start_txt = period.findtext("timeInterval/start", "")
                if not p_start_txt:
                    continue
                p_start = _utc(p_start_txt)
                mins = {"PT15M": 15, "PT30M": 30, "PT60M": 60, "PT1H": 60}.get(period.findtext("resolution"), 60)
                step = timedelta(minutes=mins)
                for pt in period.findall("Point"):
                    pos = int(pt.findtext("position", "0"))
                    qty = pt.findtext("quantity")
                    if qty is None or pos < 1:
                        continue
                    stop = p_start + step * pos
                    if stop <= now and (best_val is None or stop >= best_val[0]):
                        best_val = (stop, _number(qty))
            if best_val is not None:
                unit_totals[matched_key] = round(unit_totals.get(matched_key, 0.0) + best_val[1], 1)
                stamps.append(best_val[0])

        if unit_totals:
            grid_state["reactors_mw"].update(unit_totals)
            for plant, units in PLANTS.items():
                present = [grid_state["reactors_mw"][u] for u in units if grid_state["reactors_mw"].get(u) is not None]
                if present:
                    grid_state["plants_mw"][plant] = round(sum(present), 1)
            latest = max(stamps)
            _success("generation_units", latest, f"A73, {len(unit_totals)} reaktorer")
            return True

        ts_count = len(list(root.iter("TimeSeries")))
        reason_txt = (root.findtext(".//Reason/text") or "").strip()
        if reason_txt:
            _failed("generation_units", f"A73 ({root.tag}): {reason_txt}")
        else:
            sample = ", ".join(seen_names[:5]) if seen_names else f"root={root.tag}, ts={ts_count}"
            _failed("generation_units", f"A73 saknade matchande reaktorer ({sample})")
        return False
    except Exception as exc:
        _failed("generation_units", f"A73 {type(exc).__name__}")
        return False


async def fetch_entsoe_transfer_capacity(client: httpx.AsyncClient) -> bool:
    """Hämtar aktuell erbjuden överföringskapacitet (MW, DocumentType A61) för SE1->SE2->SE3->SE4."""
    if not ENTSOE_API_KEY:
        _failed("transfer_capacity", "ENTSOE_API_KEY saknas")
        return False
    now = _now()
    links = [
        ("SE1_SE2", EIC_ZONES["SE1"], EIC_ZONES["SE2"]),
        ("SE2_SE3", EIC_ZONES["SE2"], EIC_ZONES["SE3"]),
        ("SE3_SE4", EIC_ZONES["SE3"], EIC_ZONES["SE4"]),
    ]
    values: dict[str, float] = {}
    stamps: list[datetime] = []
    errors: list[str] = []

    async def fetch_link(key: str, out_domain: str, in_domain: str) -> None:
        params = {
            "securityToken": ENTSOE_API_KEY,
            "documentType": "A61",
            "contract_MarketAgreement.type": "A01",
            "out_Domain": out_domain,
            "in_Domain": in_domain,
            "periodStart": (now - timedelta(hours=2)).strftime("%Y%m%d%H00"),
            "periodEnd": (now + timedelta(hours=2)).strftime("%Y%m%d%H00"),
        }
        try:
            resp = await client.get(ENTSOE_API_URL, params=params, timeout=20.0)
            if resp.status_code != 200:
                errors.append(f"A61 {key} HTTP {resp.status_code}")
                return
            root = ET.fromstring(resp.content)
            for el in root.iter():
                el.tag = el.tag.rsplit("}", 1)[-1]
            best: tuple[datetime, float] | None = None
            for period in root.iter("Period"):
                p_start_txt = period.findtext("timeInterval/start", "")
                if not p_start_txt:
                    continue
                p_start = _utc(p_start_txt)
                mins = {"PT15M": 15, "PT30M": 30, "PT60M": 60, "PT1H": 60}.get(period.findtext("resolution"), 60)
                step = timedelta(minutes=mins)
                for pt in period.findall("Point"):
                    pos = int(pt.findtext("position", "0"))
                    qty = pt.findtext("quantity")
                    if qty is None or pos < 1:
                        continue
                    slot_start = p_start + step * (pos - 1)
                    slot_end = slot_start + step
                    if slot_start <= now < slot_end or (best is None and slot_end <= now):
                        best = (slot_start, _number(qty))
            if best is not None:
                values[key] = round(best[1], 1)
                stamps.append(best[0])
        except Exception as exc:
            errors.append(f"A61 {key} {type(exc).__name__}")

    await asyncio.gather(*(fetch_link(k, o, i) for k, o, i in links))
    if values:
        cap = grid_state["transfer_capacity_mw"]
        cap.update(values)
        latest = max(stamps)
        cap["timestamp_utc"] = latest.isoformat()
        _success("transfer_capacity", latest, f"A61, {len(values)}/3 snitt")
        return True

    _failed("transfer_capacity", errors[0] if errors else "A61 saknar data")
    return False


async def fetch_fingrid_frequency(client: httpx.AsyncClient) -> bool:
    """Hämtar exakt systemfrekvens (Hz) för det nordiska synkronområdet från Fingrid."""
    _failed("frequency", "Fingrid saknar aktuellt mätvärde")
    if not FINGRID_API_KEY:
        grid_state["data_quality"]["frequency"]["note"] = "FINGRID_API_KEY saknas"
        return False

    headers = {
        "x-api-key": FINGRID_API_KEY,
        "Accept": "application/json",
    }
    try:
        resp = await client.get(FINGRID_FREQ_URL, headers=headers, timeout=10.0)
        if resp.status_code != 200:
            msg = f"Fingrid HTTP {resp.status_code}"
            grid_state["data_quality"]["frequency"]["note"] = msg
            logger.warning(msg)
            return False

        body = resp.json()
        records = body.get("data") if isinstance(body, dict) else body
        if records and isinstance(records, list):
            now = _now()
            samples = {}
            for row in records:
                try:
                    stamp = _utc(row.get("startTime") or row.get("endTime"))
                    if stamp <= now:
                        samples[stamp] = _number(row["value"])
                except (KeyError, AttributeError, ValueError, TypeError):
                    continue
            if not samples:
                return False
            latest = max(samples)
            if _period("frequency")[0] and latest < _utc(_period("frequency")[0]):
                return False
            hz, ts = samples[latest], latest.isoformat()
            grid_state["frequency"] = {
                "hz": round(hz, 3),
                "deviation_mhz": round((hz - 50.0) * 1000.0, 1),
                "source": "Fingrid Open Data (Dataset 177)",
                "timestamp_utc": ts,
            }
            _success("frequency", latest, "Fingrid 177")
            return True
        return False
    except Exception as exc:
        msg = f"Fingrid {type(exc).__name__}"
        grid_state["data_quality"]["frequency"]["note"] = msg
        logger.error("Fel vid hämtning från Fingrid API: %s", msg)
        return False


async def fetch_smhi_weather(client: httpx.AsyncClient) -> None:
    """Hämtar temperatur & vindhastighet från 2 SMHI-stationer per elområde samt varningar."""
    temps_avg: dict[str, float] = {}
    winds_avg: dict[str, float] = {}
    station_points: list[dict[str, Any]] = []
    stamps: dict[str, datetime] = {}

    for zone, station_list in SMHI_STATIONS.items():
        z_temps: list[float] = []
        z_winds: list[float] = []
        z_stamps: list[datetime] = []
        for station_id, city in station_list:
            t_val = None
            w_val = None
            try:
                rt = await client.get(SMHI_METOBS_TEMP_URL.format(station=station_id), timeout=8.0)
                if rt.status_code == 200:
                    vals = rt.json().get("value") or []
                    if vals:
                        last = max(vals, key=lambda x: x["date"])
                        stamp = datetime.fromtimestamp(last["date"] / 1000, UTC)
                        if stamp <= _now():
                            t_val = round(_number(last["value"]), 1)
                            z_temps.append(t_val)
                            z_stamps.append(stamp)
            except Exception:
                pass
            try:
                rw_ind = await client.get(SMHI_METOBS_WIND_URL.format(station=station_id), timeout=8.0)
                if rw_ind.status_code == 200:
                    vals = rw_ind.json().get("value") or []
                    if vals:
                        last = max(vals, key=lambda x: x["date"])
                        stamp = datetime.fromtimestamp(last["date"] / 1000, UTC)
                        if stamp <= _now():
                            w_val = round(_number(last["value"]), 1)
                            z_winds.append(w_val)
                            z_stamps.append(stamp)
            except Exception:
                pass
            if t_val is not None or w_val is not None:
                station_points.append({
                    "zone": zone, "id": station_id, "name": city,
                    "temp_c": t_val, "wind_ms": w_val,
                })
        if z_temps:
            temps_avg[zone] = round(sum(z_temps) / len(z_temps), 1)
        if z_winds:
            winds_avg[zone] = round(sum(z_winds) / len(z_winds), 1)
        if z_stamps:
            stamps[zone] = min(z_stamps)

    if temps_avg:
        grid_state["weather"]["temperatures_c"].update(temps_avg)
    if winds_avg:
        grid_state["weather"]["winds_ms"].update(winds_avg)
    if station_points:
        grid_state["weather"]["stations"] = station_points
    if stamps:
        grid_state["weather"].setdefault("timestamps_utc", {}).update(
            {z: t.isoformat() for z, t in stamps.items()}
        )
    if len(temps_avg) == len(SMHI_STATIONS):
        _success("weather", min(stamps.values()), "Medeltemperatur & vind, 2 stationer per område")
    else:
        _failed("weather", f"Väderdata från {len(temps_avg)}/4 områden")

    grid_state["weather"]["warnings_fetch_ok"] = False
    try:
        rw = await client.get(SMHI_WARNINGS_URL, timeout=10.0)
        if rw.status_code == 200:
            raw_warnings = rw.json()
            items = raw_warnings if isinstance(raw_warnings, list) else raw_warnings.get("warnings", [])
            parsed_warnings: list[dict[str, str]] = []
            for w in items[:8]:
                event_sv = (w.get("event") or {}).get("sv") or w.get("headline") or "Vädervarning"
                areas = w.get("warningAreas") or []
                sev_level = "Okänd"
                area_names: list[str] = []
                for a in areas:
                    lvl = ((a.get("warningLevel") or {}).get("sv") or "").strip()
                    if lvl:
                        sev_level = lvl
                    for desc in a.get("affectedAreas") or []:
                        sv_name = desc.get("sv")
                        if sv_name and sv_name not in area_names:
                            area_names.append(sv_name)
                parsed_warnings.append({
                    "event": str(event_sv),
                    "severity": sev_level,
                    "areas": ", ".join(area_names[:3]) if area_names else "Sverige",
                })
            grid_state["weather"].update(warnings=parsed_warnings, warnings_fetch_ok=True,
                                         warnings_fetched_at_utc=_now().isoformat())
    except Exception as exc:
        logger.warning("Kunde inte hämta SMHI-varningar: %s", exc)


def _update_cost(now: datetime) -> None:
    """Integrera MW × timmar × områdespris, endast för komplett historik från midnatt."""
    grid_state.update(cost_since_midnight_msek=None, cost_until_utc=None)
    if not _load_history or not _price_history:
        return
    start = now.astimezone(STOCKHOLM).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
    end = min(max(b for _, b in s) for s in _load_history.values())
    if not start < end <= now:
        return
    cost = 0.0
    for z in EIC_ZONES:
        cursor = start
        # Intervallen kan ha olika upplösning, särskilt vid historiska timpriser.
        loads = sorted(_load_history[z].items())
        prices = sorted(_price_history[z].items())
        while cursor < end:
            load = [(b, v) for (a, b), v in loads if a <= cursor < b]
            price = [(b, v) for (a, b), v in prices if a <= cursor < b]
            if len(load) != 1 or len(price) != 1:
                return
            stop = min(end, load[0][0], price[0][0])
            cost += load[0][1] * price[0][1] * (stop - cursor).total_seconds() / 3600 * 1e-5
            cursor = stop
    grid_state.update(cost_since_midnight_msek=round(cost, 2), cost_until_utc=end.isoformat())


async def fetch_spot_prices(client: httpx.AsyncClient) -> bool:
    now = _now()
    today = now.astimezone(STOCKHOLM).date()
    sem = asyncio.Semaphore(6)

    async def day(zone, date):
        url = ELPRISJUSTNU_URL.format(year=date.strftime("%Y"), month=date.strftime("%m"),
                                      day=date.strftime("%d"), zone=zone)
        slots: Series = {}
        try:
            async with sem:
                resp = await client.get(url, timeout=12.0)
            if resp.status_code == 200:
                for slot in resp.json():
                    start, end = _utc(slot["time_start"]), _utc(slot["time_end"])
                    if start < end <= start + timedelta(hours=1):
                        slots[start, end] = _number(slot["SEK_per_kWh"]) * 100
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            slots.clear()
        return zone, slots

    data = {z: {} for z in EIC_ZONES}
    for zone, series in await asyncio.gather(*(day(z, today + timedelta(days=d))
                                             for z in EIC_ZONES for d in range(-3, 2))):
        data[zone].update(series)
    common = sorted(_common(list(data.values())))
    current = [i for i in common if i[0] <= now < i[1]]
    if len(current) != 1:
        _failed("prices", "Gemensamt aktuellt pris saknas för SE1–SE4")
        return False

    slot = current[0]
    prices = grid_state["prices_ore_kwh"]
    for z, series in data.items():
        prices[z] = grid_state["areas"][z]["price_ore_kwh"] = round(series[slot], 2)
    hourly = {}
    future = []
    for interval in common:
        start, stop = interval
        avg = sum(s[interval] for s in data.values()) / len(data)
        local = start.astimezone(STOCKHOLM)
        if now - timedelta(hours=72) <= start <= now:
            hour = start.replace(minute=0, second=0, microsecond=0)
            hourly.setdefault(hour, []).append(avg)
        if stop > now and start < now + timedelta(hours=48):
            future.append({
                "timestamp": local.strftime("%Y-%m-%d %H:%M"), "timestamp_utc": start.isoformat(),
                "hour": local.hour, "label": local.strftime("%H:%M"),
                "day": "Idag" if local.date() == today else "Imorgon",
                "isCurrent": interval == slot, "ore": round(avg, 1),
            })
    prices["history_72h"] = [
        {"timestamp": dt.astimezone(STOCKHOLM).strftime("%Y-%m-%d %H:00"), "timestamp_utc": dt.isoformat(),
         "label": dt.astimezone(STOCKHOLM).strftime("%Hh"), "ore": round(sum(vals) / len(vals), 1)}
        for dt, vals in hourly.items()
    ][-72:]
    prices.update(average_sweden=round(sum(s[slot] for s in data.values()) / len(data), 1),
                  forecast_48h=future, tomorrow_available=any(r["day"] == "Imorgon" for r in future))
    _price_history.update(data)
    _update_cost(now)
    _success("prices", slot[0], "Spotpris, oviktat medel för SE1–SE4", slot[1])
    return True


async def fetch_power_outages(client: httpx.AsyncClient) -> None:
    """Hämtar pågående strömavbrott (drabbade hushåll per elområde SE1-SE4)."""
    zone_outages = {"SE1": 0, "SE2": 0, "SE3": 0, "SE4": 0}
    outage_points: list[dict[str, Any]] = []
    received = []

    sources = [
        ("Ellevio", "https://avbrott.ellevio.se/api/outages"),
        ("Vattenfall", "https://www.vattenfalleldistribution.se/api/outages"),
        ("E.ON", "https://www.eon.se/api/outages"),
    ]

    for op_name, url in sources:
        try:
            resp = await client.get(url, timeout=8.0)
            if resp.status_code != 200:
                continue
            data = resp.json()
            items = data if isinstance(data, list) else data.get("outages", data.get("items"))
            if not isinstance(items, list):
                continue
            points = []
            for idx, item in enumerate(items):
                count = next((item[k] for k in ("affectedCustomers", "customersAffected", "customers")
                              if item.get(k) is not None), None)
                customers = _number(count)
                if customers < 0 or not customers.is_integer():
                    raise ValueError
                if customers == 0:
                    continue
                zone = item.get("biddingZone") or item.get("zone")
                lat = item.get("latitude", item.get("lat"))
                lon = item.get("longitude", item.get("lon"))
                points.append({
                    "id": f"{op_name}-{idx}", "operator": op_name,
                    "zone": zone if zone in EIC_ZONES else None,
                    "municipality": str(item.get("municipality") or item.get("city") or "Okänd"),
                    "households": int(customers), "eta": str(item.get("estimatedRestorationTime") or "Okänd"),
                    "lat": _number(lat) if lat is not None else None,
                    "lon": _number(lon) if lon is not None else None,
                })
            received.append(op_name)
            outage_points.extend(points)
        except (httpx.HTTPError, AttributeError, KeyError, ValueError, TypeError):
            continue

    if len(received) != len(sources):
        _failed("outages", f"Endast {len(received)}/{len(sources)} användbara svar")
        return
    if all(p["zone"] for p in outage_points):
        for point in outage_points:
            zone_outages[point["zone"]] += point["households"]
    else:
        zone_outages = dict.fromkeys(EIC_ZONES)
    for z, count in zone_outages.items():
        grid_state["areas"][z]["outages_households"] = count
    outage_points.sort(key=lambda x: x["households"], reverse=True)
    grid_state["outages_households"] = {
        **zone_outages, "total": sum(p["households"] for p in outage_points),
        "points": [p for p in outage_points if p["lat"] is not None and p["lon"] is not None][:25],
        "source": " / ".join(received), "coverage": "Rapporterade kunder hos tre nätbolag, ej rikstäckande",
    }
    _success("outages", _now(), "Hämtningstid, kundantal från tre nätbolag")


async def fetch_entsoe_crossborder(client: httpx.AsyncClient) -> None:
    """Hämtar verkliga gränsöverskridande elflöden (MW, DocumentType A11) mot grannländerna."""
    if not ENTSOE_API_KEY:
        _failed("interconnectors", "ENTSOE_API_KEY saknas")
        _update_quality_metadata()
        return
    now = _now()
    physical_links: list[tuple[str, str, str]] = [
        ("NO", EIC_ZONES["SE1"], "10YNO-4--------9"),
        ("NO", EIC_ZONES["SE2"], "10YNO-3--------J"),
        ("NO", EIC_ZONES["SE2"], "10YNO-4--------9"),
        ("NO", EIC_ZONES["SE3"], "10YNO-1--------2"),
        ("FI", EIC_ZONES["SE1"], "10YFI-1--------U"),
        ("FI", EIC_ZONES["SE3"], "10YFI-1--------U"),
        ("DK", EIC_ZONES["SE3"], "10YDK-1--------W"),
        ("DK", EIC_ZONES["SE4"], "10YDK-2--------M"),
        ("DE", EIC_ZONES["SE4"], "10Y1001A1001A82H"),
        ("PL", EIC_ZONES["SE4"], "10YPL-AREA-----S"),
        ("LT", EIC_ZONES["SE4"], "10YLT-1001A0008Q"),
    ]
    cb_sem = asyncio.Semaphore(4)

    async def country_flow(country: str) -> None:
        # Ett land med flera långsamma förbindelser får inte ta alla fyra platser.
        local_sem = asyncio.Semaphore(2)
        errors: list[str] = []
        q = grid_state["interconnectors_quality"][country]

        async def direction(sign: int, receiver: str, sender: str) -> tuple[int, Series]:
            async with local_sem:
                data = await _entsoe(client, cb_sem, "A11", f"{sender} → {receiver}",
                                     now, errors, in_Domain=receiver, out_Domain=sender)
            return sign, data.get("value", {})

        tasks = []
        for code, se, foreign in physical_links:
            if code == country:
                tasks.extend((direction(1, foreign, se), direction(-1, se, foreign)))
        rows = await asyncio.gather(*tasks)
        target = max(_common([series for _, series in rows]), default=None)
        if errors or not target:
            note = errors[0] if errors else "A11 saknar gemensamt avslutat intervall för landet"
            q.update(last_fetch_ok=False, note=note)
        elif q["timestamp_utc"] and target[0] < _utc(q["timestamp_utc"]):
            q.update(last_fetch_ok=False, note="A11 gav äldre data än senast sparat")
        else:
            # Publicera hela landet atomärt. Även noll är ett giltigt netto.
            net = sum(sign * series[target] for sign, series in rows)
            grid_state["interconnectors_mw"][country] = round(net, 1)
            q.update(timestamp_utc=target[0].isoformat(), interval_end_utc=target[1].isoformat(),
                     fetched_at_utc=_now().isoformat(), last_fetch_ok=True,
                     note=f"A11, {len(rows)} riktningar med gemensam period")
        _update_quality_metadata()

    await asyncio.gather(*(country_flow(c) for c in EIC_NEIGHBORS))


VATTENFALL_URL = ("https://group.vattenfall.com/se/var-verksamhet/vara-energislag/"
                   "karnkraft/aktuell-karnkraftsproduktion")
PLANTS = {"Forsmark": ("F1", "F2", "F3"), "Ringhals": ("R3", "R4"), "Oskarshamn": ("O3",)}


class _PageText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden = True

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def _set_plant(name: str, values: dict[str, float], stamp: datetime) -> None:
    if stamp.tzinfo is None or stamp > _now() or set(values) != set(PLANTS[name]):
        raise ValueError("Ofullständig reaktordata")
    if _period(name)[0] and stamp < _utc(_period(name)[0]):
        raise ValueError("Äldre reaktordata")
    mw = {k: _number(v) for k, v in values.items()}
    if not all(0 <= n <= 2000 for n in mw.values()):
        raise ValueError("Ogiltig reaktoreffekt")
    grid_state["reactors_mw"].update(mw)
    grid_state["plants_mw"][name] = sum(mw.values())
    _success(name, stamp.astimezone(UTC), "Operatörens publicerade effekt")


async def fetch_vattenfall(client: httpx.AsyncClient) -> None:
    """Valfri läsning av den publicerade drifttexten. Inga uppskattningar vid ändrad layout."""
    names = ("Forsmark", "Ringhals")
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "sv-SE,sv;q=0.9,en;q=0.8",
    }
    try:
        response = await client.get(VATTENFALL_URL, headers=headers, follow_redirects=True, timeout=12.0)
        if response.status_code != 200:
            for name in names:
                _failed(name, f"Vattenfall HTTP {response.status_code}")
            return
        parser = _PageText()
        parser.feed(response.text)
        text = " ".join(" ".join(parser.parts).split())
    except Exception as exc:
        for name in names:
            _failed(name, f"Vattenfall {type(exc).__name__}")
        return
    for name in names:
        try:
            dates = re.findall(rf"{name}\s+(\d{{4}}-\d{{2}}-\d{{2}}, \d{{2}}:\d{{2}}:\d{{2}})", text)
            if len(dates) != 1:
                raise ValueError
            local = datetime.strptime(dates[0], "%Y-%m-%d, %H:%M:%S").replace(tzinfo=STOCKHOLM)
            if local.utcoffset() != local.replace(fold=1).utcoffset():
                raise ValueError  # tvetydig eller obefintlig timme vid tidsomställning
            values = {}
            for reactor in PLANTS[name]:
                matches = re.findall(rf"\b{reactor}\s*:\s*(\d{{1,4}})\s*MW\b", text)
                if len(matches) != 1:
                    raise ValueError
                values[reactor] = float(matches[0])
            _set_plant(name, values, local)
        except ValueError:
            _failed(name, "Ofullständig eller oklar driftinformation")


async def _poll(client, fetch, keys, delay):
    while True:
        try:
            if fetch is fetch_entsoe_generation_and_load:
                await fetch(client, _now().astimezone(STOCKHOLM))
            else:
                await fetch(client)
        except Exception as exc:
            note = f"{fetch.__name__}: {type(exc).__name__}"
            logger.error("%s", note)
            for key in keys:
                _failed(key, note)
        _update_quality_metadata()
        await asyncio.sleep(delay)


async def grid_background_poller() -> None:
    """Separata intervall så långsamma förbindelser inte blockerar frekvens och ålderskontroll."""
    jobs = [
        (fetch_entsoe_generation_and_load, ("production", "consumption"), 120),
        (fetch_entsoe_crossborder, ("interconnectors",), 120),
        (fetch_entsoe_reservoirs, ("reservoirs",), 3600),
        (fetch_entsoe_generation_units, ("generation_units",), 300),
        (fetch_entsoe_transfer_capacity, ("transfer_capacity",), 600),
        (fetch_fingrid_frequency, ("frequency",), 20),
        (fetch_spot_prices, ("prices",), 60),
        (fetch_power_outages, ("outages",), 300),
        (fetch_smhi_weather, ("weather",), 300),
    ]
    if os.getenv("ENABLE_VATTENFALL", "").lower() in {"1", "true", "yes"}:
        jobs.append((fetch_vattenfall, ("Forsmark", "Ringhals"), 600))
    else:
        for name in ("Forsmark", "Ringhals"):
            _failed(name, "Hämtning från Vattenfall inte aktiverad")
    async with httpx.AsyncClient(headers={"User-Agent": "SverigeJustNu-GridMonitor/1.1"}) as client:
        tasks = [asyncio.create_task(_poll(client, *job)) for job in jobs]
        try:
            while True:
                _update_quality_metadata()
                await asyncio.sleep(10)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
