# ... existing code ...
def _age_quality(q: dict, now: datetime, limit: int, price: bool = False) -> None:
    start, end = q.get("timestamp_utc"), q.get("interval_end_utc")
    # Beräkna åldern från mätperiodens sluttid om den finns
    ref = end if (end and not price) else start
    age = round(max(0.0, (now - _utc(ref)).total_seconds()), 1) if ref else None
    q.update(timestamp_utc=start, age_seconds=age, status="missing")
    if age is not None:
        current = (now < _utc(end)) if price and end else age <= limit
        q["status"] = "live" if q.get("last_fetch_ok") and age >= 0 and current else "delayed"
# ... existing code ...
    # Välj senaste tillgängliga produktion och förbrukning oberoende av varandra
    g = max(gen_times, default=None)
    l = max(load_times, default=None)
    common = max(gen_times & load_times, default=None)
    gen_ok = _accept("production", g, gen_errors, "A75")
    load_ok = _accept("consumption", l, load_errors, "A65")
    areas = grid_state["areas"]
# ... existing code ...
    # Beräkna nettoexport och elområdesbalans separat från tidsmässigt synkroniserade värden
    if common and not gen_errors and not load_errors:
        sync_prod_total = 0.0
        sync_load_total = 0.0
        for z in EIC_ZONES:
            z_p = sum(s[common] for s in production[z].values())
            z_l = loads[z][common]
            areas[z]["balance_mw"] = round(z_p - z_l, 1)
            sync_prod_total += z_p
            sync_load_total += z_l
        grid_state["net_export_mw"] = round(sync_prod_total - sync_load_total, 1)
        grid_state["svk_timestamp"] = (
            common[0].astimezone(STOCKHOLM).strftime("%Y-%m-%d %H:%M (ENTSO-E)")
        )
    else:
        for area in areas.values():
            area["balance_mw"] = None
        grid_state["net_export_mw"] = None
        grid_state["svk_timestamp"] = None
    ok = gen_ok and load_ok and common is not None
    grid_state["sources"]["entsoe_status"] = ("A75 + A65 SE1–SE4" if ok else
        "; ".join(gen_errors + load_errors) or "Olika perioder för A75 och A65")
    return ok
# ... existing code ...