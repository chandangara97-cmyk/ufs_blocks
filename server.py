import json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pipeline import run
from refine import refine_pdf
from asi.scrutiny import scrutiny
from asi.audit import audit
from asi.derive_pl import derive_pl, reconcile_to_book
from asi.units import agritech, varpar, modulus

ENTRIES  = json.load(open("data/entries.json"))
BLOCKCHK = json.load(open("data/blockChecks.json"))
UNITS = {name: mod.build(ENTRIES, BLOCKCHK)
         for name, mod in (("agritech", agritech), ("varpar", varpar), ("modulus", modulus))
         if hasattr(mod, "build")}   # varpar.py has no figures yet

class H(BaseHTTPRequestHandler):
    def _json(self, obj):
        b = json.dumps(obj, default=str).encode()
        self.send_response(200); self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        p = self.path.split("/")
        if len(p) < 3 or p[1] != "api": return self.send_error(404)
        kind = p[2]; unit = p[3] if len(p) > 3 else None

        if kind == "scan" and unit:
            path = os.path.join("data","samples",unit+".pdf")
            if not os.path.exists(path): return self.send_error(404,"sample not found")
            res = run(path, unit=unit)
            return self._json({"unit":res["unit"],"pages":res["pages"],
                               "filled":len(res["fill"]["filled"]),
                               "gaps":res["fill"]["gaps"],
                               "wrong":res["audit"]["wrong"],
                               "scrutiny":res["scrutiny"],
                               "derived_pl":res["derived"]})

        if kind == "refine" and unit:
            src = os.path.join("data","samples",unit+".pdf")
            if not os.path.exists(src): return self.send_error(404)
            return self._json({"unit":unit,"refined":refine_pdf(src)})

        if kind in ("schedule","scrutiny","audit","pl","pl-reconcile","roundtrip") and unit:
            u = UNITS.get(unit)
            if not u: return self.send_error(404)
            if kind == "schedule":     return self._json(u["V"])
            if kind == "scrutiny":     return self._json(scrutiny(u["V"]))
            if kind == "audit":        return self._json(audit(unit,u["V"],u["pl"],
                                                               BLOCKCHK,u["bs_checks"],u["flags"]))
            if kind == "pl":           return self._json(derive_pl(u["V"]))
            if kind == "pl-reconcile": return self._json(reconcile_to_book(
                                           derive_pl(u["V"]),u["pl_book"],unit,u.get("scale",1)))
            if kind == "roundtrip":    return self._json(run(
                                           os.path.join("data","samples",unit+".pdf"),
                                           unit=unit, book_pl=u["pl_book"]))
        self.send_error(404)

if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8766), H).serve_forever()