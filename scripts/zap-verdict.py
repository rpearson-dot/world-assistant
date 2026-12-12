"""Read a ZAP baseline report (zap.json, and urls.txt from scripts/zap-hook.py) and decide: a High alert fails, so does a
scan that saw fewer than MIN URLs (it looked at almost nothing); Medium and Low are listed as warnings and in the job
summary. Usage: zap-verdict.py <report folder> <min urls>"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

out, least = Path(sys.argv[1]), int(sys.argv[2])
alerts = [a for site in json.loads((out / "zap.json").read_text()).get("site", []) for a in site.get("alerts", [])]
try:
    urls = int((out / "urls.txt").read_text().strip() or 0)
except (OSError, ValueError):
    urls = 0
high = [a for a in alerts if int(a.get("riskcode", 0)) >= 3]
lines = [f"ZAP baseline: {urls} URLs seen, {len(alerts)} kinds of alert, {len(high)} high", ""]
for a in sorted(alerts, key=lambda a: -int(a.get("riskcode", 0))):
    level = a["riskdesc"].split()[0]
    lines.append(f"- **{level}**: {a['name']} ({a.get('count', '?')} places)")
    if int(a.get("riskcode", 0)) < 3:
        print(f"::warning title=ZAP {level}::{a['name']} ({a.get('count', '?')} places)")
for a in high:
    print(f"::error title=ZAP high::{a['name']}: {a.get('desc', '')[:200]}")
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
print(lines[0])
if urls < least:
    print(f"::error title=ZAP saw too little::only {urls} URLs (at least {least} expected): the scan did not reach the pages")
sys.exit(1 if high or urls < least else 0)
