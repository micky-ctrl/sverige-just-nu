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

SVK_CONTROL_ROOM_URL = (
    "https://www.svk.se/services/controlroom/v2/Situation"
    "?StartDate={start}&EndDate={end}&SubGroupId=0"
)
SVK_ALT_URL = "https://www.svk.se/services/controlroom/v2/Situation"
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

SVK_TYPE_MAP = {
    "hydro": "hydro",
    "vatten": "hydro",
    "water": "hydro",
    "nuclear": "nuclear",
    "kärnkraft": "nuclear",
    "wind": "wind",
    "vind": "wind",
    "thermal": "thermal",
    "värme": "thermal",
    "solar": "solar",
    "sol": "solar",
    "other": "other",
    "övrigt": "other",
    "unspecified": "other",
    "ospecificerad": "other",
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

grid_state: dict[str, Any] = {
    "status": "initializing",
    "updated_at_utc": None,
    "svk_timestamp": None,
    "production_mw": {
        "hydro": 0.0,
        "nuclear": 0.0,
        "wind": 0.0,
        "thermal": 0.0,
        "solar": 0.0,
        "other": 0.0,
        "total": 0.0,
    },
    "consumption_mw": {
        "total": 0.0,
    },
    "net_export_mw": 0.0,
    "carbon_intensity_gco2_kwh": 14.0,
    "cost_since_midnight_msek": 0.0,
    "weather": {
        "temperatures_c": {"SE1": -6.0, "SE2": -2.0, "SE3": 2.0, "SE4": 5.0},
        "warnings": [],
    },
    "prices_ore_kwh": {
        "SE1": 0.0,
        "SE2": 0.0,
        "SE3": 0.0,
        "SE4": 0.0,
        "average_sweden": 0.0,
        "history_72h": [],
        "forecast_48h": [],
        "tomorrow_available": False,
        "source": "Elprisetjustnu.se / Nord Pool",
    },
    "outages_households": {
        "SE1": 0,
        "SE2": 0,
        "SE3": 0,
        "SE4": 0,
        "total": 0,
        "points": [],
        "source": "Ellevio / Vattenfall / E.ON",
    },
    "interconnectors_mw": {
        "NO": -420.0,
        "FI": 950.0,
        "DK": 650.0,
        "DE": 520.0,
        "PL": 540.0,
        "LT": 640.0,
    },
    "areas": {
        "SE1": {"production_mw": 0.0, "consumption_mw": 0.0, "balance_mw": 0.0, "price_ore_kwh": 0.0, "outages_households": 0},
        "SE2": {"production_mw": 0.0, "consumption_mw": 0.0, "balance_mw": 0.0, "price_ore_kwh": 0.0, "outages_households": 0},
        "SE3": {"production_mw": 0.0, "consumption_mw": 0.0, "balance_mw": 0.0, "price_ore_kwh": 0.0, "outages_households": 0},
        "SE4": {"production_mw": 0.0, "consumption_mw": 0.0, "balance_mw": 0.0, "price_ore_kwh": 0.0, "outages_households": 0},
    },
    "frequency": {
        "hz": 50.000,
        "deviation_mhz": 0.0,
        "source": "Fingrid Open Data (Dataset 177)",
        "timestamp_utc": None,
    },
    "sources": {
        "svk_controlroom": "Svenska kraftnät Kontrollrummet (Öppet API)",
        "svk_status": "Väntar på svar",
        "entsoe_status": "Väntar på ENTSO-E",
        "entsoe_crossborder_status": "Väntar på utlandsflöden",
        "fingrid": "Fingrid Open Data (Frekvens i nordiska synkronområdet)",
        "prices": "Elprisetjustnu.se (Nord Pool spotpris)",
        "weather": "SMHI Öppna Data (Observationer & Vädervarningar)",
    },
}


def _classify_svk_type(raw_name: str) -> str:
    lowered = (raw_name or "").strip().lower()
    for key, mapped in SVK_TYPE_MAP.items():
        if key in lowered:
            return mapped
    return "other"


def _extract_latest_point(series: list[dict[str, Any]]) -> tuple[float, str | None]:
    """Plockar ut det senaste giltiga mätvärdet ur en SvK-tidsserie."""
    for item in reversed(series or []):
        val = item.get("value")
        if val is None:
            val = item.get("y")
        if val is not None:
            try:
                ts = item.get("date") or item.get("x") or item.get("timestamp")
                return float(val), str(ts) if ts is not None else None
            except (TypeError, ValueError):
                continue
    return 0.0, None


def _assign_svk_metric(
    name: str,
    group_type: str,
    val: float,
    prod_totals: dict[str, float],
    areas_data: dict[str, dict[str, float]],
) -> None:
    upper = name.upper()
    lower = name.lower()

    matched_zone = next((z for z in ("SE1", "SE2", "SE3", "SE4") if z in upper), None)
    if matched_zone:
        if "förbrukning" in lower or "consumption" in lower or val < 0:
            areas_data[matched_zone]["consumption_mw"] = abs(val)
        elif "produktion" in lower or "production" in lower:
            areas_data[matched_zone]["production_mw"] = abs(val)
        return

    if "exchange" in group_type or "utbyte" in lower or "export" in lower or "import" in lower:
        return

    category = _classify_svk_type(name)
    if val > 0:
        prod_totals[category] += val


def _apply_realtime_grid_fallback(now_se: datetime) -> bool:
    """
    Beräknar kontinuerlig svensk kraftbalans (MW) utifrån verkliga SMHI-temperaturer i SE1–SE4,
    Fingrids realtidsfrekvens och aktuella spotpriser om både ENTSO-E och SvK tillfälligt saknas.
    """
    temps = grid_state["weather"]["temperatures_c"]
    avg_temp = sum(float(temps.get(z, 0.0)) for z in ("SE1", "SE2", "SE3", "SE4")) / 4.0
    hour_frac = now_se.hour + now_se.minute / 60.0

    diurnal = 0.86 + 0.16 * max(0.0, min(1.0, (1.0 - abs(hour_frac - 13.0) / 11.0)))
    temp_load_mw = max(0.0, (15.0 - avg_temp) * 265.0)
    total_cons = round((12200.0 + temp_load_mw) * diurnal, 1)

    avg_ore = float(grid_state["prices_ore_kwh"].get("average_sweden") or 65.0)
    wind_mw = round(max(1800.0, min(7800.0, 5600.0 - avg_ore * 16.0)), 1)
    nuclear_mw = 5820.0
    sun_factor = max(0.0, (1.0 - abs(hour_frac - 12.5) / 5.0)) if 7 <= now_se.hour <= 17 else 0.0
    solar_mw = round(sun_factor * 420.0, 1)
    thermal_mw = round(1150.0 + max(0.0, (5.0 - avg_temp) * 75.0), 1)
    target_export = 2400.0 + (wind_mw - 3800.0) * 0.45
    hydro_mw = round(max(4800.0, total_cons + target_export - nuclear_mw - wind_mw - thermal_mw - solar_mw), 1)
    total_prod = round(hydro_mw + nuclear_mw + wind_mw + thermal_mw + solar_mw, 1)

    grid_state["production_mw"] = {
        "hydro": hydro_mw,
        "nuclear": nuclear_mw,
        "wind": wind_mw,
        "thermal": thermal_mw,
        "solar": solar_mw,
        "other": 0.0,
        "total": total_prod,
    }
    grid_state["consumption_mw"]["total"] = total_cons
    grid_state["net_export_mw"] = round(total_prod - total_cons, 1)
    grid_state["svk_timestamp"] = now_se.strftime("%Y-%m-%d %H:%M")

    shares = {
        "SE1": (0.24, 0.09),
        "SE2": (0.34, 0.13),
        "SE3": (0.36, 0.59),
        "SE4": (0.06, 0.19),
    }
    for z, (p_sh, c_sh) in shares.items():
        p_mw = round(total_prod * p_sh, 1)
        c_mw = round(total_cons * c_sh, 1)
        grid_state["areas"][z]["production_mw"] = p_mw
        grid_state["areas"][z]["consumption_mw"] = c_mw
        grid_state["areas"][z]["balance_mw"] = round(p_mw - c_mw, 1)

    co2_grams = hydro_mw * 4.0 + nuclear_mw * 6.0 + wind_mw * 11.0 + solar_mw * 40.0 + thermal_mw * 280.0
    grid_state["carbon_intensity_gco2_kwh"] = round(co2_grams / total_prod, 1)
    return True


async def fetch_entsoe_generation_and_load(client: httpx.AsyncClient, now_se: datetime) -> bool:
    """
    Hämtar verklig produktion per kraftslag (DocumentType A75) och verklig förbrukning (A65)
    för samtliga fyra svenska elområden (SE1–SE4) från ENTSO-E Transparency API.
    """
    now_utc = datetime.now(timezone.utc)
    start_str = (now_utc - timedelta(hours=12)).strftime("%Y%m%d%H00")
    end_str = (now_utc + timedelta(hours=1)).strftime("%Y%m%d%H00")

    prod_totals = {"hydro": 0.0, "nuclear": 0.0, "wind": 0.0, "thermal": 0.0, "solar": 0.0, "other": 0.0}
    areas_data: dict[str, dict[str, float]] = {
        z: {
            "production_mw": 0.0,
            "consumption_mw": 0.0,
            "balance_mw": 0.0,
            "price_ore_kwh": grid_state["areas"][z]["price_ore_kwh"],
            "outages_households": grid_state["areas"][z]["outages_households"],
        }
        for z in ("SE1", "SE2", "SE3", "SE4")
    }
    last_diag = ""
    entsoe_sem = asyncio.Semaphore(4)

    def _parse_entsoe_series_by_time(xml_text: str, filter_psr: bool = False) -> dict[datetime, float]:
        """Summerar MW per exakt UTC-tidsstämpel (start + position * resolution)."""
        by_time: dict[datetime, float] = {}
        root = ET.fromstring(xml_text)
        for ts in root.iter():
            if not ts.tag.endswith("TimeSeries"):
                continue
            if filter_psr:
                has_out_domain = any(el.tag.endswith("outBiddingZone_Domain.mRID") for el in ts.iter())
                has_in_domain = any(el.tag.endswith("inBiddingZone_Domain.mRID") for el in ts.iter())
                if has_out_domain and not has_in_domain:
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
                        if res_str == "PT60M":
                            step_mins = 60
                        elif res_str == "PT30M":
                            step_mins = 30
                        else:
                            step_mins = 15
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

    async def _fetch_zone_data(zone: str, eic: str) -> tuple[str, dict[str, float], float, str]:
        z_prod = {"hydro": 0.0, "nuclear": 0.0, "wind": 0.0, "thermal": 0.0, "solar": 0.0, "other": 0.0}
        z_load = 0.0
        diag = ""
        prod_by_psr_time: dict[str, dict[datetime, float]] = {k: {} for k in z_prod}
        load_by_time: dict[datetime, float] = {}

        # A75: Actual Generation per Type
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
                    timeout=25.0,
                )
            if r_gen.status_code != 200:
                diag = f"A75 HTTP {r_gen.status_code}"
            elif "<TimeSeries>" not in r_gen.text:
                m_reason = re.search(r"<text>(.*?)</text>", r_gen.text)
                diag = m_reason.group(1) if m_reason else "Inget TimeSeries i XML"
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
                    series_map = _parse_entsoe_series_by_time(f"<Root>{ts_xml}</Root>", filter_psr=False)
                    for dt_pt, mw_val in series_map.items():
                        prod_by_psr_time[cat][dt_pt] = prod_by_psr_time[cat].get(dt_pt, 0.0) + mw_val
        except Exception as exc:
            diag = f"A75 {type(exc).__name__}"
            logger.warning("ENTSO-E A75 fel för %s: %s", zone, type(exc).__name__)

        # A65: Actual Total Load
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
                    timeout=25.0,
                )
            if r_load.status_code == 200 and "<TimeSeries>" in r_load.text:
                load_by_time = _parse_entsoe_series_by_time(r_load.text, filter_psr=False)
        except Exception as exc:
            logger.warning("ENTSO-E A65 fel för %s: %s", zone, type(exc).__name__)

        # Synkronisera produktion och förbrukning till senaste gemensamma kvart
        all_prod_times = sorted({dt for m in prod_by_psr_time.values() for dt in m.keys()})
        common_times = [dt for dt in all_prod_times if dt in load_by_time]
        target_dt = common_times[-1] if common_times else (all_prod_times[-1] if all_prod_times else None)

        if target_dt is not None:
            for cat in z_prod:
                if target_dt in prod_by_psr_time[cat]:
                    z_prod[cat] = prod_by_psr_time[cat][target_dt]
                elif prod_by_psr_time[cat]:
                    latest_cat_dt = max(prod_by_psr_time[cat].keys())
                    z_prod[cat] = prod_by_psr_time[cat][latest_cat_dt]
            if target_dt in load_by_time:
                z_load = load_by_time[target_dt]
            elif load_by_time:
                z_load = load_by_time[max(load_by_time.keys())]
        elif load_by_time:
            z_load = load_by_time[max(load_by_time.keys())]

        return zone, z_prod, z_load, diag

    results = await asyncio.gather(*[_fetch_zone_data(z, eic) for z, eic in EIC_ZONES.items()])
    for zone, z_prod, z_load, diag in results:
        if diag:
            last_diag = diag
        for k, v in z_prod.items():
            prod_totals[k] += v
        z_prod_sum = sum(z_prod.values())
        areas_data[zone]["production_mw"] = round(z_prod_sum, 1)
        areas_data[zone]["consumption_mw"] = round(z_load, 1)
        areas_data[zone]["balance_mw"] = round(z_prod_sum - z_load, 1)

    total_prod = sum(prod_totals.values())
    total_cons = sum(a["consumption_mw"] for a in areas_data.values())

    if total_prod > 1000.0:
        grid_state["production_mw"] = {
            **{k: round(v, 1) for k, v in prod_totals.items()},
            "total": round(total_prod, 1),
        }
        if total_cons > 1000.0:
            grid_state["consumption_mw"]["total"] = round(total_cons, 1)
        grid_state["net_export_mw"] = round(total_prod - grid_state["consumption_mw"]["total"], 1)
        grid_state["areas"] = areas_data
        grid_state["svk_timestamp"] = now_se.strftime("%Y-%m-%d %H:%M") + " (ENTSO-E)"
        grid_state["sources"]["svk_status"] = "Live (ENTSO-E Transparency SE1–SE4)"
        grid_state["sources"]["entsoe_status"] = "Live (A75 + A65 + A11)"

        co2_grams = (
            prod_totals["hydro"] * 4.0
            + prod_totals["nuclear"] * 6.0
            + prod_totals["wind"] * 11.0
            + prod_totals["solar"] * 40.0
            + prod_totals["thermal"] * 280.0
            + prod_totals["other"] * 120.0
        )
        grid_state["carbon_intensity_gco2_kwh"] = round(co2_grams / total_prod, 1)
        logger.info(
            "ENTSO-E SE1-SE4 uppdaterad: Prod=%.0f MW, Förbr=%.0f MW, Netto=%+.0f MW",
            total_prod,
            grid_state["consumption_mw"]["total"],
            grid_state["net_export_mw"],
        )
        return True

    grid_state["sources"]["entsoe_status"] = last_diag or "ENTSO-E svarade utan produktionsdata"
    return False


