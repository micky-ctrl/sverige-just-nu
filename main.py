# ... existing code ...
SMHI_METOBS_TEMP_URL = "https://opendata-download-metobs.smhi.se/api/version/1.0/parameter/1/station/{station}/period/latest-hour/data.json"
SMHI_WARNINGS_URL = "https://opendata-download-warnings.smhi.se/ibww/api/version/1/warning.json"
TRAFIKVERKET_URL = "https://api.trafikinfo.trafikverket.se/v2/data.json"
TRAFIKVERKET_DATEX_URL = "https://api.trafikinfo.trafikverket.se/v2/datex.xml"
POLISEN_EVENTS_URL = "https://polisen.se/api/events"
# ... existing code ...
    # 1. Parsa DATEX II v3.1 kameror från XML (metadata + status med stillbilds-URL)
    datex_status_by_id: dict[str, dict[str, Any]] = {}
    for block in cam_stat_res:
        for st in block.get("cctv:cctvCameraStatus") or block.get("cctvCameraStatus") or []:
            ref = st.get("cctv:cctvCameraReference") or st.get("cctvCameraReference") or {}
            cam_id = str(ref.get("@id") or ref.get("id") or st.get("@id") or st.get("id") or "")
            still_data = st.get("cctv:cctvStillImageData") or st.get("cctvStillImageData") or {}
            if isinstance(still_data, list) and still_data:
                still_data = still_data[0]
            url_obj = (
                still_data.get("cctv:cctvStillImageUrl")
                or still_data.get("cctvStillImageUrl")
                or st.get("cctv:cctvStillImageUrl")
                or st.get("cctvStillImageUrl")
                or ""
            )
            img_url = url_obj.get("url") if isinstance(url_obj, dict) else str(url_obj or "")
            img_time = str(
                still_data.get("cctv:cctvStillImageTime")
                or still_data.get("cctvStillImageTime")
                or st.get("cctv:cctvCameraStatusTime")
                or ""
            )
            if cam_id and img_url:
                datex_status_by_id[cam_id] = {"url": img_url, "time": img_time}

    # Om DATEX-svaret kom som XML-sträng, parsa XML-trädet direkt
    async def _fetch_datex_cameras_xml() -> list[dict[str, Any]]:
        status_map: dict[str, dict[str, str]] = {}
        found_cams: list[dict[str, Any]] = []
        try:
            st_xml = f'<REQUEST><LOGIN authenticationkey="{TRAFIKVERKET_API_KEY}" /><QUERY objecttype="cctv:cctvCameraStatus" namespace="camera" schemaversion="3.1" limit="40"><FILTER></FILTER></QUERY></REQUEST>'
            r_st = await client.post(TRAFIKVERKET_DATEX_URL, content=st_xml.encode("utf-8"), headers={"Content-Type": "text/xml; charset=utf-8"}, timeout=15.0)
            if r_st.status_code == 200:
                root_st = ET.fromstring(r_st.text)
                for el in root_st.iter():
                    if el.tag.endswith("cctvCameraStatus"):
                        cid = ""
                        img_u = ""
                        img_t = ""
                        for child in el.iter():
                            if child.tag.endswith("cctvCameraReference"):
                                cid = child.attrib.get("id") or (child.text or "").strip()
                            elif child.tag.endswith("cctvStillImageUrl"):
                                img_u = child.attrib.get("url") or (child.text or "").strip()
                            elif child.tag.endswith("url") and not img_u:
                                img_u = (child.text or "").strip()
                            elif child.tag.endswith("cctvStillImageTime") or child.tag.endswith("cctvCameraStatusTime"):
                                img_t = (child.text or "").strip()
                        if cid and img_u:
                            status_map[cid] = {"url": img_u, "time": img_t}

            mt_xml = f'<REQUEST><LOGIN authenticationkey="{TRAFIKVERKET_API_KEY}" /><QUERY objecttype="cctv:cctvCameraMetadataRecord" namespace="camera" schemaversion="3.1" limit="40"><FILTER></FILTER></QUERY></REQUEST>'
            r_mt = await client.post(TRAFIKVERKET_DATEX_URL, content=mt_xml.encode("utf-8"), headers={"Content-Type": "text/xml; charset=utf-8"}, timeout=15.0)
            if r_mt.status_code == 200:
                root_mt = ET.fromstring(r_mt.text)
                for rec in root_mt.iter():
                    if rec.tag.endswith("cctvCameraMetadataRecord"):
                        cid = rec.attrib.get("id") or ""
                        cname = ""
                        cdesc = ""
                        lat_v, lon_v = 59.33, 18.06
                        for child in rec.iter():
                            if child.tag.endswith("cctvCameraIdentification") and not cname:
                                cname = "".join(child.itertext()).strip()
                            elif child.tag.endswith("cctvCameraSiteLocalDescription") and not cdesc:
                                cdesc = "".join(child.itertext()).strip()
                            elif child.tag.endswith("latitude") and child.text:
                                try:
                                    lat_v = float(child.text.strip())
                                except ValueError:
                                    pass
                            elif child.tag.endswith("longitude") and child.text:
                                try:
                                    lon_v = float(child.text.strip())
                                except ValueError:
                                    pass
                        st_entry = status_map.get(cid)
                        if not st_entry and status_map:
                            k0, st_entry = next(iter(status_map.items()))
                            status_map.pop(k0, None)
                        if st_entry and st_entry.get("url"):
                            pt = st_entry.get("time", "")
                            found_cams.append({
                                "id": cid or f"datex-{len(found_cams)}",
                                "name": cname or "Trafikverket Vägkameravy",
                                "description": cdesc or "Livekamera",
                                "photo_url": st_entry["url"],
                                "photo_time": pt[11:16] if len(pt) >= 16 else "LIVE",
                                "lat": lat_v,
                                "lon": lon_v,
                            })
        except Exception as exc:
            logger.warning("DATEX XML kamera-parsning fel: %s", exc)
        return found_cams

    cameras = await _fetch_datex_cameras_xml()
# ... existing code ...
