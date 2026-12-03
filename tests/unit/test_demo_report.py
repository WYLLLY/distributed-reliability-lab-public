import hashlib
import json

import pytest

from reliability_lab.demo_report import render_report


def source(status="inconclusive", count=30, revision="<script>alert(1)</script>"):
    return json.dumps({
        "profile": {"name": "baseline" if status == "inconclusive" else "smoke"},
        "result": {"status": status, "samples": count},
        "revision": revision, "production_sla": False,
        "recovery": "not measured by this profile",
    }).encode()


def test_preserves_provenance_and_escapes_data():
    raw = source()
    html = render_report(raw)
    assert "INCONCLUSIVE" in html
    assert "not measured by this profile" in html
    assert hashlib.sha256(raw).hexdigest() in html
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "Not a production SLA" in html


def test_smoke_is_not_presented_as_reference():
    html = render_report(source("smoke", 4))
    assert "SMOKE" in html
    assert "does not evaluate reference SLOs" in html


@pytest.mark.parametrize("raw", [
    b"{}", b"[]", b"no", source("smoke", True), source("smoke", -1),
    source("pass"), source().replace(b"false", b"true"),
    source().replace(b"inconclusive", b"NaN"),
    source().replace(b"30", b"NaN"),
])
def test_rejects_malformed_or_unsupported_claims(raw):
    with pytest.raises(ValueError):
        render_report(raw)
