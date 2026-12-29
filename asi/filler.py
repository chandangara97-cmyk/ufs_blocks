import re
from .engine import big
from .blocks import build_from_pl, build_totals
from .rules import RULES

def _place(rows, gap, warn):
    """Decide where each row belongs so that no amount is counted twice."""
    rows = [dict(r) for r in rows]
    dest = lambda r: r.get("destination") or ""
    name = lambda r: r["particulars"].strip().lower()
    # a table with several Block F lines is an expense schedule: no stock or income there
    hits = {}
    for r in rows:
        if r.get("table") and r["table"][1] is not None and dest(r).startswith("F_"):
            hits[r["table"]] = hits.get(r["table"], 0) + 1
    for r in rows:
        expense = hits.get(r.get("table"), 0) >= 3
        if re.fullmatch(r"packing materials?", name(r)) and expense:
            r["destination"] = "H_14"
        elif name(r) == "fuel" and expense:
            r["destination"] = "H_20"
            warn("H_20", "'Fuel' taken as other fuel: split into H_17 to H_20 if the unit gives details")
        elif expense and dest(r).startswith(("D_", "G_")):
            r["destination"] = None
    # materials consumed: one total only, the statement face first
    used = [r for r in rows if re.match(r"(net )?cost of (raw )?materials? consumed", name(r))]
    if used:
        best = next((r for r in used if r.get("face")), used[0])
        best["destination"] = "H_11"
        rows = [r for r in rows if r is best or all(r is not u for u in used)]
        warn("H_11", "total material consumed: split into H_1 to H_10 and imports (Block I) by hand")
    # sales: no product details in accounts, so one total
    if not any(dest(r).startswith("J_") for r in rows):
        sales = [r for r in rows if name(r).startswith("revenue from operations")]
        if sales:
            best = next((r for r in sales if r.get("face")), sales[0])
            best["destination"] = "J_1"
            rows = [r for r in rows if r is best or all(r is not s for s in sales)]
            warn("J_1", "total revenue: split product-wise (Block J) by hand")
    # balance sheet items: the face total replaces its schedule lines
    rows = [r for r in rows if not (dest(r).startswith("D_") and re.search(r"non[ -]?current", name(r)))]
    faces = {dest(r) for r in rows if r.get("face") and dest(r).startswith("D_")}
    keep = [r for r in rows if not (dest(r) in faces and not r.get("face"))]
    for code in sorted(faces):
        n = sum(dest(r) == code for r in rows) - sum(dest(r) == code for r in keep)
        if n: warn(code, f"balance sheet total used; {n} schedule line(s) not added again")
    # interest: the interest line replaces the finance cost total
    total = lambda r: re.match(r"finance (costs?|charges?)", name(r))
    if any(dest(r) == "F_10" and not total(r) for r in keep):
        keep = [r for r in keep if not (dest(r) == "F_10" and total(r))]
    if rows and not any(r.get("face") for r in rows):
        warn("D", "balance sheet page not recognised: check Block D for double counting", "error")
    return keep

def fill(unit, V, entries, annexure_vi, pl_rows, bs, notes=None,
         asset_register=None, hr=None, products=None, imports=None, meta=None):
    out = {"unit": unit, "filled": {}, "gaps": [], "warnings": [], "errors": []}
    def put(c, v, src): V[c]=v; out["filled"][c]={"value":v,"source":src}
    def gap(c, why): out["gaps"].append({"item":c,"why":why})
    def warn(c, why, sev="warn"):
        out["errors" if sev=="error" else "warnings"].append({"item":c,"why":why})

    build_from_pl(V, pl_rows)
    # rows matched by match.py (Annexure VI / synonyms / fuzzy)
    rows = list(pl_rows or []) + [
        {"particulars": k, "amount": v[0], "prev": v[1], "destination": annexure_vi(k), **(meta or {}).get(k, {})}
        for k, v in (bs or {}).items()]
    skip = re.compile(r"^(?:(?:sub|grand)[ -]?total|total(?! outstanding))|ratio$|turnover$|"
                      r"earnings? per share|equity shares|return on", re.I)
    rows = [r for r in rows if not skip.search(r["particulars"].strip())]
    rows = _place(rows, gap, warn)
    by_code = {}
    for r in rows:
        if r.get("destination") and big(r.get("amount")):
            by_code.setdefault(r["destination"], []).append(r)
    for code, group in by_code.items():
        for r in sorted(group, key=lambda x: -abs(big(x["amount"]))):
            rest = sum(big(x["amount"]) for x in group if x is not r)
            if len(group) > 1 and abs(big(r["amount"]) - rest) <= 1000:
                rows = [x for x in rows if x is not r]
                warn(code, f"'{r['particulars']}' equals the other lines, counted once")
                break
    added = {}
    for r in rows:
        code, amt = r.get("destination"), big(r.get("amount"))
        if not code or amt is None:
            gap(r["particulars"], "no item matched - map manually"); continue
        if code.startswith("C_") and code != "C_13_dep":
            gap(r["particulars"], f"{code}: fixed asset columns need the asset schedule"); continue
        targets = {code: amt}
        if code.startswith("D_"):
            targets[f"{code}_close"] = amt
            if big(r.get("prev")) is not None: targets[f"{code}_open"] = big(r["prev"])
        if code.startswith("J_"):
            targets = {f"{code}_G": amt}
        for c, v in targets.items():
            added[c] = added.get(c, 0) + v
            put(c, added[c], r["particulars"])
    for code, r in RULES.items():
        if r.get("source")=="pl_map" and code not in V:
            V[code] = sum(big(x["amount"]) or 0 for x in pl_rows if x.get("key")==r["key"])
        if r.get("source")=="bs" and code not in V:
            gap(code, f"no BS caption matched ({r.get('guideline')})")
    build_totals(V)

    if V.get("D_16") is not None:
        wc = V["D_11"] - V["D_15"]
        if wc != V["D_16"]: warn("D_16", "CA-CL vs manual 2.13 working capital mismatch")
    e15 = V.get("E_15")
    e15o = (V.get("E_10",0)+V.get("E_11",0)+V.get("E_12",0)+V.get("E_13",0)
            + sum(V.get(f"F_{k}",0) for k in ["1","2i","2ii","3","4","5","6","7","8","9","10"])
            + V.get("H_23",0)+V.get("I_7",0))
    if e15 is not None and e15 != e15o:
        warn("E_15", f"E15={e15} vs official(incl F5,F7)={e15o}", "error")
    if V.get("B_6") and V["B_6"] != "2025-04-01 to 2026-03-31":
        warn("B_6", "accounting year != ASI 2025-26 reference period (1.4)", "error")
    for code, meta in entries.items():
        if meta.get("block")=="A": continue
        if V.get(code) in (None,""):
            gap(code, meta.get("guideline","not filled - needs source register/Note"))
    return out