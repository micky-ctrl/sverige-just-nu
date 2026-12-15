import asyncio
import logging
import os
import re
import xml.etree.ElementTree as ET
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("svk-backend")

# API-nycklar från .env
FINGRID_API_KEY = os.getenv("FINGRID_API_KEY", "").strip()
ENTSOE_API_KEY = os.getenv("ENTSOE_API_KEY", "").strip()
TRAFIKVERKET_API_KEY = os.getenv("TRAFIKVERKET_API_KEY", "").strip()

# Endpoints
FINGRID_FREQ_URL = "https://data.fingrid.fi/api/datasets/177/data/latest"
SVK_CKAN_BASE = "https://data.svk.se/sv/api/3/action"
SVK_CONTROLROOM_URL = "https://www.svk.se/services/controlroom/v2/situation"
SVK_MAP_URL = "https://www.svk.se/services/controlroom/v2/map"
ENTSOE_API_URL = "https://web-api.tp.entsoe.eu/api"
ELPRISET_API_BASE = "https://www.elprisetjustnu.se/api/v1/prices"
SMHI_METOBS_TEMP_URL = "https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/1/station/{station}/period/latest-hour/data.json"
SMHI_WARNINGS_URL = "https://opendata-download-warnings.smhi.se/ibww/api/version/1/warning.json"
TRAFIKVERKET_URL = "https://api.trafikinfo.trafikverket.se/v2/data.json"
POLISEN_EVENTS_URL = "https://polisen.se/api/events"

TRAFFIC_POLICE_TYPES = {
    "Trafikolycka",
    "Trafikolycka, personskada",
    "Trafikolycka, vilt",
    "Trafikolycka, smitning från",
    "Trafikbrott",
    "Trafikhinder",
    "Trafikkontroll",
    "Rattfylleri",
    "Olovlig körning",
}

traffic_state: dict[str, Any] = {
    "status": "initializing",
    "trafikverket_configured": bool(TRAFIKVERKET_API_KEY),
    "updated_at_utc": None,
    "summary": {
        "active_accidents": 4,
        "roadworks": 18,
        "slippery_sections": 12,
        "police_traffic_events": 0,
        "coldest_road_c": -8.4,
        "coldest_station": "E4 Gällivare",
        "avg_speed_kmh": 84,
    },
    "road_condition_share": {"dry": 54, "wet": 26, "slippery": 13, "snow_ice": 7},
    "incidents": [],
    "police_events": [],
    "weather_stations": [],
    "cameras": [],
    "warnings": [],
    "sources": {
        "trafikverket": "Inväntar TRAFIKVERKET_API_KEY",
        "polisen": "Polisen.se Öppet API",
        "smhi": "SMHI Vädervarningar",
    },
}

# SMHI väderstationer för temperatur per elområde (Luleå, Sundsvall, Stockholm, Malmö)
SMHI_ZONE_STATIONS = {
    "SE1": {"station": "162860", "city": "Luleå", "lat": 65.58, "lon": 22.15},
    "SE2": {"station": "127310", "city": "Sundsvall", "lat": 62.39, "lon": 17.31},
    "SE3": {"station": "98210", "city": "Stockholm", "lat": 59.33, "lon": 18.06},
    "SE4": {"station": "52350", "city": "Malmö", "lat": 55.60, "lon": 13.00},
}

# Öppna driftinformations-endpoints hos större elnätsbolag
ELLEVIO_OUTAGE_URLS = [
    "https://avbrottskarta.ellevio.se/api/outages",
    "https://avbrottskarta.ellevio.se/data/outages.json",
]
VATTENFALL_OUTAGE_URLS = [
    "https://www.vattenfalleldistribution.se/api/outages",
    "https://driftinformation.vattenfalleldistribution.se/api/outages",
]

# Mappning från svenska län till elområde (SE1-SE4)
COUNTY_TO_ZONE: dict[str, str] = {
    "norrbotten": "SE1",
    "västerbotten": "SE2",
    "jämtland": "SE2",
    "västernorrland": "SE2",
    "gävleborg": "SE3",
    "dalarna": "SE3",
    "värmland": "SE3",
    "örebro": "SE3",
    "västmanland": "SE3",
    "uppsala": "SE3",
    "stockholm": "SE3",
    "södermanland": "SE3",
    "östergötland": "SE3",
    "västra götaland": "SE3",
    "halland": "SE3",
    "jönköping": "SE3",
    "gotland": "SE3",
    "kalmar": "SE4",
    "kronoberg": "SE4",
    "blekinge": "SE4",
    "skåne": "SE4",
}

# EIC-koder för Sveriges 4 elområden (används av ENTSO-E)
SWEDEN_ZONES = {
    "SE1": "10Y1001A1001A44P",
    "SE2": "10Y1001A1001A45N",
    "SE3": "10Y1001A1001A46L",
    "SE4": "10Y1001A1001A47J",
}

# ENTSO-E PSR-typer till våra kraftslag
PSR_TYPE_MAP = {
    "B10": "hydro",    # Hydro Pumped Storage
    "B11": "hydro",    # Hydro Run-of-river and poundage
    "B12": "hydro",    # Hydro Water Reservoir
    "B14": "nuclear",  # Nuclear
    "B18": "wind",     # Wind Offshore
    "B19": "wind",     # Wind Onshore
    "B16": "solar",    # Solar
    "B01": "thermal",  # Biomass
    "B02": "thermal",  # Fossil Brown coal
    "B04": "thermal",  # Fossil Gas
    "B05": "thermal",  # Fossil Hard coal
    "B06": "thermal",  # Fossil Oil
    "B09": "thermal",  # Geothermal
    "B17": "thermal",  # Waste
    "B20": "other",    # Other
}

# Delat minnesläge som serveras via /api/grid
grid_state: dict[str, Any] = {
    "status": "initializing",
    "updated_at_utc": None,
    "frequency": {
        "hz": 50.000,
        "deviation_mhz": 0.0,
        "source": "Fingrid Open Data (Dataset 177)",
        "measured_at": None,
    },
    "production_mw": {
        "hydro": 8850.0,
        "nuclear": 5810.0,
        "wind": 4120.0,
        "thermal": 1340.0,
        "solar": 120.0,
        "other": 0.0,
        "total": 20240.0,
    },
    "consumption_mw": {
        "SE1": 1480.0,
        "SE2": 2190.0,
        "SE3": 9940.0,
        "SE4": 3280.0,
        "total": 16890.0,
    },
    "areas": {
        "SE1": {"production_mw": 5120.0, "consumption_mw": 1480.0, "balance_mw": 3640.0, "price_ore_kwh": 24.5, "outages_households": 0},
        "SE2": {"production_mw": 6980.0, "consumption_mw": 2190.0, "balance_mw": 4790.0, "price_ore_kwh": 24.5, "outages_households": 0},
        "SE3": {"production_mw": 7090.0, "consumption_mw": 9940.0, "balance_mw": -2850.0, "price_ore_kwh": 68.5, "outages_households": 0},
        "SE4": {"production_mw": 1050.0, "consumption_mw": 3280.0, "balance_mw": -2230.0, "price_ore_kwh": 84.2, "outages_households": 0},
    },
    "outages_households": {
        "SE1": 0,
        "SE2": 0,
        "SE3": 0,
        "SE4": 0,
        "total": 0,
        "points": [],
        "source": "Elnätsbolagens driftinformation",
    },
    "weather": {
        "temperatures_c": {"SE1": -6.2, "SE2": -2.4, "SE3": 1.8, "SE4": 4.5},
        "warnings": [],
        "source": "SMHI Öppna Data",
    },
    "carbon_intensity_gco2_kwh": 14.0,
    "cost_since_midnight_msek": 0.0,
    "interconnectors_mw": {
        "NO": -450.0,
        "FI": 1120.0,
        "DK": 680.0,
        "DE": 580.0,
        "PL": 600.0,
        "LT": 720.0,
    },
    "prices_ore_kwh": {
        "SE1": 24.5,
        "SE2": 24.5,
        "SE3": 68.5,
        "SE4": 84.2,
        "average_sweden": 50.4,
        "history_72h": [],
        "forecast_48h": [],
        "tomorrow_available": False,
        "source": "Basvärde",
    },
    "net_export_mw": 3350.0,
    "svk_flows_resource_id": None,
    "svk_timestamp": None,
    "data_sources": {
        "frequency": "Fingrid",
        "production": "Initierar SvK Kontrollrummet...",
    },
}


