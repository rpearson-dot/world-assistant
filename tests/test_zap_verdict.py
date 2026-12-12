"""scripts/zap-verdict.py: a High alert fails the scan, so does a scan that saw almost nothing; the rest are warnings."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "zap-verdict.py"


def _run(tmp: Path, alerts: list[dict], urls: str | None) -> subprocess.CompletedProcess[str]:
    (tmp / "zap.json").write_text(json.dumps({"site": [{"alerts": alerts}]}))
    if urls is not None:
        (tmp / "urls.txt").write_text(urls)
    return subprocess.run([sys.executable, str(SCRIPT), str(tmp), "30"], capture_output=True, text=True, check=False)


def test_medium_and_low_warn_high_fails(tmp_path: Path) -> None:
    med = {"riskcode": "2", "riskdesc": "Medium (High)", "name": "CSP Header Not Set", "count": "40"}
    r = _run(tmp_path, [med], "120")
    assert r.returncode == 0 and "::warning title=ZAP Medium::CSP Header Not Set" in r.stdout
    high = {"riskcode": "3", "riskdesc": "High (Medium)", "name": "Cross Site Scripting", "count": "1", "desc": "x"}
    assert _run(tmp_path, [med, high], "120").returncode == 1


def test_a_scan_that_saw_almost_nothing_fails(tmp_path: Path) -> None:
    r = _run(tmp_path, [], "3")
    assert r.returncode == 1 and "saw too little" in r.stdout
    assert _run(tmp_path, [], None).returncode == 1
