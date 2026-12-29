import re
from .engine import big
from .blocks import build_from_pl, build_totals
from .rules import RULES

def fill(unit, V, entries, annexure_vi, pl_rows, bs, notes=None,
         asset_register=None, hr=None, products=None, imports=None):
    out = {"unit": unit, "filled": {}, "gaps": [], "warnings": [], "errors": []}
    def put(c, v, src): V[c]=v; out["filled"][c]={"value":v,"source":src}
    def gap(c, why): out["gaps"].append({"item":c,"why":why})
    def warn(c, why, sev="warn"):
        out["errors" if sev=="error" else "warnings"].append({"item":c,"why":why})

    build_from_pl(V, pl_rows)
    # rows matched by match.py (Annexure VI / synonyms / fuzzy)
    rows = list(pl_rows or []) + [
        {"particulars": k, "amount": v[0], "prev": v[1], "destination": annexure_vi(k)}
        for k, v in (bs or {}).items()]
    skip = re.compile(r"^(?:(?:sub|grand)[ -]?total|total(?! outstanding))|ratio$|turnover$|"
                      r"earnings? per share|equity shares|return on", re.I)
    rows = [r for r in rows if not skip.search(r["particulars"].strip())]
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