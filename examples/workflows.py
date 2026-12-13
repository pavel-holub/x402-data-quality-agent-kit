"""Offline replay of captured validator reports. No wallet, signing or HTTP."""
import json
from pathlib import Path

cases = json.loads(Path(__file__).with_suffix(".json").read_text())["cases"]
raw = cases["json-stop"]["raw"]
print("Ordinary parser keeps", json.loads(raw), "from", raw)
for name in ("json-stop", "json-pass", "csv-stop", "csv-pass"):
    report = cases[name]["result"]
    action = "ALLOW IMPORT" if report.get("status") == "pass" else "HOLD"
    reasons = [i["code"] for i in report.get("errors", report.get("examples", []))]
    print(name, action, reasons)
for step in ("dns-before", "dns-after"):
    r = cases[step]["result"]
    ok = (all(code == 0 for code in r["dns_rcode"].values()) and r["mx"]
          and r["spf"]["records"] == 1 and r["spf"]["all"] == "-"
          and r["dmarc"] == {"records":1, "policy":"quarantine"})
    print(step, "EXPECTED RECORDS" if ok else "REVIEW", r["dmarc"])
