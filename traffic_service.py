import asyncio
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("sv-traffic-service")

TRAFIKVERKET_API_KEY = os.getenv("TRAFIKVERKET_API_KEY", "").strip()

TRAFIKVERKET_URL = "https://api.trafikinfo.trafikverket.se/v2/data.json"
POLISEN_EVENTS_URL = "https://polisen.se/api/events"
SMHI_WARNINGS_URL = "https://opendata-download-warnings.smhi.se/ibww/api/version/1/warning.json"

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
    "road_condition_share": {
        "dry": 54,
        "wet": 26,
        "slippery": 13,
        "snow_ice": 7,
    },
    "corridors": {
        "E4_N": {"name": "E4 Norr (Gävle – Haparanda)", "condition": "slippery", "speed_kmh": 82, "temp_c": -6.5},
        "E4_S": {"name": "E4 Söder (Helsingborg – Gävle)", "condition": "wet", "speed_kmh": 88, "temp_c": 1.2},
        "E6": {"name": "E6 Västkusten (Trelleborg – Svinesund)", "condition": "wet", "speed_kmh": 86, "temp_c": 2.4},
        "E18": {"name": "E18 (Norge – Karlstad – Stockholm)", "condition": "dry", "speed_kmh": 85, "temp_c": -0.8},
        "E20": {"name": "E20 (Göteborg – Örebro – Stockholm)", "condition": "dry", "speed_kmh": 84, "temp_c": 0.5},
        "E22": {"name": "E22 Ostkusten (Malmö – Norrköping)", "condition": "dry", "speed_kmh": 89, "temp_c": 2.1},
        "RV40": {"name": "Rv 40 (Göteborg – Jönköping – Västervik)", "condition": "slippery", "speed_kmh": 76, "temp_c": -1.4},
    },
    "incidents": [],
    "police_events": [],
    "weather_stations": [
        {"id": "vvis-1", "name": "E4 Töre / Kalix", "road": "E4", "air_c": -9.2, "road_c": -10.4, "wind_ms": 5.4, "precip": "Snöfall"},
        {"id": "vvis-2", "name": "E4 Höga Kusten-bron", "road": "E4", "air_c": -4.1, "road_c": -5.3, "wind_ms": 9.8, "precip": "Uppehåll"},
        {"id": "vvis-3", "name": "E4 Essingeleden Sthlm", "road": "E4", "air_c": 1.4, "road_c": 0.3, "wind_ms": 4.2, "precip": "Regn"},
        {"id": "vvis-4", "name": "E6 Tingstad / Göteborg", "road": "E6", "air_c": 3.1, "road_c": 2.2, "wind_ms": 7.6, "precip": "Duggregn"},
        {"id": "vvis-5", "name": "E20 Öresundsbron", "road": "E20", "air_c": 4.0, "road_c": 3.5, "wind_ms": 11.2, "precip": "Uppehåll"},
        {"id": "vvis-6", "name": "Rv 40 Ulricehamn", "road": "Rv40", "air_c": -1.8, "road_c": -2.9, "wind_ms": 6.1, "precip": "Underkylt"},
    ],
    "cameras": [],
    "warnings": [],
    "sources": {
        "trafikverket": "Inväntar TRAFIKVERKET_API_KEY",
        "polisen": "Polisen.se Öppet API",
        "smhi": "SMHI Vädervarningar",
        "cameras": "Inväntar kameradata",
    },
}


def _as_dict(val: Any) -> dict[str, Any]:
    """Returnerar första dict-elementet om Trafikverket skickar en lista i stället för ett objekt."""
    if isinstance(val, dict):
        return val
    if isinstance(val, list) and val and isinstance(val[0], dict):
        return val[0]
    return {}


def _parse_wkt_point(wkt: str | None) -> tuple[float, float] | None:
    """Extraherar (lat, lon) ur Trafikverkets WKT-sträng 'POINT (lon lat)'."""
    if not wkt:
        return None
    match = re.search(r"POINT\s*\(\s*([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s*\)", wkt)
    if not match:
        return None
    lon = float(match.group(1))
    lat = float(match.group(2))
    return round(lat, 5), round(lon, 5)


def _extract_wgs84(geom: Any) -> tuple[float, float] | None:
    """Plockar ut WGS84-koordinater ur Geometry oavsett om fältet är dict eller list."""
    g_dict = _as_dict(geom)
    wgs = g_dict.get("WGS84")
    if isinstance(wgs, list) and wgs:
        wgs = wgs[0]
    return _parse_wkt_point(wgs if isinstance(wgs, str) else None)


