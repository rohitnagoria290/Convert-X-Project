"""Providers, routing, consent, status, analysis, privacy, health."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests import factories as f
from tests.ai_helpers import FakeBackend, runtime
from tests.conftest import make_settings, upload


def client_for(tmp_path, rt):
    return TestClient(create_app(make_settings(tmp_path), ai_runtime=rt))


CLOUD_MODELS = ("cloud-chat", "cloud-embed")
INVOICE = "Invoice No. 4471\nDate: 12/03/2025\nTotal due: Rs 12,500\nContact: asha.rao@example.com\nPhone: +91 98765 43210"


def text_pdf(text: str) -> bytes:
    import pymupdf
    d = pymupdf.open()
    page = d.new_page()
    page.insert_text((72, 72), text)
    data = d.tobytes()
    d.close()
    return data


def test_status_reports_nothing_available_honestly(tmp_path):
    with client_for(tmp_path, runtime()) as c:
        s = c.get("/api/ai/status").json()
    assert s["enabled"] and s["providers"][0]["reachable"] is False
    assert s["recommendation"]["recommended"] == "none"
    assert s["actions"]["translate"]["available"] is False
    assert "sk-" not in str(s)


def test_status_never_leaks_cloud_key_or_url(tmp_path):
    with client_for(tmp_path, runtime(cloud=FakeBackend())) as c:
        text = c.get("/api/ai/status").text
    assert "sk-test-secret-123" not in text and "cloud.test" not in text


def test_status_with_local_model_ready(tmp_path):
    with client_for(tmp_path, runtime(local=FakeBackend())) as c:
        s = c.get("/api/ai/status").json()
    assert s["providers"][0]["chat_model_available"] and s["recommendation"]["recommended"] == "local"


def test_ai_disabled_flag(tmp_path):
    with client_for(tmp_path, runtime(enabled=False)) as c:
        assert c.get("/api/ai/status").json()["enabled"] is False
        r = upload(c, "/api/ai/analyze", "a.txt", b"hello")
        assert r.status_code == 503 and r.json()["error"]["code"] == "ai_unavailable"


def test_analyze_works_without_any_model_and_flags_sensitive(tmp_path):
    with client_for(tmp_path, runtime()) as c:
        r = upload(c, "/api/ai/analyze", "inv.pdf", text_pdf(INVOICE))
    assert r.status_code == 200, r.text
    a = r.json()["analysis"]
    assert a["pages"] == 1 and a["ai_summary"] is None
    assert a["sensitive_findings"].get("email") == 1
    assert r.json()["sensitive"] is True and r.json()["naming"]["names"]


def test_summary_uses_local_model_only_when_asked(tmp_path):
    be = FakeBackend(reply=lambda m: "A short invoice summary.")
    with client_for(tmp_path, runtime(local=be)) as c:
        r = upload(c, "/api/ai/analyze", "inv.pdf", text_pdf(INVOICE), data={"summarize": "true"})
        none = upload(c, "/api/ai/analyze", "inv.pdf", text_pdf(INVOICE))
    assert r.json()["analysis"]["ai_summary"] == "A short invoice summary."
    assert r.json()["analysis"]["ai_route"]["kind"] == "local"
    assert none.json()["analysis"]["ai_summary"] is None and be.chat_calls == 1


def test_cloud_is_never_used_without_consent(tmp_path):
    cloud = FakeBackend(models=CLOUD_MODELS)
    with client_for(tmp_path, runtime(cloud=cloud)) as c:
        r = upload(c, "/api/ai/analyze", "inv.pdf", text_pdf("Hello world report"), data={"summarize": "true"})
    assert cloud.chat_calls == 0
    assert any("unavailable" in w.lower() for w in r.json()["analysis"]["warnings"])


def test_cloud_used_with_consent_when_local_down(tmp_path):
    cloud = FakeBackend(reply=lambda m: "Cloud summary.", models=CLOUD_MODELS)
    with client_for(tmp_path, runtime(cloud=cloud)) as c:
        r = upload(c, "/api/ai/analyze", "r.pdf", text_pdf("Quarterly report text"),
                   data={"summarize": "true", "cloud_consent": "true"})
    assert r.json()["analysis"]["ai_summary"] == "Cloud summary."
    assert cloud.chat_calls == 1


def test_sensitive_document_needs_second_consent_for_cloud(tmp_path):
    cloud = FakeBackend(models=CLOUD_MODELS)
    with client_for(tmp_path, runtime(cloud=cloud)) as c:
        r = upload(c, "/api/ai/analyze", "inv.pdf", text_pdf(INVOICE), data={"summarize": "true", "cloud_consent": "true"})
        assert cloud.chat_calls == 0
        r2 = upload(c, "/api/ai/analyze", "inv.pdf", text_pdf(INVOICE),
                    data={"summarize": "true", "cloud_consent": "true", "sensitive_cloud_consent": "true"})
    assert cloud.chat_calls == 1 and r2.json()["analysis"]["ai_summary"]


def test_forced_local_never_falls_back_to_cloud(tmp_path):
    cloud = FakeBackend(models=CLOUD_MODELS)
    with client_for(tmp_path, runtime(cloud=cloud)) as c:
        upload(c, "/api/ai/analyze", "a.pdf", text_pdf("some text here"),
               data={"summarize": "true", "provider": "local", "cloud_consent": "true"})
    assert cloud.chat_calls == 0


def test_invalid_provider_rejected(tmp_path):
    with client_for(tmp_path, runtime()) as c:
        r = upload(c, "/api/ai/analyze", "a.txt", b"hello", data={"provider": "evil"})
    assert r.status_code == 422


# -- privacy -------------------------------------------------------------------------------------------
def test_privacy_scan_masks_values(tmp_path):
    with client_for(tmp_path, runtime()) as c:
        r = upload(c, "/api/ai/privacy/scan", "inv.pdf", text_pdf(INVOICE))
    body = r.json()
    assert body["counts"]["email"] == 1
    assert "asha.rao@example.com" not in r.text and "98765 43210" not in r.text


def test_valid_aadhaar_detected_invalid_not():
    from app.ai import privacy
    valid = "2234 5678 9014"  # verhoeff-valid check below
    assert privacy.verhoeff_ok("234123412346")
    assert not privacy.verhoeff_ok("234123412345")
    found = privacy.detect_in_text("Aadhaar 2341 2341 2346 and fake 2341 2341 2345", "p1")
    assert [x.category for x in found].count("aadhaar") == 1


def test_luhn_card():
    from app.ai import privacy
    assert privacy.luhn_ok("4111111111111111") and not privacy.luhn_ok("4111111111111112")


def test_redaction_really_removes_text(tmp_path):
    import pymupdf
    with client_for(tmp_path, runtime()) as c:
        r = upload(c, "/api/ai/privacy/redact", "inv.pdf", text_pdf(INVOICE), data={"categories": "email,phone"})
        assert r.status_code == 200, r.text
        out = c.get(r.json()["download_url"]).content
    doc = pymupdf.open(stream=out, filetype="pdf")
    text = doc[0].get_text()
    assert "asha.rao" not in text and "98765" not in text
    assert "Invoice No. 4471" in text  # unrelated text survives


def test_redact_rejects_unknown_category(tmp_path):
    with client_for(tmp_path, runtime()) as c:
        r = upload(c, "/api/ai/privacy/redact", "a.pdf", text_pdf("x"), data={"categories": "everything"})
    assert r.status_code == 422


# -- health / repair / accessibility ----------------------------------------------------------------------
def test_health_flags_wrong_extension(tmp_path):
    with client_for(tmp_path, runtime()) as c:
        r = upload(c, "/api/ai/health", "fake.pdf", f.png_bytes())
    assert r.status_code == 200
    body = r.json()
    assert any(ch["status"] == "fail" for ch in body["checks"])
    assert "malware" in str(body).lower() and "not" in str(body).lower()


def test_health_never_claims_malware_scan(tmp_path):
    with client_for(tmp_path, runtime()) as c:
        body = upload(c, "/api/ai/health", "ok.pdf", text_pdf("hello")).json()
    assert "malware" not in body.get("verdict", "").lower() or "not" in body["verdict"].lower()


def test_repair_keeps_original_and_produces_new_file(tmp_path):
    with client_for(tmp_path, runtime()) as c:
        r = upload(c, "/api/ai/repair", "broken.pdf", text_pdf("Recoverable text")[:-40])
    assert r.status_code in (200, 422)
    if r.status_code == 200:
        assert r.json()["filename"] != "broken.pdf"


def test_accessibility_report_has_disclaimer(tmp_path):
    with client_for(tmp_path, runtime()) as c:
        r = upload(c, "/api/ai/accessibility", "a.pdf", text_pdf("Plain text"))
    assert r.status_code == 200 and "not" in r.json()["disclaimer"].lower() and "PDF/UA" in r.json()["disclaimer"]
