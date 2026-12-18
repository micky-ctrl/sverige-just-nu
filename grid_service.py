import asyncio
import logging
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
SMHI_WARNINGS_URL = "https://opendata-download-warnings.smhi.se/ibww/api/version/1/warning.json"

SMHI_STATIONS = {
    "SE1": ("162860", "Luleå-Kallax"),
    "SE2": ("137260", "Sundsvall-Midlanda"),
    "SE3": ("98230", "Stockholm-Observatorielunden"),
    "SE4": ("52350", "Malmö"),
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

# Spåra senaste lyckade hämtning per datamängd för att avgöra LIVE vs FÖRDRÖJD vs DATA SAKNAS
_last_success_mono: dict[str, float] = {
    "production": 0.0,
    "consumption": 0.0,
    "interconnectors": 0.0,
    "prices": 0.0,
    "frequency": 0.0,
    "outages": 0.0,
    "weather": 0.0,
}

# Senaste uppmätta tidsstämpel (ISO UTC) per datamängd
_last_data_ts: dict[str, str | None] = {
    "production": None,
    "consumption": None,
    "interconnectors": None,
    "prices": None,
    "frequency": None,
    "outages": None,
    "weather": None,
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
    "cost_since_midnight_msek": None,
    "weather": {
        "temperatures_c": {"SE1": None, "SE2": None, "SE3": None, "SE4": None},
        "warnings": [],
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
    "interconnectors_mw": {
        "NO": None,
        "FI": None,
        "DK": None,
        "DE": None,
        "PL": None,
        "LT": None,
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
        "production": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "ENTSO-E A75", "note": "Inväntar första svar"},
        "consumption": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "ENTSO-E A65", "note": "Inväntar första svar"},
        "interconnectors": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "ENTSO-E A11", "note": "Inväntar första svar"},
        "prices": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "Elprisetjustnu.se", "note": "Inväntar första svar"},
        "frequency": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "Fingrid Dataset 177", "note": "Inväntar första svar"},
        "outages": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "Ellevio / Vattenfall / E.ON", "note": "Inväntar första svar"},
        "weather": {"status": "missing", "age_seconds": None, "timestamp_utc": None, "source": "SMHI Öppna Data", "note": "Inväntar första svar"},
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


def _update_quality_metadata() -> None:
    """Uppdaterar ålder och status (live / delayed / missing) för varje datamängd."""
    now_mono = time.monotonic()
    # ENTSO-E har ~15-60 min naturlig fördröjning, så vi tillåter längre fönster innan den klassas som delayed
    max_live_age = {
        "production": 3600.0,
        "consumption": 3600.0,
        "interconnectors": 3600.0,
        "prices": 1800.0,
        "frequency": 180.0,
        "outages": 1800.0,
        "weather": 3600.0,
    }
    for key, max_age in max_live_age.items():
        last_m = _last_success_mono.get(key, 0.0)
        if last_m <= 0.0:
            grid_state["data_quality"][key]["status"] = "missing"
            grid_state["data_quality"][key]["age_seconds"] = None
        else:
            age = round(now_mono - last_m, 1)
            grid_state["data_quality"][key]["age_seconds"] = age
            grid_state["data_quality"][key]["timestamp_utc"] = _last_data_ts.get(key)
            grid_state["data_quality"][key]["status"] = "live" if age <= max_age else "delayed"

    # Rimlighetskontroll: Utlandsförbindelsernas summa vs. nettoexport
    net_exp = grid_state.get("net_export_mw")
    inter = grid_state.get("interconnectors_mw") or {}
    if isinstance(net_exp, (int, float)) and all(isinstance(v, (int, float)) for v in inter.values()):
        inter_sum = round(sum(float(v) for v in inter.values()), 1)
        diff = round(inter_sum - float(net_exp), 1)
        tol = float(grid_state["exchange_balance_check"]["tolerance_mw"])
        grid_state["exchange_balance_check"] = {
            "interconnectors_sum_mw": inter_sum,
            "net_export_mw": round(float(net_exp), 1),
            "diff_mw": diff,
            "ok": abs(diff) <= tol,
            "tolerance_mw": tol,
        }