async def fetch_polisen_traffic(client: httpx.AsyncClient) -> bool:
    """Hämtar färska trafikhändelser (max 5 timmar gamla) från Polisen.se."""
    try:
        resp = await client.get(POLISEN_EVENTS_URL, timeout=12.0)
        if resp.status_code != 200:
            return False

        events = resp.json()
        if not isinstance(events, list):
            return False

        now_utc = datetime.now(timezone.utc)
        max_police_age = timedelta(hours=2)

        parsed_events: list[dict[str, Any]] = []
        for ev in events:
            ev_type = str(ev.get("type") or "")
            if ev_type not in TRAFFIC_POLICE_TYPES and "trafik" not in ev_type.lower():
                continue

            dt_raw = str(ev.get("datetime") or "")
            time_short = dt_raw[11:16] if len(dt_raw) >= 16 else "Nyss"
            if dt_raw:
                try:
                    ev_dt = datetime.fromisoformat(dt_raw.replace("Z", "+00:00"))
                    if ev_dt.tzinfo is None:
                        ev_dt = ev_dt.replace(tzinfo=ZoneInfo("Europe/Stockholm")).astimezone(timezone.utc)
                    if (now_utc - ev_dt) > max_police_age:
                        continue
                except ValueError:
                    pass

            loc = ev.get("location") or {}
            gps_raw = str(loc.get("gps") or "")
            lat, lon = 59.33, 18.06
            if "," in gps_raw:
                parts = gps_raw.split(",")
                try:
                    lat = float(parts[0].strip())
                    lon = float(parts[1].strip())
                except ValueError:
                    pass

            parsed_events.append({
                "id": f"pol-{ev.get('id')}",
                "type": ev_type,
                "location": str(loc.get("name") or "Sverige"),
                "summary": str(ev.get("summary") or ev.get("name") or ""),
                "time": time_short,
                "lat": lat,
                "lon": lon,
                "url": f"https://polisen.se{ev.get('url', '')}",
            })
            if len(parsed_events) >= 12:
                break

        traffic_state["police_events"] = parsed_events
        traffic_state["summary"]["police_traffic_events"] = len(parsed_events)
        return True
    except Exception as exc:
        logger.warning("Fel vid hämtning från Polisen.se: %s", exc)
        return False


async def fetch_smhi_traffic_warnings(client: httpx.AsyncClient) -> None:
    """Hämtar aktiva vädervarningar från SMHI som påverkar framkomligheten."""
    try:
        resp = await client.get(SMHI_WARNINGS_URL, timeout=10.0)
        if resp.status_code != 200:
            return
        data = resp.json()
        items = data if isinstance(data, list) else data.get("warnings", [])
        warnings: list[dict[str, str]] = []
        for w in items[:10]:
            event = (w.get("event") or {}).get("sv") or w.get("headline") or "Vädervarning"
            areas = w.get("warningAreas") or []
            severity = "Gul"
            names: list[str] = []
            for a in areas:
                lvl = ((a.get("warningLevel") or {}).get("sv") or "").strip()
                if lvl:
                    severity = lvl
                for desc in a.get("affectedAreas") or []:
                    sv_name = desc.get("sv")
                    if sv_name and sv_name not in names:
                        names.append(sv_name)
            warnings.append({
                "event": str(event),
                "severity": severity,
                "areas": ", ".join(names[:3]) if names else "Sverige",
            })
        traffic_state["warnings"] = warnings
    except Exception as exc:
        logger.warning("Kunde inte hämta SMHI-varningar för trafik: %s", exc)


