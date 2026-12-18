# ... existing code ...
    "derived": {
        "net_export_mw": "Summa av fysiska utlandsflöden (A11) vid gemensam mätperiod; A75 − A65 används som separat kontrollvärde",
        "carbon_intensity_gco2_kwh": "Modell med schablonfaktorer per kraftslag",
        "fossil_free_min_pct": "Kända fossilfria kraftslag inklusive biomassa. Blandat avfall och okänt bränsle ingår inte.",
        "cost_since_midnight_msek": "Beräknad områdesvis från spotpriser och förbrukning för avslutade intervall",
    },
# ... existing code ...
def _update_quality_metadata() -> None:
    now = _now()
    quality = grid_state["data_quality"]
    for key, limit in MAX_AGE.items():
        if key != "interconnectors":
            _age_quality(quality[key], now, limit, price=key == "prices")

    # Nettoexport/import beräknas från de faktiska utlandsflödena när alla sex länder har samma mätperiod.
    total = _flow_summary(now)
    ic_status = quality["interconnectors"]["status"]
    if ic_status in ("live", "delayed") and total is not None:
        grid_state["net_export_mw"] = total
    else:
        grid_state["net_export_mw"] = None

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
# ... existing code ...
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
# ... existing code ...