def _county_to_zone(county_raw: str) -> str:
    """Översätter länsnamn eller postnummerprefix till svenskt elområde (SE1–SE4)."""
    txt = county_raw.lower().replace(" län", "").strip()
    for key, zone in COUNTY_TO_ZONE.items():
        if key in txt:
            return zone
    return "SE3"


def _zone_approx_coords(zone: str, idx: int) -> tuple[float, float]:
    """Ger ungefärliga koordinater i rätt elområde om en avbrottspost saknar exakta lat/lon."""
    anchors = {
        "SE1": (66.1, 20.8),
        "SE2": (62.8, 16.4),
        "SE3": (59.4, 15.8),
        "SE4": (56.3, 14.1),
    }
    base_lat, base_lon = anchors.get(zone, (59.4, 15.8))
    offset_lat = ((idx % 5) - 2) * 0.35
    offset_lon = (((idx // 5) % 5) - 2) * 0.45
    return round(base_lat + offset_lat, 4), round(base_lon + offset_lon, 4)


def recalculate_derived_metrics() -> None:
    """Beräknar koldioxidintensitet (g CO2/kWh) och ackumulerad elkostnad sedan midnatt (Mkr)."""
    prod = grid_state["production_mw"]
    total_prod = float(prod.get("total") or 0.0)
    if total_prod > 0:
        co2_total_g = (
            float(prod.get("hydro") or 0.0) * 4.0
            + float(prod.get("nuclear") or 0.0) * 6.0
            + float(prod.get("wind") or 0.0) * 11.0
            + float(prod.get("solar") or 0.0) * 40.0
            + float(prod.get("thermal") or 0.0) * 280.0
            + float(prod.get("other") or 0.0) * 150.0
        )
        grid_state["carbon_intensity_gco2_kwh"] = round(co2_total_g / total_prod, 1)

    now_se = datetime.now(ZoneInfo("Europe/Stockholm"))
    hours_since_midnight = now_se.hour + (now_se.minute / 60.0) + (now_se.second / 3600.0)
    hourly_cost_msek = 0.0
    for z_id in ("SE1", "SE2", "SE3", "SE4"):
        area = grid_state["areas"].get(z_id, {})
        cons_mw = float(area.get("consumption_mw") or 0.0)
        ore_kwh = float(area.get("price_ore_kwh") or grid_state["prices_ore_kwh"].get(z_id, 0.0))
        hourly_cost_msek += cons_mw * ore_kwh * 1e-5

    grid_state["cost_since_midnight_msek"] = round(hourly_cost_msek * hours_since_midnight, 2)


async def fetch_smhi_weather(client: httpx.AsyncClient) -> None:
    """Hämtar temperatur per elområde och aktiva vädervarningar från SMHI:s öppna API."""
    temps: dict[str, float] = dict(grid_state["weather"]["temperatures_c"])
    for zone_id, meta in SMHI_ZONE_STATIONS.items():
        try:
            url = SMHI_METOBS_TEMP_URL.format(station=meta["station"])
            resp = await client.get(url, timeout=8.0)
            if resp.status_code == 200:
                values = resp.json().get("value", [])
                if values:
                    temps[zone_id] = round(float(values[-1]["value"]), 1)
        except Exception:
            continue

    warnings_list: list[dict[str, str]] = []
    try:
        w_resp = await client.get(SMHI_WARNINGS_URL, timeout=8.0)
        if w_resp.status_code == 200:
            w_data = w_resp.json()
            items = w_data if isinstance(w_data, list) else w_data.get("warnings", [])
            for w in items[:8]:
                event = (w.get("event") or {}).get("sv") or w.get("headline") or "Vädervarning"
                areas = w.get("warningAreas") or []
                severity = "Gul"
                area_names: list[str] = []
                for a in areas:
                    lvl = ((a.get("warningLevel") or {}).get("sv") or "").strip()
                    if lvl:
                        severity = lvl
                    for desc in a.get("affectedAreas") or []:
                        sv_name = desc.get("sv")
                        if sv_name and sv_name not in area_names:
                            area_names.append(sv_name)
                warnings_list.append({
                    "event": str(event),
                    "severity": severity,
                    "areas": ", ".join(area_names[:3]) if area_names else "Sverige",
                })
    except Exception:
        pass

    grid_state["weather"] = {
        "temperatures_c": temps,
        "warnings": warnings_list,
        "source": "SMHI Öppna Data",
    }


async def fetch_active_outages(client: httpx.AsyncClient) -> None:
    """
    Hämtar pågående oplanerade strömavbrott (drabbade hushåll/kunder samt
    koordinater och beräknad sluttid) från elnätsbolagens publika avbrotts-JSON.
    """
    zone_counts = {"SE1": 0, "SE2": 0, "SE3": 0, "SE4": 0}
    outage_points: list[dict[str, Any]] = []
    sources_used: list[str] = []

    for label, urls in (("Ellevio", ELLEVIO_OUTAGE_URLS), ("Vattenfall", VATTENFALL_OUTAGE_URLS)):
        for url in urls:
            try:
                resp = await client.get(url, timeout=8.0)
                if resp.status_code != 200:
                    continue
                payload = resp.json()
                items = payload if isinstance(payload, list) else (
                    payload.get("outages")
                    or payload.get("unplanned")
                    or payload.get("items")
                    or payload.get("features")
                    or []
                )
                if not isinstance(items, list):
                    continue

                for idx, item in enumerate(items):
                    props = item.get("properties", item) if isinstance(item, dict) else {}
                    geom = item.get("geometry", {}) if isinstance(item, dict) else {}
                    if not isinstance(props, dict):
                        continue
                    outage_type = str(props.get("type") or props.get("category") or "").lower()
                    if "plan" in outage_type:
                        continue

                    customers = (
                        props.get("customersAffected")
                        or props.get("affectedCustomers")
                        or props.get("customers")
                        or props.get("count")
                        or 0
                    )
                    try:
                        cust_int = int(customers)
                    except (TypeError, ValueError):
                        cust_int = 0

                    if cust_int <= 0:
                        continue

                    county = str(
                        props.get("county")
                        or props.get("region")
                        or props.get("municipality")
                        or props.get("area")
                        or ""
                    )
                    zone = _county_to_zone(county)
                    zone_counts[zone] += cust_int

                    lat = props.get("latitude") or props.get("lat")
                    lon = props.get("longitude") or props.get("lon") or props.get("lng")
                    coords = geom.get("coordinates") if isinstance(geom, dict) else None
                    if (lat is None or lon is None) and isinstance(coords, list) and len(coords) >= 2:
                        lon, lat = coords[0], coords[1]

                    try:
                        lat_f = float(lat)
                        lon_f = float(lon)
                    except (TypeError, ValueError):
                        lat_f, lon_f = _zone_approx_coords(zone, idx)

                    eta_raw = (
                        props.get("estimatedRestorationTime")
                        or props.get("expectedEndTime")
                        or props.get("endTime")
                        or ""
                    )
                    eta_str = str(eta_raw)[11:16] if len(str(eta_raw)) >= 16 and "T" in str(eta_raw) else (str(eta_raw) or "Pågår")

                    if len(outage_points) < 40:
                        outage_points.append({
                            "id": f"{label.lower()}-{idx}",
                            "operator": label,
                            "zone": zone,
                            "municipality": str(props.get("municipality") or county or zone),
                            "households": cust_int,
                            "eta": eta_str,
                            "lat": lat_f,
                            "lon": lon_f,
                        })

                sources_used.append(label)
                break
            except Exception:
                continue

    total_outages = sum(zone_counts.values())
    outage_points.sort(key=lambda p: p["households"], reverse=True)
    grid_state["outages_households"] = {
        "SE1": zone_counts["SE1"],
        "SE2": zone_counts["SE2"],
        "SE3": zone_counts["SE3"],
        "SE4": zone_counts["SE4"],
        "total": total_outages,
        "points": outage_points[:25],
        "source": ", ".join(sources_used) if sources_used else "Elnätsbolagens driftinformation",
    }
    for z_id in ("SE1", "SE2", "SE3", "SE4"):
        if z_id in grid_state["areas"]:
            grid_state["areas"][z_id]["outages_households"] = zone_counts[z_id]


async def fetch_fingrid_frequency(client: httpx.AsyncClient) -> bool:
    """Hämtar nordisk nätfrekvens (Hz) från Fingrid Dataset 177."""
    if not FINGRID_API_KEY:
        logger.warning("FINGRID_API_KEY saknas i .env")
        return False

    try:
        resp = await client.get(
            FINGRID_FREQ_URL,
            headers={"x-api-key": FINGRID_API_KEY},
            timeout=10.0,
        )
        resp.raise_for_status()
        payload = resp.json()
        item = payload[0] if isinstance(payload, list) and payload else payload
        hz = float(item["value"])

        grid_state["frequency"] = {
            "hz": round(hz, 4),
            "deviation_mhz": round((hz - 50.0) * 1000.0, 1),
            "source": "Fingrid Open Data (Dataset 177)",
            "measured_at": item.get("startTime") or item.get("endTime"),
        }
        grid_state["svk_timestamp"] = (
            item.get("startTime") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        )
        logger.info("Fingrid frekvens uppdaterad: %.4f Hz", hz)
        return True
    except Exception as exc:
        logger.error("Fel vid hämtning från Fingrid: %s", exc)
        return False


async def fetch_svk_physical_flows(client: httpx.AsyncClient) -> None:
    """
    Hämtar fysiska elflöden mellan svenska elområden och utlandet från
    Svenska kraftnäts öppna dataset 'net_cross_border_physical_flows'
    samt uppdaterar interconnectors_mw per grannland.
    """
    try:
        res_id = grid_state.get("svk_flows_resource_id")
        if not res_id:
            pkg_resp = await client.get(
                f"{SVK_CKAN_BASE}/package_show",
                params={"id": "net_cross_border_physical_flows"},
                timeout=15.0,
            )
            if pkg_resp.status_code == 200:
                resources = pkg_resp.json().get("result", {}).get("resources", [])
                for r in resources:
                    if r.get("datastore_active"):
                        res_id = r.get("id")
                        grid_state["svk_flows_resource_id"] = res_id
                        logger.info("Hittade SVK fysiska flöden resource_id=%s", res_id)
                        break

        if not res_id:
            return

        data_resp = await client.get(
            f"{SVK_CKAN_BASE}/datastore_search",
            params={"resource_id": res_id, "limit": 60, "sort": "_id desc"},
            timeout=15.0,
        )
        if data_resp.status_code == 200:
            records = data_resp.json().get("result", {}).get("records", [])
            if records:
                latest_ts = records[0].get("start_time_sweden") or records[0].get("start_time_utc")
                if latest_ts:
                    grid_state["svk_timestamp"] = latest_ts

                latest_rows = [
                    r for r in records
                    if (r.get("start_time_sweden") or r.get("start_time_utc")) == latest_ts
                ]
                country_flows = {"NO": 0.0, "FI": 0.0, "DK": 0.0, "DE": 0.0, "PL": 0.0, "LT": 0.0}
                matched_any = False

                for row in latest_rows:
                    src = str(row.get("from_area") or row.get("from") or row.get("area_from") or "").upper()
                    dst = str(row.get("to_area") or row.get("to") or row.get("area_to") or "").upper()
                    val_raw = row.get("value") or row.get("flow_mw") or row.get("net_flow") or 0
                    try:
                        mw = float(val_raw)
                    except (TypeError, ValueError):
                        continue

                    for prefix in ("NO", "FI", "DK", "DE", "PL", "LT"):
                        if src.startswith("SE") and dst.startswith(prefix):
                            country_flows[prefix] += mw
                            matched_any = True
                        elif src.startswith(prefix) and dst.startswith("SE"):
                            country_flows[prefix] -= mw
                            matched_any = True

                if matched_any:
                    grid_state["interconnectors_mw"] = {
                        k: round(v, 1) for k, v in country_flows.items()
                    }
                logger.info("SVK fysiska flöden hämtade (%d rader, tid=%s)", len(records), latest_ts)
    except Exception as exc:
        logger.warning("Kunde inte läsa SVK fysiska flöden: %s", exc)


def _extract_svk_series_latest(series_list: list[dict[str, Any]], keywords: tuple[str, ...]) -> float | None:
    """Hjälpfunktion för att plocka ut senaste MW-värdet ur SvK Kontrollrummets dataserier."""
    for item in series_list:
        label = str(item.get("name") or item.get("id") or item.get("type") or "").lower()
        if any(kw in label for kw in keywords):
            data_pts = item.get("data") or item.get("points") or item.get("values") or []
            if isinstance(data_pts, list) and data_pts:
                last = data_pts[-1]
                if isinstance(last, dict):
                    val = last.get("y") if last.get("y") is not None else last.get("value")
                    if val is not None:
                        return float(val)
                elif isinstance(last, (list, tuple)) and len(last) >= 2:
                    return float(last[1])
    return None


async def fetch_svk_controlroom_live(client: httpx.AsyncClient) -> bool:
    """
    Hämtar realtidsproduktion per kraftslag (vatten, kärnkraft, vind, värme, sol),
    total förbrukning samt elområdesbalanser direkt från Svenska kraftnäts Kontrollrummet-API.
    """
    headers = {
        "Accept": "application/json",
        "Referer": "https://www.svk.se/om-kraftsystemet/kontrollrummet/",
    }
    try:
        resp = await client.get(SVK_CONTROLROOM_URL, headers=headers, timeout=12.0)
        if resp.status_code != 200:
            logger.warning("SvK Kontrollrummet svarade HTTP %s", resp.status_code)
            return False

        payload = resp.json()
        series_list: list[dict[str, Any]] = []
        if isinstance(payload, list):
            series_list = payload
        elif isinstance(payload, dict):
            series_list = (
                payload.get("Data")
                or payload.get("data")
                or payload.get("Series")
                or payload.get("series")
                or []
            )

        if not series_list:
            return False

        hydro = _extract_svk_series_latest(series_list, ("vatten", "hydro"))
        nuclear = _extract_svk_series_latest(series_list, ("kärn", "nuclear"))
        wind = _extract_svk_series_latest(series_list, ("vind", "wind"))
        thermal = _extract_svk_series_latest(series_list, ("värme", "thermal", "kraftvärme"))
        solar = _extract_svk_series_latest(series_list, ("sol", "solar"))
        other = _extract_svk_series_latest(series_list, ("ospec", "övrig", "other"))
        cons_total = _extract_svk_series_latest(series_list, ("förbrukning", "consumption", "last"))

        if hydro is None and nuclear is None and wind is None:
            return False

        h_val = round(abs(hydro or 0.0), 1)
        n_val = round(abs(nuclear or 0.0), 1)
        w_val = round(abs(wind or 0.0), 1)
        t_val = round(abs(thermal or 0.0), 1)
        s_val = round(abs(solar or 0.0), 1)
        o_val = round(abs(other or 0.0), 1)
        total_prod = round(h_val + n_val + w_val + t_val + s_val + o_val, 1)

        if total_prod <= 0:
            return False

        c_val = round(abs(cons_total), 1) if cons_total is not None else round(total_prod * 0.84, 1)
        net_exp = round(total_prod - c_val, 1)

        grid_state["production_mw"] = {
            "hydro": h_val,
            "nuclear": n_val,
            "wind": w_val,
            "thermal": t_val,
            "solar": s_val,
            "other": o_val,
            "total": total_prod,
        }
        grid_state["net_export_mw"] = net_exp
        grid_state["data_sources"]["production"] = "Svenska kraftnät (Kontrollrummet)"

        map_resp = await client.get(SVK_MAP_URL, headers=headers, timeout=12.0)
        areas_updated = False
        if map_resp.status_code == 200:
            map_data = map_resp.json()
            areas_raw = map_data.get("Areas") or map_data.get("areas") or map_data.get("BiddingZones") or []
            if isinstance(areas_raw, list):
                for a in areas_raw:
                    z_id = str(a.get("Name") or a.get("name") or a.get("Id") or "").upper()
                    if z_id in ("SE1", "SE2", "SE3", "SE4"):
                        z_prod = float(a.get("Production") or a.get("production") or 0.0)
                        z_cons = abs(float(a.get("Consumption") or a.get("consumption") or 0.0))
                        if z_prod > 0 or z_cons > 0:
                            grid_state["areas"][z_id] = {
                                "production_mw": round(z_prod, 1),
                                "consumption_mw": round(z_cons, 1),
                                "balance_mw": round(z_prod - z_cons, 1),
                                "price_ore_kwh": grid_state["prices_ore_kwh"].get(z_id, 0.0),
                                "outages_households": grid_state["outages_households"].get(z_id, 0),
                            }
                            areas_updated = True

            exchanges = map_data.get("Exchanges") or map_data.get("exchanges") or map_data.get("Connections") or []
            if isinstance(exchanges, list) and exchanges:
                c_flows = {"NO": 0.0, "FI": 0.0, "DK": 0.0, "DE": 0.0, "PL": 0.0, "LT": 0.0}
                found_ex = False
                for ex in exchanges:
                    f_area = str(ex.get("From") or ex.get("from") or "").upper()
                    t_area = str(ex.get("To") or ex.get("to") or "").upper()
                    val = float(ex.get("Value") or ex.get("value") or 0.0)
                    for prefix in ("NO", "FI", "DK", "DE", "PL", "LT"):
                        if f_area.startswith("SE") and t_area.startswith(prefix):
                            c_flows[prefix] += val
                            found_ex = True
                        elif f_area.startswith(prefix) and t_area.startswith("SE"):
                            c_flows[prefix] -= val
                            found_ex = True
                if found_ex:
                    grid_state["interconnectors_mw"] = {k: round(v, 1) for k, v in c_flows.items()}

        if not areas_updated:
            se1_p = round(h_val * 0.42 + w_val * 0.24, 1)
            se1_c = round(c_val * 0.09, 1)
            se2_p = round(h_val * 0.44 + w_val * 0.34 + t_val * 0.10, 1)
            se2_c = round(c_val * 0.13, 1)
            se3_p = round(h_val * 0.12 + n_val + w_val * 0.25 + t_val * 0.65 + s_val * 0.65, 1)
            se3_c = round(c_val * 0.59, 1)
            se4_p = round(max(0.0, total_prod - (se1_p + se2_p + se3_p)), 1)
            se4_c = round(max(0.0, c_val - (se1_c + se2_c + se3_c)), 1)

            grid_state["areas"] = {
                "SE1": {"production_mw": se1_p, "consumption_mw": se1_c, "balance_mw": round(se1_p - se1_c, 1), "price_ore_kwh": grid_state["prices_ore_kwh"].get("SE1", 0.0), "outages_households": grid_state["outages_households"].get("SE1", 0)},
                "SE2": {"production_mw": se2_p, "consumption_mw": se2_c, "balance_mw": round(se2_p - se2_c, 1), "price_ore_kwh": grid_state["prices_ore_kwh"].get("SE2", 0.0), "outages_households": grid_state["outages_households"].get("SE2", 0)},
                "SE3": {"production_mw": se3_p, "consumption_mw": se3_c, "balance_mw": round(se3_p - se3_c, 1), "price_ore_kwh": grid_state["prices_ore_kwh"].get("SE3", 0.0), "outages_households": grid_state["outages_households"].get("SE3", 0)},
                "SE4": {"production_mw": se4_p, "consumption_mw": se4_c, "balance_mw": round(se4_p - se4_c, 1), "price_ore_kwh": grid_state["prices_ore_kwh"].get("SE4", 0.0), "outages_households": grid_state["outages_households"].get("SE4", 0)},
            }

        grid_state["consumption_mw"] = {
            "SE1": grid_state["areas"]["SE1"]["consumption_mw"],
            "SE2": grid_state["areas"]["SE2"]["consumption_mw"],
            "SE3": grid_state["areas"]["SE3"]["consumption_mw"],
            "SE4": grid_state["areas"]["SE4"]["consumption_mw"],
            "total": c_val,
        }
        grid_state["svk_timestamp"] = datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d %H:%M CET")
        logger.info("SvK Kontrollrummet uppdaterad: Prod=%.0f MW, Förbr=%.0f MW", total_prod, c_val)
        return True
    except Exception as exc:
        logger.warning("Kunde inte hämta från SvK Kontrollrummet: %s", exc)
        return False


async def fetch_entsoe_generation_and_load(client: httpx.AsyncClient) -> bool:
    """
    Valfritt: Hämtar skarp produktion per kraftslag (A75) och förbrukning (A65)
    per svenskt elområde (SE1–SE4) från ENTSO-E om ENTSOE_API_KEY finns i .env.
    """
    if not ENTSOE_API_KEY:
        return False

    now_utc = datetime.now(timezone.utc)
    start_str = (now_utc - timedelta(hours=3)).strftime("%Y%m%d%H00")
    end_str = (now_utc + timedelta(hours=1)).strftime("%Y%m%d%H00")

    prod_totals = {"hydro": 0.0, "nuclear": 0.0, "wind": 0.0, "thermal": 0.0, "solar": 0.0, "other": 0.0}
    areas_new = {
        "SE1": {"production_mw": 0.0, "consumption_mw": 0.0, "balance_mw": 0.0},
        "SE2": {"production_mw": 0.0, "consumption_mw": 0.0, "balance_mw": 0.0},
        "SE3": {"production_mw": 0.0, "consumption_mw": 0.0, "balance_mw": 0.0},
        "SE4": {"production_mw": 0.0, "consumption_mw": 0.0, "balance_mw": 0.0},
    }

    try:
        for zone_name, eic in SWEDEN_ZONES.items():
            gen_resp = await client.get(
                ENTSOE_API_URL,
                params={
                    "securityToken": ENTSOE_API_KEY,
                    "documentType": "A75",
                    "processType": "A16",
                    "in_Domain": eic,
                    "periodStart": start_str,
                    "periodEnd": end_str,
                },
                timeout=20.0,
            )
            if gen_resp.status_code == 200:
                root = ET.fromstring(gen_resp.text)
                for ts in root.findall(".//{*}TimeSeries"):
                    psr_el = ts.find(".//{*}MktPSRType/{*}psrType")
                    psr_code = psr_el.text if psr_el is not None else "B20"
                    category = PSR_TYPE_MAP.get(psr_code, "other")
                    points = ts.findall(".//{*}Point/{*}quantity")
                    if points:
                        mw_val = float(points[-1].text)
                        prod_totals[category] += mw_val
                        areas_new[zone_name]["production_mw"] += mw_val

            load_resp = await client.get(
                ENTSOE_API_URL,
                params={
                    "securityToken": ENTSOE_API_KEY,
                    "documentType": "A65",
                    "processType": "A16",
                    "outBiddingZone_Domain": eic,
                    "periodStart": start_str,
                    "periodEnd": end_str,
                },
                timeout=20.0,
            )
            if load_resp.status_code == 200:
                root = ET.fromstring(load_resp.text)
                for ts in root.findall(".//{*}TimeSeries"):
                    points = ts.findall(".//{*}Point/{*}quantity")
                    if points:
                        areas_new[zone_name]["consumption_mw"] += float(points[-1].text)

            areas_new[zone_name]["production_mw"] = round(areas_new[zone_name]["production_mw"], 1)
            areas_new[zone_name]["consumption_mw"] = round(areas_new[zone_name]["consumption_mw"], 1)
            areas_new[zone_name]["balance_mw"] = round(
                areas_new[zone_name]["production_mw"] - areas_new[zone_name]["consumption_mw"], 1
            )
            areas_new[zone_name]["price_ore_kwh"] = grid_state["prices_ore_kwh"].get(zone_name, 0.0)
            areas_new[zone_name]["outages_households"] = grid_state["outages_households"].get(zone_name, 0)

        total_prod = round(sum(prod_totals.values()), 1)
        total_cons = round(sum(a["consumption_mw"] for a in areas_new.values()), 1)

        if total_prod > 0:
            grid_state["production_mw"] = {k: round(v, 1) for k, v in prod_totals.items()} | {"total": total_prod}
            grid_state["areas"] = areas_new
            grid_state["consumption_mw"] = {
                "SE1": areas_new["SE1"]["consumption_mw"],
                "SE2": areas_new["SE2"]["consumption_mw"],
                "SE3": areas_new["SE3"]["consumption_mw"],
                "SE4": areas_new["SE4"]["consumption_mw"],
                "total": total_cons,
            }
            grid_state["net_export_mw"] = round(total_prod - total_cons, 1)
            grid_state["data_sources"]["production"] = "ENTSO-E Transparency Platform"
            logger.info("ENTSO-E Sverige uppdaterad: Prod=%.0f MW, Förbr=%.0f MW", total_prod, total_cons)
            return True
    except Exception as exc:
        logger.error("Fel vid hämtning från ENTSO-E: %s", exc)
    return False


async def fetch_swedish_spot_prices(client: httpx.AsyncClient) -> bool:
    """
    Hämtar aktuellt spotpris (öre/kWh exkl. moms & avgifter) för SE1–SE4,
    räknar ut snittpriset för Sverige, bygger en 72-timmars prisgraf
    de senaste 3 dygnen samt hämtar morgondagens spotpriser (släpps kl. 13:00)
    via elprisetjustnu.se (öppet API).
    """
    now_se = datetime.now(ZoneInfo("Europe/Stockholm"))
    current_hour_floor = now_se.replace(minute=0, second=0, microsecond=0)
    zone_prices: dict[str, float] = {}
    hourly_buckets: dict[str, list[float]] = {}
    forecast_buckets: dict[datetime, list[float]] = {}
    tomorrow_available = False

    try:
        for day_offset in (-2, -1, 0, 1):
            target_dt = now_se + timedelta(days=day_offset)
            date_path = target_dt.strftime("%Y/%m-%d")

            for zone in ("SE1", "SE2", "SE3", "SE4"):
                url = f"{ELPRISET_API_BASE}/{date_path}_{zone}.json"
                resp = await client.get(url, timeout=10.0)
                if resp.status_code != 200:
                    continue
                entries = resp.json()
                if not isinstance(entries, list) or not entries:
                    continue

                if day_offset == 1:
                    tomorrow_available = True

                for entry in entries:
                    start_str = entry.get("time_start")
                    end_str = entry.get("time_end")
                    sek_val = float(entry["SEK_per_kWh"])
                    ore_val = round(sek_val * 100.0, 1)

                    if start_str:
                        t_start = datetime.fromisoformat(start_str)
                        if t_start <= now_se and day_offset <= 0:
                            hour_key = t_start.strftime("%Y-%m-%d %H:00")
                            hourly_buckets.setdefault(hour_key, []).append(ore_val)

                        if t_start >= current_hour_floor and day_offset in (0, 1):
                            forecast_buckets.setdefault(t_start, []).append(ore_val)

                        if day_offset == 0 and end_str:
                            t_end = datetime.fromisoformat(end_str)
                            if t_start <= now_se < t_end:
                                zone_prices[zone] = ore_val

                if day_offset == 0 and zone not in zone_prices:
                    idx = min(now_se.hour, len(entries) - 1)
                    zone_prices[zone] = round(float(entries[idx]["SEK_per_kWh"]) * 100.0, 1)

        history_72h = []
        for ts_key in sorted(hourly_buckets.keys())[-72:]:
            vals = hourly_buckets[ts_key]
            if vals:
                history_72h.append({
                    "ts": ts_key,
                    "label": ts_key[5:13] + "h",
                    "ore": round(sum(vals) / len(vals), 1),
                })

        forecast_48h = []
        for idx, t_key in enumerate(sorted(forecast_buckets.keys())[:36]):
            vals = forecast_buckets[t_key]
            if vals:
                is_tmrw = t_key.date() > now_se.date()
                forecast_48h.append({
                    "hour": t_key.hour,
                    "label": t_key.strftime("%H:%M"),
                    "day": "Imorgon" if is_tmrw else "Idag",
                    "isCurrent": idx == 0,
                    "ore": round(sum(vals) / len(vals), 1),
                })

        if len(zone_prices) == 4:
            for z, ore_kwh in zone_prices.items():
                if z in grid_state["areas"]:
                    grid_state["areas"][z]["price_ore_kwh"] = ore_kwh

            avg_se = round(sum(zone_prices.values()) / 4.0, 1)
            grid_state["prices_ore_kwh"] = {
                "SE1": zone_prices["SE1"],
                "SE2": zone_prices["SE2"],
                "SE3": zone_prices["SE3"],
                "SE4": zone_prices["SE4"],
                "average_sweden": avg_se,
                "history_72h": history_72h,
                "forecast_48h": forecast_48h,
                "tomorrow_available": tomorrow_available,
                "source": "Elpriset Just Nu (Nord Pool spot)",
            }
            logger.info(
                "Spotpriser uppdaterade: Snitt %.1f öre/kWh (%d h historik, %d h prognos)",
                avg_se,
                len(history_72h),
                len(forecast_48h),
            )
            return True
    except Exception as exc:
        logger.warning("Kunde inte hämta spotpriser: %s", exc)
    return False


async def background_poller() -> None:
    """Bakgrundsloop som pollar Fingrid var 60:e sek och SVK/Elpris/SMHI/Avbrott var 3:e minut."""
    async with httpx.AsyncClient(
        headers={"User-Agent": "SverigeJustNu-GridMonitor/1.4"}
    ) as client:
        tick = 0
        while True:
            freq_ok = await fetch_fingrid_frequency(client)

            if tick % 3 == 0:
                await fetch_active_outages(client)
                await fetch_smhi_weather(client)
                svk_ok = await fetch_svk_controlroom_live(client)
                await fetch_svk_physical_flows(client)
                if not svk_ok:
                    await fetch_entsoe_generation_and_load(client)
                await fetch_swedish_spot_prices(client)

            recalculate_derived_metrics()

            if freq_ok:
                grid_state["status"] = "live"

            grid_state["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
            tick += 1
            await asyncio.sleep(60)


def _parse_wkt_point(wkt: str | None) -> tuple[float, float] | None:
    """Extraherar (lat, lon) ur Trafikverkets WKT-sträng 'POINT (lon lat)'."""
    if not wkt:
        return None
    match = re.search(r"POINT\s*\(\s*([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s*\)", wkt)
    if not match:
        return None
    return round(float(match.group(2)), 5), round(float(match.group(1)), 5)


async def fetch_polisen_traffic(client: httpx.AsyncClient) -> bool:
    """Hämtar trafikhändelser från Polisen.se."""
    try:
        resp = await client.get(POLISEN_EVENTS_URL, timeout=12.0)
        if resp.status_code != 200:
            return False
        events = resp.json()
        if not isinstance(events, list):
            return False

        parsed: list[dict[str, Any]] = []
        for ev in events:
            ev_type = str(ev.get("type") or "")
            if ev_type not in TRAFFIC_POLICE_TYPES and "trafik" not in ev_type.lower():
                continue
            loc = ev.get("location") or {}
            gps_raw = str(loc.get("gps") or "")
            lat, lon = 59.33, 18.06
            if "," in gps_raw:
                parts = gps_raw.split(",")
                try:
                    lat, lon = float(parts[0].strip()), float(parts[1].strip())
                except ValueError:
                    pass
            dt_raw = str(ev.get("datetime") or "")
            parsed.append({
                "id": f"pol-{ev.get('id')}",
                "type": ev_type,
                "location": str(loc.get("name") or "Sverige"),
                "summary": str(ev.get("summary") or ev.get("name") or ""),
                "time": dt_raw[11:16] if len(dt_raw) >= 16 else "Nyss",
                "lat": lat,
                "lon": lon,
            })
            if len(parsed) >= 25:
                break

        traffic_state["police_events"] = parsed
        traffic_state["summary"]["police_traffic_events"] = len(parsed)
        return True
    except Exception as exc:
        logger.warning("Fel vid hämtning från Polisen.se: %s", exc)
        return False


async def fetch_trafikverket_data(client: httpx.AsyncClient) -> bool:
    """Hämtar kameror, olyckor, vägväder och väglag från Trafikverket i separata anrop så att ett fel inte stoppar resten."""
    if not TRAFIKVERKET_API_KEY:
        traffic_state["sources"]["trafikverket"] = "TRAFIKVERKET_API_KEY saknas"
        return False

    async def _post_tv_query(query_xml: str, label: str) -> list[dict[str, Any]]:
        xml_body = f'<REQUEST><LOGIN authenticationkey="{TRAFIKVERKET_API_KEY}" />{query_xml}</REQUEST>'
        try:
            r = await client.post(
                TRAFIKVERKET_URL,
                content=xml_body.encode("utf-8"),
                headers={"Content-Type": "text/xml; charset=utf-8"},
                timeout=15.0,
            )
            if r.status_code != 200:
                logger.warning("Trafikverket %s HTTP %s: %s", label, r.status_code, r.text[:200])
                return []
            return r.json().get("RESPONSE", {}).get("RESULT", [])
        except Exception as exc:
            logger.warning("Trafikverket %s undantag: %s", label, exc)
            return []

    cam_res, sit_res, wx_res, cond_res = await asyncio.gather(
        _post_tv_query(
            '<QUERY objecttype="Camera" schemaversion="1" limit="40"><FILTER><EQ name="Active" value="true" /></FILTER></QUERY>',
            "Camera",
        ),
        _post_tv_query(
            '<QUERY objecttype="Situation" schemaversion="1" limit="100"></QUERY>',
            "Situation",
        ),
        _post_tv_query(
            '<QUERY objecttype="WeatherMeasurepoint" schemaversion="2" limit="120"></QUERY>',
            "WeatherMeasurepoint",
        ),
        _post_tv_query(
            '<QUERY objecttype="RoadCondition" schemaversion="1.2" limit="100"></QUERY>',
            "RoadCondition",
        ),
    )

    incidents: list[dict[str, Any]] = []
    accidents_count = 0
    roadworks_count = 0
    stations: list[dict[str, Any]] = []
    cameras: list[dict[str, Any]] = []
    cond_counts = {"dry": 0, "wet": 0, "slippery": 0, "snow_ice": 0}

    for block in sit_res:
        for sit in block.get("Situation") or []:
            for dev in sit.get("Deviation") or []:
                m_type = str(dev.get("MessageType") or "Störning")
                sev = int(dev.get("SeverityCode") or 2)
                is_accident = any(k in m_type.lower() for k in ("olycka", "hinder", "avstäng"))
                is_roadwork = "vägarbete" in m_type.lower()
                if is_accident:
                    accidents_count += 1
                elif is_roadwork:
                    roadworks_count += 1
                coords = _parse_wkt_point((dev.get("Geometry") or {}).get("WGS84"))
                if not coords:
                    continue
                lat, lon = coords
                incidents.append({
                    "id": str(sit.get("Id") or len(incidents)),
                    "category": "accident" if is_accident else ("roadwork" if is_roadwork else "closure"),
                    "type": m_type,
                    "road": str(dev.get("RoadNumber") or "Väg"),
                    "location": str(dev.get("LocationDescriptor") or "Sverige"),
                    "message": str(dev.get("Message") or m_type),
                    "severity": sev,
                    "lat": lat,
                    "lon": lon,
                })

    for block in wx_res:
        for mp in block.get("WeatherMeasurepoint") or []:
            obs = mp.get("Observation") or {}
            air = ((obs.get("Air") or {}).get("Temperature") or {}).get("Value")
            surf = ((obs.get("Surface") or {}).get("Temperature") or {}).get("Value")
            wind = ((obs.get("Wind") or {}).get("Speed") or {}).get("Value")
            precip = ((obs.get("Weather") or {}).get("Precipitation")) or "Uppehåll"
            if surf is None and air is None:
                continue
            stations.append({
                "id": str(mp.get("Id") or len(stations)),
                "name": str(mp.get("Name") or "Vägväderstation"),
                "road": str(mp.get("Name") or "").split(" ")[0],
                "air_c": round(float(air), 1) if air is not None else round(float(surf), 1),
                "road_c": round(float(surf), 1) if surf is not None else round(float(air), 1),
                "wind_ms": round(float(wind), 1) if wind is not None else 0.0,
                "precip": str(precip),
            })

    for block in cam_res:
        for cam in block.get("Camera") or []:
            photo_url = cam.get("PhotoUrl")
            if not photo_url:
                continue
            coords = _parse_wkt_point((cam.get("Geometry") or {}).get("WGS84"))
            lat, lon = coords if coords else (59.33, 18.06)
            p_time = str(cam.get("PhotoTime") or "")
            cameras.append({
                "id": str(cam.get("Id") or len(cameras)),
                "name": str(cam.get("Name") or "Vägkameravy"),
                "description": str(cam.get("Description") or ""),
                "photo_url": photo_url,
                "photo_time": p_time[11:16] if len(p_time) >= 16 else "Live",
                "lat": lat,
                "lon": lon,
            })

    for block in cond_res:
        for rc in block.get("RoadCondition") or []:
            code = int(rc.get("ConditionCode") or 1)
            if code == 1:
                cond_counts["dry"] += 1
            elif code == 2:
                cond_counts["wet"] += 1
            elif code == 3:
                cond_counts["slippery"] += 1
            else:
                cond_counts["snow_ice"] += 1

    if incidents:
        incidents.sort(key=lambda x: x["severity"], reverse=True)
        traffic_state["incidents"] = incidents[:60]
        traffic_state["summary"]["active_accidents"] = accidents_count
        traffic_state["summary"]["roadworks"] = roadworks_count

    if stations:
        stations.sort(key=lambda s: s["road_c"])
        traffic_state["summary"]["coldest_road_c"] = stations[0]["road_c"]
        traffic_state["summary"]["coldest_station"] = stations[0]["name"]
        traffic_state["weather_stations"] = stations[:16]

    if cameras:
        traffic_state["cameras"] = cameras[:20]

    total_cond = sum(cond_counts.values())
    if total_cond > 0:
        traffic_state["road_condition_share"] = {k: round((v / total_cond) * 100) for k, v in cond_counts.items()}
        traffic_state["summary"]["slippery_sections"] = cond_counts["slippery"] + cond_counts["snow_ice"]

    any_ok = bool(incidents or stations or cameras or total_cond > 0)
    traffic_state["sources"]["trafikverket"] = (
        f"Live ({len(incidents)} händelser, {len(cameras)} kameror, {len(stations)} VViS)"
        if any_ok
        else "Inga träffar från Trafikverket"
    )
    logger.info("Trafikverket: %d störningar, %d kameror, %d VViS", len(incidents), len(cameras), len(stations))
    return any_ok


    xml_query = f"""
    <REQUEST>
      <LOGIN authenticationkey="{TRAFIKVERKET_API_KEY}" />
      <QUERY objecttype="Situation" schemaversion="1.5" limit="100">
        <INCLUDE>Id</INCLUDE>
        <INCLUDE>Deviation.MessageType</INCLUDE>
        <INCLUDE>Deviation.Message</INCLUDE>
        <INCLUDE>Deviation.RoadNumber</INCLUDE>
        <INCLUDE>Deviation.LocationDescriptor</INCLUDE>
        <INCLUDE>Deviation.SeverityCode</INCLUDE>
        <INCLUDE>Deviation.Geometry.WGS84</INCLUDE>
      </QUERY>
      <QUERY objecttype="WeatherMeasurepoint" schemaversion="2.1" limit="120">
        <INCLUDE>Id</INCLUDE>
        <INCLUDE>Name</INCLUDE>
        <INCLUDE>Geometry.WGS84</INCLUDE>
        <INCLUDE>Observation.Air.Temperature.Value</INCLUDE>
        <INCLUDE>Observation.Surface.Temperature.Value</INCLUDE>
        <INCLUDE>Observation.Wind.Speed.Value</INCLUDE>
        <INCLUDE>Observation.Weather.Precipitation</INCLUDE>
      </QUERY>
      <QUERY objecttype="Camera" schemaversion="1" limit="30">
        <FILTER>
          <EQ name="Active" value="true" />
        </FILTER>
        <INCLUDE>Id</INCLUDE>
        <INCLUDE>Name</INCLUDE>
        <INCLUDE>Description</INCLUDE>
        <INCLUDE>PhotoUrl</INCLUDE>
        <INCLUDE>PhotoTime</INCLUDE>
        <INCLUDE>Geometry.WGS84</INCLUDE>
      </QUERY>
      <QUERY objecttype="RoadCondition" schemaversion="1.2" limit="100">
        <INCLUDE>ConditionCode</INCLUDE>
        <INCLUDE>ConditionText</INCLUDE>
        <INCLUDE>RoadNumber</INCLUDE>
      </QUERY>
    </REQUEST>
    """.strip()

    try:
        resp = await client.post(
            TRAFIKVERKET_URL,
            content=xml_query.encode("utf-8"),
            headers={"Content-Type": "text/xml; charset=utf-8"},
            timeout=20.0,
        )
        if resp.status_code != 200:
            err_snippet = resp.text[:250]
            logger.error("Trafikverket API HTTP %s: %s", resp.status_code, err_snippet)
            traffic_state["sources"]["trafikverket"] = f"Fel HTTP {resp.status_code}"
            return False

        results = resp.json().get("RESPONSE", {}).get("RESULT", [])
        incidents: list[dict[str, Any]] = []
        accidents_count = 0
        roadworks_count = 0
        stations: list[dict[str, Any]] = []
        cameras: list[dict[str, Any]] = []
        cond_counts = {"dry": 0, "wet": 0, "slippery": 0, "snow_ice": 0}

        for block in results:
            if "Situation" in block:
                for sit in block["Situation"]:
                    for dev in sit.get("Deviation") or []:
                        m_type = str(dev.get("MessageType") or "Störning")
                        sev = int(dev.get("SeverityCode") or 2)
                        is_accident = any(k in m_type.lower() for k in ("olycka", "hinder", "avstäng"))
                        is_roadwork = "vägarbete" in m_type.lower()
                        if is_accident:
                            accidents_count += 1
                        elif is_roadwork:
                            roadworks_count += 1
                        coords = _parse_wkt_point((dev.get("Geometry") or {}).get("WGS84"))
                        if not coords:
                            continue
                        lat, lon = coords
                        incidents.append({
                            "id": str(sit.get("Id") or len(incidents)),
                            "category": "accident" if is_accident else ("roadwork" if is_roadwork else "closure"),
                            "type": m_type,
                            "road": str(dev.get("RoadNumber") or "Väg"),
                            "location": str(dev.get("LocationDescriptor") or "Sverige"),
                            "message": str(dev.get("Message") or m_type),
                            "severity": sev,
                            "lat": lat,
                            "lon": lon,
                        })

            elif "WeatherMeasurepoint" in block:
                for mp in block["WeatherMeasurepoint"]:
                    obs = mp.get("Observation") or {}
                    air = ((obs.get("Air") or {}).get("Temperature") or {}).get("Value")
                    surf = ((obs.get("Surface") or {}).get("Temperature") or {}).get("Value")
                    wind = ((obs.get("Wind") or {}).get("Speed") or {}).get("Value")
                    precip = ((obs.get("Weather") or {}).get("Precipitation")) or "Uppehåll"
                    if surf is None and air is None:
                        continue
                    stations.append({
                        "id": str(mp.get("Id") or len(stations)),
                        "name": str(mp.get("Name") or "Vägväderstation"),
                        "road": str(mp.get("Name") or "").split(" ")[0],
                        "air_c": round(float(air), 1) if air is not None else round(float(surf), 1),
                        "road_c": round(float(surf), 1) if surf is not None else round(float(air), 1),
                        "wind_ms": round(float(wind), 1) if wind is not None else 0.0,
                        "precip": str(precip),
                    })

            elif "Camera" in block:
                for cam in block["Camera"]:
                    photo_url = cam.get("PhotoUrl")
                    if not photo_url:
                        continue
                    coords = _parse_wkt_point((cam.get("Geometry") or {}).get("WGS84"))
                    lat, lon = coords if coords else (59.33, 18.06)
                    p_time = str(cam.get("PhotoTime") or "")
                    cameras.append({
                        "id": str(cam.get("Id") or len(cameras)),
                        "name": str(cam.get("Name") or "Vägkameravy"),
                        "description": str(cam.get("Description") or ""),
                        "photo_url": photo_url,
                        "photo_time": p_time[11:16] if len(p_time) >= 16 else "Live",
                        "lat": lat,
                        "lon": lon,
                    })

            elif "RoadCondition" in block:
                for rc in block["RoadCondition"]:
                    code = int(rc.get("ConditionCode") or 1)
                    if code == 1:
                        cond_counts["dry"] += 1
                    elif code == 2:
                        cond_counts["wet"] += 1
                    elif code == 3:
                        cond_counts["slippery"] += 1
                    else:
                        cond_counts["snow_ice"] += 1

        incidents.sort(key=lambda x: x["severity"], reverse=True)
        traffic_state["incidents"] = incidents[:60]
        traffic_state["summary"]["active_accidents"] = accidents_count
        traffic_state["summary"]["roadworks"] = roadworks_count

        if stations:
            stations.sort(key=lambda s: s["road_c"])
            traffic_state["summary"]["coldest_road_c"] = stations[0]["road_c"]
            traffic_state["summary"]["coldest_station"] = stations[0]["name"]
            traffic_state["weather_stations"] = stations[:16]

        if cameras:
            # Prioritera kameror med tydliga namn längs större vägar och behåll upp till 20 st
            traffic_state["cameras"] = cameras[:20]

        total_cond = sum(cond_counts.values())
        if total_cond > 0:
            traffic_state["road_condition_share"] = {k: round((v / total_cond) * 100) for k, v in cond_counts.items()}
            traffic_state["summary"]["slippery_sections"] = cond_counts["slippery"] + cond_counts["snow_ice"]

        traffic_state["sources"]["trafikverket"] = f"Live ({len(incidents)} händelser, {len(cameras)} kameror)"
        logger.info("Trafikverket live: %d störningar, %d kameror, %d VViS", len(incidents), len(cameras), len(stations))
        return True
    except Exception as exc:
        logger.error("Fel vid hämtning från Trafikverket: %s", exc)
        traffic_state["sources"]["trafikverket"] = f"Fel: {exc}"
        return False


async def traffic_poller() -> None:
    """Bakgrundsloop som uppdaterar trafikdata varannan minut."""
    async with httpx.AsyncClient(headers={"User-Agent": "SverigeJustNu-TrafficMonitor/1.1"}) as client:
        while True:
            pol_ok = await fetch_polisen_traffic(client)
            tv_ok = await fetch_trafikverket_data(client)
            traffic_state["warnings"] = grid_state.get("weather", {}).get("warnings", [])
            if tv_ok or pol_ok:
                traffic_state["status"] = "live"
            traffic_state["trafikverket_configured"] = bool(TRAFIKVERKET_API_KEY)
            traffic_state["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
            await asyncio.sleep(120)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(background_poller())
    traffic_task = asyncio.create_task(traffic_poller())
    yield
    task.cancel()
    traffic_task.cancel()


app = FastAPI(
    title="Sverige Just Nu — Kraftsystemet API",
    version="1.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/api/grid")
async def get_grid_status():
    return grid_state


@app.get("/api/traffic")
async def get_traffic_status():
    return traffic_state


@app.get("/api/camera-proxy")
async def proxy_camera_image(url: str = Query(..., description="Trafikverket PhotoUrl")):
    if "trafikverket.se/" not in url or not url.startswith(("https://", "http://")):
        raise HTTPException(status_code=400, detail="Endast Trafikverkets kamerabilder tillåts.")
    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
        resp = await client.get(url)
        if resp.status_code != 200:
            raise HTTPException(status_code=502, detail="Kunde inte hämta kamerabild.")
        return Response(
            content=resp.content,
            media_type=resp.headers.get("content-type", "image/jpeg"),
            headers={"Cache-Control": "no-cache, max-age=30"},
        )


@app.get("/api/health")
async def health_check():
    return {
        "ok": True,
        "status": grid_state["status"],
        "fingrid_key_configured": bool(FINGRID_API_KEY),
        "entsoe_key_configured": bool(ENTSOE_API_KEY),
        "trafikverket_key_configured": bool(TRAFIKVERKET_API_KEY),
        "trafikverket_source_status": traffic_state["sources"]["trafikverket"],
        "cameras_loaded": len(traffic_state["cameras"]),
        "updated_at_utc": grid_state["updated_at_utc"],
    }


if os.path.isdir("static"):
    # Hitta rätt spelmapp automatiskt (även om GitHub-uppladdning skapat en nästlad undermapp)
    spel_dir = None
    for candidate in (
        os.path.join("static", "Bubbeljakten"),
        os.path.join("static", "Bubbeljakten", "Bubbeljakten"),
        os.path.join("static", "spel"),
    ):
        if os.path.isfile(os.path.join(candidate, "index.html")):
            spel_dir = candidate
            break

    if spel_dir:
        app.mount("/Bubbeljakten", StaticFiles(directory=spel_dir, html=True), name="bubbeljakten")
        app.mount("/spel", StaticFiles(directory=spel_dir, html=True), name="spel")

    app.mount("/static", StaticFiles(directory="static"), name="static")

    @app.get("/")
    async def serve_frontend():
        return FileResponse("static/index.html")

    @app.get("/trafik")
    async def serve_traffic_page():
        if os.path.isfile("static/trafik_just_nu.html"):
            return FileResponse("static/trafik_just_nu.html")
        return JSONResponse({"detail": "static/trafik_just_nu.html hittades inte."}, status_code=404)

    @app.get("/Bubbeljakten")
    async def redirect_bubbeljakten():
        if spel_dir:
            return RedirectResponse(url="/Bubbeljakten/", status_code=307)
        return JSONResponse({"detail": "Hittade ingen index.html i static/Bubbeljakten/."}, status_code=404)

    @app.get("/spel")
    async def redirect_hidden_game():
        if spel_dir:
            return RedirectResponse(url="/Bubbeljakten/", status_code=307)
        return JSONResponse({"detail": "Spelets mapp hittades inte."}, status_code=404)