async def fetch_trafikverket_data(client: httpx.AsyncClient) -> bool:
    """
    Hämtar aktuella olyckor/vägarbeten (Situation), vägväder (WeatherMeasurepoint),
    väglag (RoadCondition) och vägkameror (Camera) från Trafikverkets öppna API.
    """
    if not TRAFIKVERKET_API_KEY:
        traffic_state["sources"]["trafikverket"] = "Saknar TRAFIKVERKET_API_KEY"
        return False

    async def _query_tv(object_type: str, schema: str, limit: int, filter_xml: str = "") -> tuple[list[dict[str, Any]], str | None]:
        q_xml = (
            f'<REQUEST><LOGIN authenticationkey="{TRAFIKVERKET_API_KEY}" />'
            f'<QUERY objecttype="{object_type}" schemaversion="{schema}" limit="{limit}">'
            f'{filter_xml}</QUERY></REQUEST>'
        )
        try:
            r = await client.post(
                TRAFIKVERKET_URL,
                content=q_xml.encode("utf-8"),
                headers={"Content-Type": "text/xml; charset=utf-8"},
                timeout=15.0,
            )
            if r.status_code != 200:
                err_txt = r.text[:220].replace("\n", " ")
                logger.warning("Trafikverket %s HTTP %s: %s", object_type, r.status_code, err_txt)
                return [], f"{object_type}: HTTP {r.status_code}"
            return r.json().get("RESPONSE", {}).get("RESULT", []), None
        except Exception as exc:
            logger.warning("Trafikverket %s fel: %s", object_type, exc)
            return [], f"{object_type}: {exc}"

    sit_res, sit_err = await _query_tv("Situation", "1.6", 120)
    if not sit_res:
        sit_res, sit_err = await _query_tv("Situation", "1.5", 120)
    wx_res, _ = await _query_tv("WeatherMeasurepoint", "2.1", 120)
    rc_res, _ = await _query_tv("RoadCondition", "1.2", 120)
    cam_res, cam_err = await _query_tv(
        "Camera",
        "1",
        300,
        '<FILTER><EQ name="Active" value="true" /><EQ name="Deleted" value="false" /></FILTER>'
        '<INCLUDE>Id</INCLUDE><INCLUDE>Name</INCLUDE><INCLUDE>Description</INCLUDE>'
        '<INCLUDE>PhotoUrl</INCLUDE><INCLUDE>PhotoTime</INCLUDE><INCLUDE>Geometry.WGS84</INCLUDE>',
    )
    if cam_err:
        traffic_state["sources"]["cameras"] = cam_err

    incidents: list[dict[str, Any]] = []
    accidents_count = 0
    roadworks_count = 0
    stations: list[dict[str, Any]] = []
    cameras: list[dict[str, Any]] = []
    cond_counts = {"dry": 0, "wet": 0, "slippery": 0, "snow_ice": 0}

    now_utc = datetime.now(timezone.utc)
    closed_phrases = ("avslutad", "vägen är öppen", "trafiken flyter", "bärgning klar", "händelsen är över")

    for block in sit_res:
        for sit in block.get("Situation") or []:
            devs = sit.get("Deviation") or []
            if isinstance(devs, dict):
                devs = [devs]
            for dev in devs:
                if not isinstance(dev, dict) or dev.get("Deleted") is True:
                    continue
                m_type = str(dev.get("MessageType") or "Störning")
                msg_txt = str(dev.get("Message") or m_type)
                msg_low = msg_txt.lower()

                if any(phrase in msg_low for phrase in closed_phrases):
                    continue

                raw_ts = dev.get("VersionTime") or dev.get("ModifiedTime") or dev.get("StartTime")
                is_wildlife = "vilt" in m_type.lower() or "vilt" in msg_low
                is_accident = any(k in m_type.lower() for k in ("olycka", "hinder", "avstäng"))
                is_roadwork = "vägarbete" in m_type.lower()

                if raw_ts:
                    try:
                        ev_dt = datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))
                        if ev_dt.tzinfo is None:
                            ev_dt = ev_dt.replace(tzinfo=ZoneInfo("Europe/Stockholm")).astimezone(timezone.utc)
                        age = now_utc - ev_dt
                        if is_wildlife and age > timedelta(hours=2):
                            continue
                        if is_accident and age > timedelta(hours=4):
                            continue
                        if is_roadwork and age > timedelta(hours=24):
                            continue
                    except ValueError:
                        pass

                sev = int(dev.get("SeverityCode") or 2)
                if is_accident:
                    accidents_count += 1
                elif is_roadwork:
                    roadworks_count += 1

                coords = _extract_wgs84(dev.get("Geometry"))
                if not coords:
                    continue
                lat, lon = coords
                incidents.append({
                    "id": str(sit.get("Id") or len(incidents)),
                    "category": "accident" if is_accident else ("roadwork" if is_roadwork else "closure"),
                    "type": m_type,
                    "road": str(dev.get("RoadNumber") or "Väg"),
                    "location": str(dev.get("LocationDescriptor") or "Sverige"),
                    "message": msg_txt,
                    "severity": sev,
                    "lat": lat,
                    "lon": lon,
                })

    for block in wx_res:
        for mp in block.get("WeatherMeasurepoint") or []:
            if not isinstance(mp, dict):
                continue
            obs = _as_dict(mp.get("Observation"))
            air = _as_dict(_as_dict(obs.get("Air")).get("Temperature")).get("Value")
            surf = _as_dict(_as_dict(obs.get("Surface")).get("Temperature")).get("Value")
            wind = _as_dict(_as_dict(obs.get("Wind")).get("Speed")).get("Value")
            precip = _as_dict(obs.get("Weather")).get("Precipitation") or "Uppehåll"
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

    for block in rc_res:
        for rc in block.get("RoadCondition") or []:
            if not isinstance(rc, dict):
                continue
            code = int(rc.get("ConditionCode") or 1)
            if code == 1:
                cond_counts["dry"] += 1
            elif code == 2:
                cond_counts["wet"] += 1
            elif code == 3:
                cond_counts["slippery"] += 1
            else:
                cond_counts["snow_ice"] += 1

    for block in cam_res:
        for cam in block.get("Camera") or []:
            if not isinstance(cam, dict):
                continue
            photo_url = cam.get("PhotoUrl")
            if not photo_url:
                continue
            coords = _extract_wgs84(cam.get("Geometry"))
            lat, lon = coords if coords else (59.33, 18.06)
            p_time = str(cam.get("PhotoTime") or "")
            time_fmt = p_time[11:16] if len(p_time) >= 16 else "Live"
            cameras.append({
                "id": str(cam.get("Id") or len(cameras)),
                "name": str(cam.get("Name") or "Vägkameravy"),
                "description": str(cam.get("Description") or "Trafikverket Vägkameravy"),
                "photo_url": str(photo_url),
                "photo_time": time_fmt,
                "lat": lat,
                "lon": lon,
            })

    if incidents:
        incidents.sort(key=lambda x: x["severity"], reverse=True)
        traffic_state["incidents"] = incidents[:60]
        traffic_state["summary"]["active_accidents"] = accidents_count
        traffic_state["summary"]["roadworks"] = roadworks_count

    if stations:
        stations.sort(key=lambda s: s["road_c"])
        coldest = stations[0]
        traffic_state["summary"]["coldest_road_c"] = coldest["road_c"]
        traffic_state["summary"]["coldest_station"] = coldest["name"]
        traffic_state["weather_stations"] = stations[:16]

    if cameras:
        sthlm_cams = [
            c for c in cameras
            if 59.15 <= c["lat"] <= 59.55 and 17.65 <= c["lon"] <= 18.45
        ]
        gbg_cams = [
            c for c in cameras
            if 57.55 <= c["lat"] <= 57.90 and 11.75 <= c["lon"] <= 12.25
        ]
        selected_sthlm = sthlm_cams[:10]
        selected_gbg = gbg_cams[:10]

        # Varva Stockholm och Göteborg så att båda städerna syns löpande
        blended_cams: list[dict[str, Any]] = []
        for idx in range(max(len(selected_sthlm), len(selected_gbg))):
            if idx < len(selected_sthlm):
                blended_cams.append(selected_sthlm[idx])
            if idx < len(selected_gbg):
                blended_cams.append(selected_gbg[idx])

        # Fyll på om någon av städerna hade färre än 10 aktiva kameror just nu
        if len(blended_cams) < 20:
            used_ids = {c["id"] for c in blended_cams}
            for c in cameras:
                if c["id"] not in used_ids:
                    blended_cams.append(c)
                    if len(blended_cams) >= 20:
                        break

        traffic_state["cameras"] = blended_cams[:20]
        traffic_state["sources"]["cameras"] = (
            f"Live ({len(selected_sthlm)} Sthlm + {len(selected_gbg)} Gbg)"
        )
    elif not cam_err:
        traffic_state["sources"]["cameras"] = "0 kameror med PhotoUrl i svaret"

    total_cond = sum(cond_counts.values())
    if total_cond > 0:
        traffic_state["road_condition_share"] = {
            k: round((v / total_cond) * 100) for k, v in cond_counts.items()
        }
        traffic_state["summary"]["slippery_sections"] = cond_counts["slippery"] + cond_counts["snow_ice"]

    any_tv_ok = bool(incidents or stations or total_cond > 0 or cameras)
    if any_tv_ok:
        traffic_state["sources"]["trafikverket"] = f"Live ({len(incidents)} störningar, {len(stations)} VViS, {len(cameras)} kameror)"
        logger.info(
            "Trafikverket uppdaterad: %d störningar, %d VViS-stationer, %d kameror",
            len(incidents),
            len(stations),
            len(cameras),
        )
    else:
        traffic_state["sources"]["trafikverket"] = sit_err or "Inga träffar från Trafikverket"
    return any_tv_ok


async def traffic_background_poller() -> None:
    """Separat bakgrundsloop för vägnätet (Trafikverket, Polisen & SMHI) så elnätet aldrig blockeras."""
    async with httpx.AsyncClient(headers={"User-Agent": "SverigeJustNu-TrafficMonitor/1.0"}) as client:
        while True:
            try:
                results = await asyncio.gather(
                    fetch_polisen_traffic(client),
                    fetch_smhi_traffic_warnings(client),
                    fetch_trafikverket_data(client),
                    return_exceptions=True,
                )
                pol_ok, _, tv_res = results
                if isinstance(tv_res, Exception):
                    traffic_state["sources"]["trafikverket"] = f"Undantag: {type(tv_res).__name__}: {tv_res}"
                if tv_res is True or pol_ok is True:
                    traffic_state["status"] = "live"
                traffic_state["trafikverket_configured"] = bool(TRAFIKVERKET_API_KEY)
                traffic_state["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
            except Exception as exc:
                traffic_state["sources"]["trafikverket"] = f"Loop-fel: {exc}"
                logger.error("Oväntat fel i traffic_background_poller: %s", exc)

            await asyncio.sleep(120)