def _safe_entsoe_error_msg(doc_type: str, zone_or_pair: str, exc: Exception | None, status_code: int | None, elapsed_ms: float) -> str:
    """Skapar en säker loggsträng utan att någonsin exponera API-nyckeln."""
    if exc is not None:
        return f"{doc_type} {zone_or_pair} {type(exc).__name__} ({elapsed_ms:.0f} ms): {str(exc)[:120]}"
    return f"{doc_type} {zone_or_pair} HTTP {status_code} ({elapsed_ms:.0f} ms)"


async def fetch_entsoe_generation_and_load(client: httpx.AsyncClient, now_se: datetime) -> bool:
    """
    Hämtar verklig produktion per kraftslag (DocumentType A75) och verklig förbrukning (A65)
    för samtliga fyra svenska elområden (SE1–SE4) från ENTSO-E Transparency API.
    Ingen reservmodell/hårdkodade siffror används vid fel.
    """
    if not ENTSOE_API_KEY:
        msg = "ENTSOE_API_KEY saknas i miljövariabler"
        grid_state["sources"]["entsoe_status"] = msg
        grid_state["data_quality"]["production"]["note"] = msg
        grid_state["data_quality"]["consumption"]["note"] = msg
        return False

    now_utc = datetime.now(timezone.utc)
    start_str = (now_utc - timedelta(hours=12)).strftime("%Y%m%d%H00")
    end_str = (now_utc + timedelta(hours=1)).strftime("%Y%m%d%H00")

    prod_totals = {"hydro": 0.0, "nuclear": 0.0, "wind": 0.0, "thermal": 0.0, "solar": 0.0, "other": 0.0}
    areas_data: dict[str, dict[str, Any]] = {
        z: {
            "production_mw": None,
            "consumption_mw": None,
            "balance_mw": None,
            "price_ore_kwh": grid_state["areas"][z]["price_ore_kwh"],
            "outages_households": grid_state["areas"][z]["outages_households"],
        }
        for z in ("SE1", "SE2", "SE3", "SE4")
    }
    entsoe_sem = asyncio.Semaphore(2)
    a75_errors: list[str] = []
    a65_errors: list[str] = []

    def _parse_entsoe_series_by_time(xml_text: str) -> dict[datetime, float]:
        by_time: dict[datetime, float] = {}
        root = ET.fromstring(xml_text)
        for ts in root.iter():
            if not ts.tag.endswith("TimeSeries"):
                continue
            for period in ts.iter():
                if not period.tag.endswith("Period"):
                    continue
                start_dt: datetime | None = None
                step_mins = 15
                points: list[tuple[int, float]] = []
                for el in period.iter():
                    if el.tag.endswith("start") and el.text:
                        start_dt = datetime.fromisoformat(el.text.strip().replace("Z", "+00:00"))
                    elif el.tag.endswith("resolution") and el.text:
                        res_str = el.text.strip()
                        step_mins = 60 if res_str == "PT60M" else (30 if res_str == "PT30M" else 15)
                    elif el.tag.endswith("Point"):
                        pos_val = 1
                        qty_val: float | None = None
                        for p_el in el:
                            if p_el.tag.endswith("position") and p_el.text:
                                pos_val = int(p_el.text.strip())
                            elif p_el.tag.endswith("quantity") and p_el.text:
                                qty_val = float(p_el.text.strip())
                        if qty_val is not None:
                            points.append((pos_val, max(0.0, qty_val)))
                if start_dt is not None:
                    for pos_val, qty_val in points:
                        pt_dt = start_dt + timedelta(minutes=(pos_val - 1) * step_mins)
                        by_time[pt_dt] = by_time.get(pt_dt, 0.0) + qty_val
        return by_time

    async def _fetch_zone_data(zone: str, eic: str) -> tuple[str, dict[str, float] | None, float | None, datetime | None]:
        z_prod: dict[str, float] | None = None
        z_load: float | None = None
        prod_by_psr_time: dict[str, dict[datetime, float]] = {k: {} for k in prod_totals}
        load_by_time: dict[datetime, float] = {}
        latest_pt_dt: datetime | None = None

        # A75: Actual Generation per Type
        t0 = time.monotonic()
        try:
            async with entsoe_sem:
                r_gen = await client.get(
                    ENTSOE_API_URL,
                    params={
                        "securityToken": ENTSOE_API_KEY,
                        "documentType": "A75",
                        "processType": "A16",
                        "in_Domain": eic,
                        "periodStart": start_str,
                        "periodEnd": end_str,
                    },
                    timeout=45.0,
                )
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            if r_gen.status_code != 200:
                err = _safe_entsoe_error_msg("A75", zone, None, r_gen.status_code, elapsed_ms)
                a75_errors.append(err)
                logger.warning("ENTSO-E %s", err)
            elif "<TimeSeries>" not in r_gen.text:
                m_reason = re.search(r"<text>(.*?)</text>", r_gen.text)
                reason = m_reason.group(1) if m_reason else "Inget TimeSeries i XML"
                err = f"A75 {zone} ({elapsed_ms:.0f} ms): {reason}"
                a75_errors.append(err)
                logger.warning("ENTSO-E %s", err)
            else:
                root = ET.fromstring(r_gen.text)
                for ts in root.iter():
                    if not ts.tag.endswith("TimeSeries"):
                        continue
                    has_out_domain = any(el.tag.endswith("outBiddingZone_Domain.mRID") for el in ts.iter())
                    has_in_domain = any(el.tag.endswith("inBiddingZone_Domain.mRID") for el in ts.iter())
                    if has_out_domain and not has_in_domain:
                        continue
                    psr_type = ""
                    for el in ts.iter():
                        if el.tag.endswith("psrType") and el.text:
                            psr_type = el.text.strip()
                            break
                    cat = ENTSOE_PSR_MAP.get(psr_type, "other")
                    ts_xml = ET.tostring(ts, encoding="unicode")
                    series_map = _parse_entsoe_series_by_time(f"<Root>{ts_xml}</Root>")
                    for dt_pt, mw_val in series_map.items():
                        prod_by_psr_time[cat][dt_pt] = prod_by_psr_time[cat].get(dt_pt, 0.0) + mw_val
        except Exception as exc:
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            err = _safe_entsoe_error_msg("A75", zone, exc, None, elapsed_ms)
            a75_errors.append(err)
            logger.warning("ENTSO-E %s", err)

        # A65: Actual Total Load
        t0 = time.monotonic()
        try:
            async with entsoe_sem:
                r_load = await client.get(
                    ENTSOE_API_URL,
                    params={
                        "securityToken": ENTSOE_API_KEY,
                        "documentType": "A65",
                        "processType": "A16",
                        "outBiddingZone_Domain": eic,
                        "periodStart": start_str,
                        "periodEnd": end_str,
                    },
                    timeout=45.0,
                )
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            if r_load.status_code != 200:
                err = _safe_entsoe_error_msg("A65", zone, None, r_load.status_code, elapsed_ms)
                a65_errors.append(err)
                logger.warning("ENTSO-E %s", err)
            elif "<TimeSeries>" in r_load.text:
                load_by_time = _parse_entsoe_series_by_time(r_load.text)
        except Exception as exc:
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            err = _safe_entsoe_error_msg("A65", zone, exc, None, elapsed_ms)
            a65_errors.append(err)
            logger.warning("ENTSO-E %s", err)

        all_prod_times = sorted({dt for m in prod_by_psr_time.values() for dt in m.keys()})
        common_times = [dt for dt in all_prod_times if dt in load_by_time]
        target_dt = common_times[-1] if common_times else (all_prod_times[-1] if all_prod_times else None)

        if target_dt is not None:
            latest_pt_dt = target_dt
            z_prod = {k: 0.0 for k in prod_totals}
            for cat in z_prod:
                if target_dt in prod_by_psr_time[cat]:
                    z_prod[cat] = prod_by_psr_time[cat][target_dt]
                elif prod_by_psr_time[cat]:
                    z_prod[cat] = prod_by_psr_time[cat][max(prod_by_psr_time[cat].keys())]
            if target_dt in load_by_time:
                z_load = load_by_time[target_dt]
            elif load_by_time:
                z_load = load_by_time[max(load_by_time.keys())]
        elif load_by_time:
            latest_pt_dt = max(load_by_time.keys())
            z_load = load_by_time[latest_pt_dt]

        return zone, z_prod, z_load, latest_pt_dt

    results = await asyncio.gather(*[_fetch_zone_data(z, eic) for z, eic in EIC_ZONES.items()])

    grid_state["diagnostics"]["entsoe_a75_last_error"] = a75_errors[0] if a75_errors else None
    grid_state["diagnostics"]["entsoe_a65_last_error"] = a65_errors[0] if a65_errors else None

    prod_zones_ok = 0
    load_zones_ok = 0
    latest_data_dt: datetime | None = None

    for zone, z_prod, z_load, pt_dt in results:
        if pt_dt is not None and (latest_data_dt is None or pt_dt > latest_data_dt):
            latest_data_dt = pt_dt
        if z_prod is not None:
            prod_zones_ok += 1
            for k, v in z_prod.items():
                prod_totals[k] += v
            z_prod_sum = round(sum(z_prod.values()), 1)
            areas_data[zone]["production_mw"] = z_prod_sum
        if z_load is not None:
            load_zones_ok += 1
            areas_data[zone]["consumption_mw"] = round(z_load, 1)
        if areas_data[zone]["production_mw"] is not None and areas_data[zone]["consumption_mw"] is not None:
            areas_data[zone]["balance_mw"] = round(
                areas_data[zone]["production_mw"] - areas_data[zone]["consumption_mw"], 1
            )

    now_mono = time.monotonic()
    ts_iso = latest_data_dt.astimezone(timezone.utc).isoformat() if latest_data_dt else now_se.astimezone(timezone.utc).isoformat()

    if prod_zones_ok == 4:
        total_prod = round(sum(prod_totals.values()), 1)
        grid_state["production_mw"] = {
            **{k: round(v, 1) for k, v in prod_totals.items()},
            "total": total_prod,
        }
        _last_success_mono["production"] = now_mono
        _last_data_ts["production"] = ts_iso
        grid_state["data_quality"]["production"]["note"] = "Verifierad ENTSO-E A75 (SE1–SE4)"

        co2_grams = (
            prod_totals["hydro"] * 4.0
            + prod_totals["nuclear"] * 6.0
            + prod_totals["wind"] * 11.0
            + prod_totals["solar"] * 40.0
            + prod_totals["thermal"] * 280.0
            + prod_totals["other"] * 120.0
        )
        grid_state["carbon_intensity_gco2_kwh"] = round(co2_grams / total_prod, 1) if total_prod > 0 else None
    elif a75_errors:
        grid_state["data_quality"]["production"]["note"] = a75_errors[0]

    if load_zones_ok == 4:
        total_cons = round(sum(float(a["consumption_mw"]) for a in areas_data.values()), 1)
        grid_state["consumption_mw"]["total"] = total_cons
        _last_success_mono["consumption"] = now_mono
        _last_data_ts["consumption"] = ts_iso
        grid_state["data_quality"]["consumption"]["note"] = "Verifierad ENTSO-E A65 (SE1–SE4)"
    elif a65_errors:
        grid_state["data_quality"]["consumption"]["note"] = a65_errors[0]

    if prod_zones_ok == 4 and load_zones_ok == 4:
        grid_state["net_export_mw"] = round(
            float(grid_state["production_mw"]["total"]) - float(grid_state["consumption_mw"]["total"]), 1
        )
        grid_state["areas"] = areas_data
        grid_state["svk_timestamp"] = (
            latest_data_dt.astimezone(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d %H:%M") + " (ENTSO-E)"
            if latest_data_dt
            else now_se.strftime("%Y-%m-%d %H:%M") + " (ENTSO-E)"
        )
        grid_state["sources"]["entsoe_status"] = "Live (A75 + A65 SE1–SE4)"
        logger.info(
            "ENTSO-E SE1-SE4 uppdaterad: Prod=%.0f MW, Förbr=%.0f MW, Netto=%+.0f MW",
            grid_state["production_mw"]["total"],
            grid_state["consumption_mw"]["total"],
            grid_state["net_export_mw"],
        )
        return True

    grid_state["sources"]["entsoe_status"] = (
        a75_errors[0] if a75_errors else (a65_errors[0] if a65_errors else "Ofullständig ENTSO-E-data")
    )
    return False


async def fetch_fingrid_frequency(client: httpx.AsyncClient) -> bool:
    """Hämtar exakt systemfrekvens (Hz) för det nordiska synkronområdet från Fingrid."""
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
            latest = records[0]
            hz = float(latest.get("value", 50.0))
            ts = latest.get("startTime") or latest.get("endTime")
            grid_state["frequency"] = {
                "hz": round(hz, 3),
                "deviation_mhz": round((hz - 50.0) * 1000.0, 1),
                "source": "Fingrid Open Data (Dataset 177)",
                "timestamp_utc": ts,
            }
            _last_success_mono["frequency"] = time.monotonic()
            _last_data_ts["frequency"] = str(ts) if ts else datetime.now(timezone.utc).isoformat()
            grid_state["data_quality"]["frequency"]["note"] = "Verifierad realtidsfrekvens"
            return True
        return False
    except Exception as exc:
        msg = f"Fingrid {type(exc).__name__}"
        grid_state["data_quality"]["frequency"]["note"] = msg
        logger.error("Fel vid hämtning från Fingrid API: %s", exc)
        return False


async def fetch_smhi_weather(client: httpx.AsyncClient) -> None:
    """Hämtar temperaturer per elområde och aktiva vädervarningar från SMHI Öppna Data."""
    temps: dict[str, float] = {}
    for zone, (station_id, _city) in SMHI_STATIONS.items():
        try:
            r = await client.get(SMHI_METOBS_TEMP_URL.format(station=station_id), timeout=8.0)
            if r.status_code == 200:
                vals = r.json().get("value") or []
                if vals:
                    temps[zone] = round(float(vals[-1]["value"]), 1)
        except Exception:
            continue

    if temps:
        grid_state["weather"]["temperatures_c"].update(temps)
        _last_success_mono["weather"] = time.monotonic()
        _last_data_ts["weather"] = datetime.now(timezone.utc).isoformat()
        grid_state["data_quality"]["weather"]["note"] = f"Live ({len(temps)}/4 stationer)"

    try:
        rw = await client.get(SMHI_WARNINGS_URL, timeout=10.0)
        if rw.status_code == 200:
            raw_warnings = rw.json()
            items = raw_warnings if isinstance(raw_warnings, list) else raw_warnings.get("warnings", [])
            parsed_warnings: list[dict[str, str]] = []
            for w in items[:8]:
                event_sv = (w.get("event") or {}).get("sv") or w.get("headline") or "Vädervarning"
                areas = w.get("warningAreas") or []
                sev_level = "Gul"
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
            grid_state["weather"]["warnings"] = parsed_warnings
    except Exception as exc:
        logger.warning("Kunde inte hämta SMHI-varningar: %s", exc)


async def fetch_spot_prices(client: httpx.AsyncClient) -> bool:
    """Hämtar aktuella kvarts-/timpriser i öre/kWh (exkl. moms), 72h historik samt morgondagens priser parallellt."""
    now_se = datetime.now(ZoneInfo("Europe/Stockholm"))
    target_days = [now_se - timedelta(days=d) for d in (3, 2, 1, 0)]
    tomorrow_dt = now_se + timedelta(days=1)

    zone_current_ore: dict[str, float] = {}
    zone_day_slots: dict[str, list[dict[str, Any]]] = {z: [] for z in ("SE1", "SE2", "SE3", "SE4")}
    zone_tomorrow_slots: dict[str, list[dict[str, Any]]] = {z: [] for z in ("SE1", "SE2", "SE3", "SE4")}
    price_sem = asyncio.Semaphore(8)

    async def _fetch_day(zone: str, day_dt: datetime, is_tomorrow: bool) -> tuple[str, bool, list[dict[str, Any]]]:
        url = ELPRISJUSTNU_URL.format(
            year=day_dt.strftime("%Y"),
            month=day_dt.strftime("%m"),
            day=day_dt.strftime("%d"),
            zone=zone,
        )
        parsed_slots: list[dict[str, Any]] = []
        try:
            async with price_sem:
                resp = await client.get(url, timeout=12.0)
            if resp.status_code != 200:
                return zone, is_tomorrow, parsed_slots
            slots = resp.json()
            if not isinstance(slots, list):
                return zone, is_tomorrow, parsed_slots

            for slot in slots:
                start_raw = slot.get("time_start")
                if not start_raw:
                    continue
                sek_kwh = float(slot.get("SEK_per_kWh", 0.0))
                ore_kwh = round(sek_kwh * 100.0, 2)
                dt_slot = datetime.fromisoformat(start_raw)
                parsed_slots.append({"dt": dt_slot, "ore": ore_kwh})
        except Exception as exc:
            if not is_tomorrow:
                logger.warning("Kunde inte hämta spotpris för %s (%s): %s", zone, day_dt.strftime("%Y-%m-%d"), exc)
        return zone, is_tomorrow, parsed_slots

    tasks = []
    for zone in ("SE1", "SE2", "SE3", "SE4"):
        for day_dt in target_days:
            tasks.append(_fetch_day(zone, day_dt, False))
        tasks.append(_fetch_day(zone, tomorrow_dt, True))

    results = await asyncio.gather(*tasks)
    for zone, is_tomorrow, parsed_slots in results:
        if is_tomorrow:
            zone_tomorrow_slots[zone].extend(parsed_slots)
        else:
            zone_day_slots[zone].extend(parsed_slots)

    for zone in ("SE1", "SE2", "SE3", "SE4"):
        today_slots = sorted(
            [s for s in zone_day_slots[zone] if s["dt"].date() == now_se.date()],
            key=lambda x: x["dt"],
        )
        if not today_slots:
            continue
        past_or_now = [s for s in today_slots if s["dt"] <= now_se]
        if past_or_now:
            zone_current_ore[zone] = past_or_now[-1]["ore"]
        else:
            same_hour = [s for s in today_slots if s["dt"].hour == now_se.hour]
            zone_current_ore[zone] = same_hour[0]["ore"] if same_hour else today_slots[0]["ore"]

    if zone_current_ore:
        for z, ore in zone_current_ore.items():
            grid_state["prices_ore_kwh"][z] = ore
            if z in grid_state["areas"]:
                grid_state["areas"][z]["price_ore_kwh"] = ore

        avg_ore = round(sum(zone_current_ore.values()) / len(zone_current_ore), 1)
        grid_state["prices_ore_kwh"]["average_sweden"] = avg_ore
        _last_success_mono["prices"] = time.monotonic()
        _last_data_ts["prices"] = now_se.astimezone(timezone.utc).isoformat()
        grid_state["data_quality"]["prices"]["note"] = f"Live ({len(zone_current_ore)}/4 elområden)"

        cutoff_start = now_se - timedelta(hours=72)
        buckets: dict[str, list[float]] = {}
        for z_slots in zone_day_slots.values():
            for item in z_slots:
                dt_item = item["dt"]
                if cutoff_start <= dt_item <= now_se:
                    key = dt_item.strftime("%Y-%m-%d %H:00")
                    buckets.setdefault(key, []).append(item["ore"])

        history_72h = [
            {"timestamp": k, "label": k[11:13] + "h", "ore": round(sum(vals) / len(vals), 1)}
            for k, vals in sorted(buckets.items())
        ]
        if history_72h:
            grid_state["prices_ore_kwh"]["history_72h"] = history_72h[-72:]

        current_hour_floor = now_se.replace(minute=0, second=0, microsecond=0)
        future_buckets: dict[str, list[float]] = {}
        for z in ("SE1", "SE2", "SE3", "SE4"):
            for item in zone_day_slots[z] + zone_tomorrow_slots[z]:
                dt_item = item["dt"]
                if dt_item >= current_hour_floor:
                    key = dt_item.strftime("%Y-%m-%d %H:%M")
                    future_buckets.setdefault(key, []).append(item["ore"])

        forecast_48h = []
        for idx, (k, vals) in enumerate(sorted(future_buckets.items())[:48]):
            is_tomorrow = k[:10] == tomorrow_dt.strftime("%Y-%m-%d")
            forecast_48h.append({
                "timestamp": k,
                "hour": int(k[11:13]),
                "label": k[11:16],
                "day": "Imorgon" if is_tomorrow else "Idag",
                "isCurrent": idx == 0,
                "ore": round(sum(vals) / len(vals), 1),
            })
        if forecast_48h:
            grid_state["prices_ore_kwh"]["forecast_48h"] = forecast_48h
            grid_state["prices_ore_kwh"]["tomorrow_available"] = any(x["day"] == "Imorgon" for x in forecast_48h)

        # Beräkna kostnad sedan midnatt endast om faktisk förbrukning finns
        total_cons_mw = grid_state["consumption_mw"].get("total")
        if isinstance(total_cons_mw, (int, float)) and total_cons_mw > 0:
            midnight_se = now_se.replace(hour=0, minute=0, second=0, microsecond=0)
            today_buckets: dict[int, list[float]] = {}
            for z_slots in zone_day_slots.values():
                for item in z_slots:
                    if midnight_se <= item["dt"] <= now_se:
                        today_buckets.setdefault(item["dt"].hour, []).append(item["ore"])

            cost_msek = 0.0
            for h_idx, vals in sorted(today_buckets.items()):
                avg_h_ore = sum(vals) / len(vals)
                frac = (now_se.minute / 60.0) if h_idx == now_se.hour else 1.0
                cost_msek += float(total_cons_mw) * frac * avg_h_ore * 1e-5
            grid_state["cost_since_midnight_msek"] = round(cost_msek, 2)
        return True
    return False


async def fetch_power_outages(client: httpx.AsyncClient) -> None:
    """Hämtar pågående strömavbrott (drabbade hushåll per elområde SE1-SE4)."""
    zone_outages = {"SE1": 0, "SE2": 0, "SE3": 0, "SE4": 0}
    outage_points: list[dict[str, Any]] = []
    ok_sources = 0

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
            ok_sources += 1
            items = data if isinstance(data, list) else data.get("outages") or data.get("items") or []
            for idx, item in enumerate(items):
                customers = int(
                    item.get("affectedCustomers")
                    or item.get("customersAffected")
                    or item.get("customers")
                    or 0
                )
                if customers <= 0:
                    continue
                lat = float(item.get("latitude") or item.get("lat") or 59.3)
                lon = float(item.get("longitude") or item.get("lon") or 18.0)
                if lat >= 64.5:
                    z = "SE1"
                elif lat >= 61.2:
                    z = "SE2"
                elif lat >= 57.1:
                    z = "SE3"
                else:
                    z = "SE4"
                zone_outages[z] += customers
                muni = str(item.get("municipality") or item.get("area") or item.get("city") or z)
                eta = str(item.get("estimatedRestorationTime") or item.get("eta") or "Pågår")
                outage_points.append({
                    "id": f"{op_name}-{idx}-{muni}",
                    "operator": op_name,
                    "zone": z,
                    "municipality": muni,
                    "households": customers,
                    "eta": eta,
                    "lat": round(lat, 4),
                    "lon": round(lon, 4),
                })
        except Exception:
            continue

    if ok_sources > 0:
        total = sum(zone_outages.values())
        outage_points.sort(key=lambda x: x["households"], reverse=True)
        grid_state["outages_households"] = {
            **zone_outages,
            "total": total,
            "points": outage_points[:25],
            "source": "Ellevio / Vattenfall / E.ON",
        }
        for z, cnt in zone_outages.items():
            if z in grid_state["areas"]:
                grid_state["areas"][z]["outages_households"] = cnt
        _last_success_mono["outages"] = time.monotonic()
        _last_data_ts["outages"] = datetime.now(timezone.utc).isoformat()
        grid_state["data_quality"]["outages"]["note"] = f"Live ({ok_sources}/3 nätbolag svarade)"
    else:
        grid_state["data_quality"]["outages"]["note"] = "Inga nätbolag svarade (data saknas)"


async def fetch_entsoe_crossborder(client: httpx.AsyncClient) -> None:
    """Hämtar verkliga gränsöverskridande elflöden (MW, DocumentType A11) mot grannländerna."""
    if not ENTSOE_API_KEY:
        grid_state["data_quality"]["interconnectors"]["note"] = "ENTSOE_API_KEY saknas"
        return

    now_utc = datetime.now(timezone.utc)
    start_str = (now_utc - timedelta(hours=8)).strftime("%Y%m%d%H00")
    end_str = (now_utc + timedelta(hours=1)).strftime("%Y%m%d%H00")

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
    a11_errors: list[str] = []

    async def _fetch_dir(country: str, direction: float, in_dom: str, out_dom: str) -> tuple[str, float, bool]:
        params = {
            "securityToken": ENTSOE_API_KEY,
            "documentType": "A11",
            "in_Domain": in_dom,
            "out_Domain": out_dom,
            "periodStart": start_str,
            "periodEnd": end_str,
        }
        t0 = time.monotonic()
        try:
            async with cb_sem:
                r = await client.get(ENTSOE_API_URL, params=params, timeout=25.0)
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            if r.status_code != 200:
                err = _safe_entsoe_error_msg("A11", country, None, r.status_code, elapsed_ms)
                a11_errors.append(err)
                return country, 0.0, False
            if "<quantity>" not in r.text.lower():
                return country, 0.0, False
            root = ET.fromstring(r.text)
            quantities = [float(el.text) for el in root.iter() if el.tag.endswith("quantity") and el.text]
            if quantities:
                latest_q = quantities[-1]
                if latest_q == 0.0 and len(quantities) >= 2 and quantities[-2] > 0.0:
                    latest_q = quantities[-2]
                return country, direction * latest_q, True
        except Exception as exc:
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            err = _safe_entsoe_error_msg("A11", country, exc, None, elapsed_ms)
            a11_errors.append(err)
        return country, 0.0, False

    tasks = []
    for country, se_eic, n_eic in physical_links:
        tasks.append(_fetch_dir(country, 1.0, n_eic, se_eic))
        tasks.append(_fetch_dir(country, -1.0, se_eic, n_eic))

    results = await asyncio.gather(*tasks)
    grid_state["diagnostics"]["entsoe_a11_last_error"] = a11_errors[0] if a11_errors else None

    country_flows: dict[str, float] = {k: 0.0 for k in EIC_NEIGHBORS}
    found_any = False
    ok_links = 0

    for country, mw_delta, ok in results:
        if ok:
            country_flows[country] += mw_delta
            found_any = True
            ok_links += 1

    if found_any:
        grid_state["interconnectors_mw"] = {k: round(v, 1) for k, v in country_flows.items()}
        _last_success_mono["interconnectors"] = time.monotonic()
        _last_data_ts["interconnectors"] = now_utc.isoformat()
        note = f"Live ({ok_links}/{len(tasks)} riktningar aktiva)"
        grid_state["sources"]["entsoe_crossborder_status"] = note
        grid_state["data_quality"]["interconnectors"]["note"] = note
        logger.info("ENTSO-E utlandsflöden uppdaterade: %s", grid_state["interconnectors_mw"])
    else:
        note = a11_errors[0] if a11_errors else "Ingen A11-data från ENTSO-E"
        grid_state["sources"]["entsoe_crossborder_status"] = note
        grid_state["data_quality"]["interconnectors"]["note"] = note


async def grid_background_poller() -> None:
    """Bakgrundsloop för kraftsystemet (ENTSO-E, Fingrid, spotpriser, väder & avbrott)."""
    last_heavy_fetch = 0.0
    async with httpx.AsyncClient(headers={"User-Agent": "SverigeJustNu-GridMonitor/1.0"}) as client:
        while True:
            try:
                now_mono = time.monotonic()
                now_se = datetime.now(ZoneInfo("Europe/Stockholm"))

                fingrid_ok = await fetch_fingrid_frequency(client)
                if fingrid_ok is True:
                    grid_state["status"] = "live"

                if now_mono - last_heavy_fetch >= 45 or last_heavy_fetch == 0.0:
                    entsoe_res = await asyncio.gather(
                        fetch_entsoe_generation_and_load(client, now_se),
                        fetch_spot_prices(client),
                        fetch_power_outages(client),
                        fetch_smhi_weather(client),
                        fetch_entsoe_crossborder(client),
                        return_exceptions=True,
                    )
                    if entsoe_res[0] is True:
                        grid_state["status"] = "live"
                    last_heavy_fetch = now_mono

                _update_quality_metadata()
                grid_state["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
            except Exception as exc:
                logger.error("Oväntat fel i grid_background_poller: %s", exc)

            await asyncio.sleep(20)
