import asyncio
import logging
import os
import xml.etree.ElementTree as ET
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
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

# Endpoints
FINGRID_FREQ_URL = "https://data.fingrid.fi/api/datasets/177/data/latest"
SVK_CKAN_BASE = "https://data.svk.se/sv/api/3/action"
ENTSOE_API_URL = "https://web-api.tp.entsoe.eu/api"
ELPRISET_API_BASE = "https://www.elprisetjustnu.se/api/v1/prices"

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
        "SE1": {"production_mw": 5120.0, "consumption_mw": 1480.0, "balance_mw": 3640.0, "price_ore_kwh": 24.5},
        "SE2": {"production_mw": 6980.0, "consumption_mw": 2190.0, "balance_mw": 4790.0, "price_ore_kwh": 24.5},
        "SE3": {"production_mw": 7090.0, "consumption_mw": 9940.0, "balance_mw": -2850.0, "price_ore_kwh": 68.5},
        "SE4": {"production_mw": 1050.0, "consumption_mw": 3280.0, "balance_mw": -2230.0, "price_ore_kwh": 84.2},
    },
    "prices_ore_kwh": {
        "SE1": 24.5,
        "SE2": 24.5,
        "SE3": 68.5,
        "SE4": 84.2,
        "average_sweden": 50.4,
        "source": "Basvärde",
    },
    "net_export_mw": 3350.0,
    "svk_flows_resource_id": None,
    "svk_timestamp": None,
    "data_sources": {
        "frequency": "Fingrid",
        "production": "Basprofil (lägg in ENTSOE_API_KEY för 15-min utfall)",
    },
}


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
    Svenska kraftnäts öppna dataset 'net_cross_border_physical_flows'.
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
            params={"resource_id": res_id, "limit": 30, "sort": "_id desc"},
            timeout=15.0,
        )
        if data_resp.status_code == 200:
            records = data_resp.json().get("result", {}).get("records", [])
            if records:
                latest_ts = records[0].get("start_time_sweden") or records[0].get("start_time_utc")
                if latest_ts:
                    grid_state["svk_timestamp"] = latest_ts
                logger.info("SVK fysiska flöden hämtade (%d rader, tid=%s)", len(records), latest_ts)
    except Exception as exc:
        logger.warning("Kunde inte läsa SVK fysiska flöden: %s", exc)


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
            # 1. Actual Generation per Production Type (A75)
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

            # 2. Actual Total Load (A65)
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
    Hämtar aktuellt spotpris (öre/kWh exkl. moms & avgifter) för SE1–SE4
    och räknar ut snittpriset för Sverige via elprisetjustnu.se (öppet API).
    """
    now_se = datetime.now(ZoneInfo("Europe/Stockholm"))
    date_path = now_se.strftime("%Y/%m-%d")
    zone_prices: dict[str, float] = {}

    try:
        for zone in ("SE1", "SE2", "SE3", "SE4"):
            url = f"{ELPRISET_API_BASE}/{date_path}_{zone}.json"
            resp = await client.get(url, timeout=10.0)
            if resp.status_code != 200:
                continue
            entries = resp.json()
            if not isinstance(entries, list) or not entries:
                continue

            # Hitta den timme eller kvart som matchar nuvarande svensk tid
            current_sek = None
            for entry in entries:
                start_str = entry.get("time_start")
                end_str = entry.get("time_end")
                if start_str and end_str:
                    t_start = datetime.fromisoformat(start_str)
                    t_end = datetime.fromisoformat(end_str)
                    if t_start <= now_se < t_end:
                        current_sek = float(entry["SEK_per_kWh"])
                        break

            # Fallback till matchande timme om exakt intervall inte träffades
            if current_sek is None:
                idx = min(now_se.hour, len(entries) - 1)
                current_sek = float(entries[idx]["SEK_per_kWh"])

            ore_kwh = round(current_sek * 100.0, 1)
            zone_prices[zone] = ore_kwh
            if zone in grid_state["areas"]:
                grid_state["areas"][zone]["price_ore_kwh"] = ore_kwh

        if len(zone_prices) == 4:
            avg_se = round(sum(zone_prices.values()) / 4.0, 1)
            grid_state["prices_ore_kwh"] = {
                "SE1": zone_prices["SE1"],
                "SE2": zone_prices["SE2"],
                "SE3": zone_prices["SE3"],
                "SE4": zone_prices["SE4"],
                "average_sweden": avg_se,
                "source": "Elpriset Just Nu (Nord Pool spot)",
            }
            logger.info(
                "Spotpriser uppdaterade: Snitt %.1f öre/kWh (SE1: %.1f, SE2: %.1f, SE3: %.1f, SE4: %.1f)",
                avg_se,
                zone_prices["SE1"],
                zone_prices["SE2"],
                zone_prices["SE3"],
                zone_prices["SE4"],
            )
            return True
    except Exception as exc:
        logger.warning("Kunde inte hämta spotpriser: %s", exc)
    return False


async def background_poller() -> None:
    """Bakgrundsloop som pollar Fingrid var 30:e sek och SVK/ENTSO-E/Elpris var 5:e minut."""
    async with httpx.AsyncClient(
        headers={"User-Agent": "SverigeJustNu-GridMonitor/1.0"}
    ) as client:
        tick = 0
        while True:
            freq_ok = await fetch_fingrid_frequency(client)

            if tick % 10 == 0:
                await fetch_svk_physical_flows(client)
                await fetch_entsoe_generation_and_load(client)
                await fetch_swedish_spot_prices(client)

            # Så fort Fingrid svarar är systemet redo i live-läge
            if freq_ok:
                grid_state["status"] = "live"

            grid_state["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
            tick += 1
            await asyncio.sleep(30)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(background_poller())
    yield
    task.cancel()


app = FastAPI(
    title="Sverige Just Nu — Kraftsystemet API",
    version="1.1.0",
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


@app.get("/api/health")
async def health_check():
    return {
        "ok": True,
        "status": grid_state["status"],
        "fingrid_key_configured": bool(FINGRID_API_KEY),
        "entsoe_key_configured": bool(ENTSOE_API_KEY),
        "updated_at_utc": grid_state["updated_at_utc"],
    }


if os.path.isdir("static"):
    app.mount("/static", StaticFiles(directory="static"), name="static")

    @app.get("/")
    async def serve_frontend():
        return FileResponse("static/index.html")