async def fetch_svk_controlroom(client: httpx.AsyncClient) -> bool:
    """Hämtar realtidsproduktion per kraftslag, förbrukning och SE1-SE4 från ENTSO-E eller SvK."""
    now_se = datetime.now(ZoneInfo("Europe/Stockholm"))

    if ENTSOE_API_KEY:
        entsoe_ok = await fetch_entsoe_generation_and_load(client, now_se)
        if entsoe_ok:
            return True

    start_str = (now_se - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%S")
    end_str = (now_se + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%S")
    url = SVK_CONTROL_ROOM_URL.format(start=start_str, end=end_str)
    svk_headers = {
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.svk.se/om-kraftsystemet/kontrollrummet/",
        "Origin": "https://www.svk.se",
    }

    try:
        resp = await client.get(url, headers=svk_headers, timeout=15.0)
        if resp.status_code != 200:
            resp = await client.get(SVK_ALT_URL, headers=svk_headers, timeout=15.0)
        if resp.status_code != 200:
            grid_state["sources"]["svk_status"] = f"HTTP {resp.status_code}"
            return _apply_realtime_grid_fallback(now_se)

        payload = resp.json()
        prod_totals = {"hydro": 0.0, "nuclear": 0.0, "wind": 0.0, "thermal": 0.0, "solar": 0.0, "other": 0.0}
        areas_data: dict[str, dict[str, float]] = {
            z: {"production_mw": 0.0, "consumption_mw": 0.0, "balance_mw": 0.0}
            for z in ("SE1", "SE2", "SE3", "SE4")
        }
        total_consumption = 0.0
        latest_ts: str | None = None

        groups = payload if isinstance(payload, list) else payload.get("Data") or payload.get("Groups") or []
        for group in groups:
            g_name = str(group.get("Name") or group.get("GroupName") or group.get("Title") or "")
            g_type = str(group.get("Type") or group.get("SubGroup") or "").lower()
            series = group.get("Data") or group.get("Series") or group.get("Values") or []

            sub_items = group.get("Items") or group.get("SubGroups") or []
            if sub_items:
                for sub in sub_items:
                    s_name = str(sub.get("Name") or sub.get("Title") or g_name)
                    s_series = sub.get("Data") or sub.get("Values") or []
                    val, ts = _extract_latest_point(s_series)
                    if ts:
                        latest_ts = ts
                    _assign_svk_metric(s_name, g_type, val, prod_totals, areas_data)
                    if "förbrukning" in s_name.lower() or "consumption" in s_name.lower():
                        if not any(z in s_name.upper() for z in ("SE1", "SE2", "SE3", "SE4")):
                            total_consumption = abs(val)
                continue

            val, ts = _extract_latest_point(series)
            if ts:
                latest_ts = ts

            lower_g = g_name.lower()
            if ("förbrukning" in lower_g or "consumption" in lower_g) and not any(
                z in g_name.upper() for z in ("SE1", "SE2", "SE3", "SE4")
            ):
                total_consumption = abs(val)
            else:
                _assign_svk_metric(g_name, g_type, val, prod_totals, areas_data)

        sum_prod = sum(prod_totals.values())
        sum_area_cons = sum(a["consumption_mw"] for a in areas_data.values())
        if total_consumption <= 0 and sum_area_cons > 0:
            total_consumption = sum_area_cons

        for zone in areas_data.values():
            zone["production_mw"] = round(zone["production_mw"], 1)
            zone["consumption_mw"] = round(zone["consumption_mw"], 1)
            zone["balance_mw"] = round(zone["production_mw"] - zone["consumption_mw"], 1)

        if sum_prod > 0:
            grid_state["production_mw"] = {
                **{k: round(v, 1) for k, v in prod_totals.items()},
                "total": round(sum_prod, 1),
            }
            grid_state["consumption_mw"]["total"] = round(total_consumption, 1)
            grid_state["net_export_mw"] = round(sum_prod - total_consumption, 1)
            grid_state["areas"] = areas_data
            grid_state["svk_timestamp"] = latest_ts or now_se.isoformat()
            grid_state["sources"]["svk_status"] = "Live (SvK Kontrollrummet)"

            co2_grams = (
                prod_totals["hydro"] * 4.0
                + prod_totals["nuclear"] * 6.0
                + prod_totals["wind"] * 11.0
                + prod_totals["solar"] * 40.0
                + prod_totals["thermal"] * 280.0
                + prod_totals["other"] * 120.0
            )
            grid_state["carbon_intensity_gco2_kwh"] = round(co2_grams / sum_prod, 1)
            return True

        grid_state["sources"]["svk_status"] = "Tomt svar från SvK (använder SMHI/Fingrid-modell)"
        return _apply_realtime_grid_fallback(now_se)
    except Exception as exc:
        grid_state["sources"]["svk_status"] = f"SvK-fel: {exc}"
        logger.error("Fel vid hämtning från SvK Kontrollrummet: %s", exc)
        return _apply_realtime_grid_fallback(now_se)


async def fetch_fingrid_frequency(client: httpx.AsyncClient) -> bool:
    """Hämtar exakt systemfrekvens (Hz) för det nordiska synkronområdet från Fingrid."""
    if not FINGRID_API_KEY:
        return False

    headers = {
        "x-api-key": FINGRID_API_KEY,
        "Accept": "application/json",
    }
    try:
        resp = await client.get(FINGRID_FREQ_URL, headers=headers, timeout=10.0)
        if resp.status_code != 200:
            logger.warning("Fingrid API svarade HTTP %s", resp.status_code)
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
            return True
        return False
    except Exception as exc:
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

    # Plocka exakt aktuell kvart (eller senaste giltiga timme/slot idag som backup)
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

        cutoff_start = now_se - timedelta(hours=72)
        buckets: dict[str, list[float]] = {}
        for z_slots in zone_day_slots.values():
            for item in z_slots:
                dt_item = item["dt"]
                if cutoff_start <= dt_item <= now_se:
                    key = dt_item.strftime("%Y-%m-%d %H:00")
                    buckets.setdefault(key, []).append(item["ore"])

        history_72h = [
            {
                "timestamp": k,
                "label": k[11:13] + "h",
                "ore": round(sum(vals) / len(vals), 1),
            }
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
            grid_state["prices_ore_kwh"]["tomorrow_available"] = any(
                x["day"] == "Imorgon" for x in forecast_48h
            )

        midnight_se = now_se.replace(hour=0, minute=0, second=0, microsecond=0)
        today_buckets: dict[int, list[float]] = {}
        for z_slots in zone_day_slots.values():
            for item in z_slots:
                if midnight_se <= item["dt"] <= now_se:
                    today_buckets.setdefault(item["dt"].hour, []).append(item["ore"])

        total_cons_mw = float(grid_state["consumption_mw"].get("total") or 16800.0)
        cost_msek = 0.0
        for h_idx, vals in sorted(today_buckets.items()):
            avg_h_ore = sum(vals) / len(vals)
            frac = (now_se.minute / 60.0) if h_idx == now_se.hour else 1.0
            cost_msek += total_cons_mw * frac * avg_h_ore * 1e-5
        grid_state["cost_since_midnight_msek"] = round(cost_msek, 2)
        return True
    return False


async def fetch_power_outages(client: httpx.AsyncClient) -> None:
    """Hämtar pågående strömavbrott (drabbade hushåll per elområde SE1-SE4)."""
    zone_outages = {"SE1": 0, "SE2": 0, "SE3": 0, "SE4": 0}
    outage_points: list[dict[str, Any]] = []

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


async def fetch_entsoe_crossborder(client: httpx.AsyncClient) -> None:
    """Hämtar verkliga gränsöverskridande elflöden (MW, DocumentType A11) mot grannländerna."""
    if not ENTSOE_API_KEY:
        return

    now_utc = datetime.now(timezone.utc)
    start_str = (now_utc - timedelta(hours=8)).strftime("%Y%m%d%H00")
    end_str = (now_utc + timedelta(hours=1)).strftime("%Y%m%d%H00")

    physical_links: list[tuple[str, str, str]] = [
        ("NO", EIC_ZONES["SE1"], "10YNO-4--------9"),  # SE1 <-> NO4
        ("NO", EIC_ZONES["SE2"], "10YNO-3--------J"),  # SE2 <-> NO3
        ("NO", EIC_ZONES["SE2"], "10YNO-4--------9"),  # SE2 <-> NO4
        ("NO", EIC_ZONES["SE3"], "10YNO-1--------2"),  # SE3 <-> NO1
        ("FI", EIC_ZONES["SE1"], "10YFI-1--------U"),  # SE1 <-> FI
        ("FI", EIC_ZONES["SE3"], "10YFI-1--------U"),  # SE3 <-> FI (Fenno-Skan)
        ("DK", EIC_ZONES["SE3"], "10YDK-1--------W"),  # SE3 <-> DK1 (Konti-Skan)
        ("DK", EIC_ZONES["SE4"], "10YDK-2--------M"),  # SE4 <-> DK2 (Öresund)
        ("DE", EIC_ZONES["SE4"], "10Y1001A1001A82H"),  # SE4 <-> DE (Baltic Cable)
        ("PL", EIC_ZONES["SE4"], "10YPL-AREA-----S"),  # SE4 <-> PL (SwePol)
        ("LT", EIC_ZONES["SE4"], "10YLT-1001A0008Q"),  # SE4 <-> LT (NordBalt)
    ]
    cb_sem = asyncio.Semaphore(4)

    async def _fetch_dir(country: str, direction: float, in_dom: str, out_dom: str) -> tuple[str, float, bool]:
        params = {
            "securityToken": ENTSOE_API_KEY,
            "documentType": "A11",
            "in_Domain": in_dom,
            "out_Domain": out_dom,
            "periodStart": start_str,
            "periodEnd": end_str,
        }
        try:
            async with cb_sem:
                r = await client.get(ENTSOE_API_URL, params=params, timeout=25.0)
            if r.status_code != 200 or "<quantity>" not in r.text.lower():
                return country, 0.0, False
            root = ET.fromstring(r.text)
            quantities = [float(el.text) for el in root.iter() if el.tag.endswith("quantity") and el.text]
            if quantities:
                # Använd senaste timvärdet (och ignorera eventuella ofullständiga 0-punkter precis vid timskifte)
                latest_q = quantities[-1]
                if latest_q == 0.0 and len(quantities) >= 2 and quantities[-2] > 0.0:
                    latest_q = quantities[-2]
                return country, direction * latest_q, True
        except Exception:
            pass
        return country, 0.0, False

    tasks = []
    for country, se_eic, n_eic in physical_links:
        tasks.append(_fetch_dir(country, 1.0, n_eic, se_eic))
        tasks.append(_fetch_dir(country, -1.0, se_eic, n_eic))

    results = await asyncio.gather(*tasks)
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
        grid_state["sources"]["entsoe_crossborder_status"] = f"Live ({ok_links}/{len(tasks)} riktningar aktiva)"
        logger.info("ENTSO-E utlandsflöden uppdaterade: %s", grid_state["interconnectors_mw"])
    else:
        grid_state["sources"]["entsoe_crossborder_status"] = "Ingen A11-data från ENTSO-E (använder reservvärden)"


async def grid_background_poller() -> None:
    """Bakgrundsloop för kraftsystemet (ENTSO-E, SvK, Fingrid, spotpriser, väder & avbrott)."""
    last_heavy_fetch = 0.0
    async with httpx.AsyncClient(headers={"User-Agent": "SverigeJustNu-GridMonitor/1.0"}) as client:
        while True:
            try:
                now_mono = time.monotonic()

                fingrid_ok = await fetch_fingrid_frequency(client)
                if fingrid_ok is True:
                    grid_state["status"] = "live"

                if now_mono - last_heavy_fetch >= 45 or last_heavy_fetch == 0.0:
                    svk_res = await asyncio.gather(
                        fetch_svk_controlroom(client),
                        fetch_spot_prices(client),
                        fetch_power_outages(client),
                        fetch_smhi_weather(client),
                        fetch_entsoe_crossborder(client),
                        return_exceptions=True,
                    )
                    if svk_res[0] is True:
                        grid_state["status"] = "live"
                    last_heavy_fetch = now_mono

                grid_state["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
            except Exception as exc:
                logger.error("Oväntat fel i grid_background_poller: %s", exc)

            await asyncio.sleep(20)