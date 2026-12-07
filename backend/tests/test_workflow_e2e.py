"""End-to-end: originate -> AI overview -> assign -> analyse -> approve -> contracts
-> sign -> QC (AI pre-check) -> clear -> execute. Runs in deterministic AI mode."""
import io

from pypdf import PdfReader

API = "/api/v1"

APPLICATION = {
    "customer": {"full_name": "Yara Test Customer", "national_id": "900100200", "date_of_birth": "1990-02-15",
                 "mobile": "+000 599 123 456", "marital_status": "SINGLE", "address": "5 Cedar Rd", "city": "Capital",
                 "id_expiry_date": "2032-01-01"},
    "employment": {"employment_type": "PUBLIC_SECTOR", "employer_name": "Ministry of Health", "job_title": "Pharmacist",
                   "employment_start_date": "2015-03-01", "monthly_net_salary": 2400, "salary_transfer": False},
    "financials": {"existing_monthly_obligations": 150, "credit_card_limits": 2000, "other_monthly_income": 0},
    "loan": {"amount": 20000, "tenor_months": 60, "purpose": "Home renovation", "interest_rate": 7.5,
             "disbursement_account": "0012-000111-001"},
    "collateral": [], "guarantors": [], "extra": {},
}


def _pdf(text="Document"):
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 720, text)
    c.save()
    return buf.getvalue()


def test_full_workflow(client, tokens):
    products = client.get(f"{API}/products", headers=tokens["rm"]).json()
    pl = next(p for p in products if p["code"] == "PL-STD")

    # Non-originators cannot originate
    r = client.post(f"{API}/applications", json={"product_id": pl["id"], "data": APPLICATION}, headers=tokens["analyst"])
    assert r.status_code == 403

    r = client.post(f"{API}/applications", json={"product_id": pl["id"], "data": APPLICATION}, headers=tokens["rm"])
    assert r.status_code == 201, r.text
    app = r.json()
    app_id = app["id"]
    assert app["status"] == "DRAFT" and app["reference"].startswith("LN-")
    assert any(a["action"] == "submit" for a in app["available_actions"])

    for doc_type in ("NATIONAL_ID", "APPLICATION_FORM", "SALARY_CERTIFICATE"):
        r = client.post(f"{API}/applications/{app_id}/documents", data={"doc_type": doc_type},
                        files={"file": (f"{doc_type}.pdf", _pdf(doc_type), "application/pdf")}, headers=tokens["rm"])
        assert r.status_code == 201, r.text

    r = client.post(f"{API}/applications/{app_id}/actions/submit", json={"payload": {}}, headers=tokens["rm"])
    assert r.status_code == 200, r.text
    app = r.json()
    assert app["status"] == "PENDING_ASSIGNMENT", app["status"]
    ov = app["ai_overview"]
    assert app["ai_overview_status"] == "COMPLETED"
    assert ov["recommendation"] in ("APPROVE", "APPROVE_WITH_CONDITIONS", "REFER", "DECLINE")
    assert ov["mode"] == "deterministic"
    assert ov["citations"], "RAG citations expected from the seeded credit policy"
    assert ov["policy_findings"] and ov["metrics"]["installment"] > 0

    # Analyst cannot act before assignment; HoC assigns
    analysts = client.get(f"{API}/users/lookup", params={"role": "CREDIT_ANALYST"}, headers=tokens["hoc"]).json()
    analyst_id = next(a["id"] for a in analysts if a["email"] == "analyst@credexis.local")
    r = client.post(f"{API}/applications/{app_id}/actions/assign", json={"payload": {"analyst_id": analyst_id}},
                    headers=tokens["hoc"])
    assert r.status_code == 200 and r.json()["status"] == "UNDER_ANALYSIS"

    r = client.post(f"{API}/applications/{app_id}/actions/recommend", headers=tokens["analyst"], json={"payload": {
        "recommendation": "APPROVE_WITH_CONDITIONS", "comments": "Stable public sector employment; DBR within limits.",
        "proposed_terms": {"amount": 18000, "tenor_months": 60, "interest_rate": 7.25},
        "conditions": ["Salary assignment letter acknowledged by the employer"], "ai_agreement": "AGREE"}})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "PENDING_APPROVAL" and r.json()["approver_role"] == "CHIEF_CREDIT_OFFICER"

    # The analyst cannot approve
    r = client.post(f"{API}/applications/{app_id}/actions/approve", json={"payload": {}}, headers=tokens["analyst"])
    assert r.status_code == 403
    r = client.post(f"{API}/applications/{app_id}/actions/approve", json={"payload": {"notes": "Approved."}},
                    headers=tokens["cco"])
    assert r.status_code == 200, r.text
    app = r.json()
    assert app["status"] == "CONTRACT_PREPARATION" and app["contracts_status"] == "COMPLETED"
    active = [c for c in app["contracts"] if c["status"] != "SUPERSEDED"]
    codes = {c["template_code"] for c in active}
    assert {"LOAN_AGREEMENT", "PROMISSORY_NOTE", "SALARY_ASSIGNMENT"} <= codes  # salary not domiciled
    assert "GUARANTEE" not in codes

    # Contract is filled with approved terms
    loan_agreement = next(c for c in active if c["template_code"] == "LOAN_AGREEMENT")
    pdf = client.get(f"{API}/applications/{app_id}/contracts/{loan_agreement['id']}/download", headers=tokens["rm"])
    fields = {k: v.get("/V") for k, v in PdfReader(io.BytesIO(pdf.content)).get_fields().items()}
    assert fields["customer__full_name"] == "Yara Test Customer"
    assert fields["approved__amount"] == "18,000.00"
    assert "Eighteen thousand" in fields["AmountInWords"]
    assert "Salary assignment" in fields["special_conditions"]

    # QC submission requires signed contracts
    r = client.post(f"{API}/applications/{app_id}/actions/submit_to_qc", json={"payload": {}}, headers=tokens["rm"])
    assert r.status_code == 400 and "signed" in r.json()["detail"].lower()
    for c in active:
        r = client.post(f"{API}/applications/{app_id}/contracts/{c['id']}/signed",
                        files={"file": (f"signed_{c['template_code']}.pdf", _pdf("signed"), "application/pdf")},
                        headers=tokens["rm"])
        assert r.status_code == 201, r.text
    r = client.post(f"{API}/applications/{app_id}/documents", data={"doc_type": "SALARY_ASSIGNMENT_ACK"},
                    files={"file": ("salary_assignment_ack.pdf", _pdf("Salary assignment acknowledged by employer"),
                                    "application/pdf")}, headers=tokens["rm"])
    assert r.status_code == 201
    r = client.post(f"{API}/applications/{app_id}/actions/submit_to_qc", json={"payload": {}}, headers=tokens["rm"])
    assert r.status_code == 200, r.text
    app = r.json()
    assert app["status"] == "PENDING_QC" and app["qc_status"] == "COMPLETED"
    items = app["qc_review"]["items"]
    assert any(i["category"] == "CONDITION" for i in items)
    assert all(i["status"] == "PASS" for i in items if i["category"] == "CONTRACT" and i["code"].startswith("SIGNED"))

    # QC cannot clear with open items; return then resubmit path
    r = client.post(f"{API}/applications/{app_id}/actions/qc_clear", json={"payload": {}}, headers=tokens["qc"])
    assert r.status_code == 400
    r = client.post(f"{API}/applications/{app_id}/actions/qc_return", json={"payload": {"notes": "KYC screening missing"}},
                    headers=tokens["qc"])
    assert r.json()["status"] == "QC_RETURNED"
    client.post(f"{API}/applications/{app_id}/documents", data={"doc_type": "KYC_SCREENING"},
                files={"file": ("kyc.pdf", _pdf("KYC"), "application/pdf")}, headers=tokens["rm"])
    r = client.post(f"{API}/applications/{app_id}/actions/submit_to_qc", json={"payload": {}}, headers=tokens["rm"])
    app = r.json()
    assert app["status"] == "PENDING_QC"
    for item in app["qc_review"]["items"]:
        if item["status"] != "PASS":
            r = client.put(f"{API}/applications/{app_id}/qc/items", headers=tokens["qc"],
                           json={"item_id": item["id"], "officer_status": "PASS", "officer_note": "Verified"})
            assert r.status_code == 200, r.text
    r = client.post(f"{API}/applications/{app_id}/actions/qc_clear", json={"payload": {}}, headers=tokens["qc"])
    assert r.status_code == 200 and r.json()["status"] == "PENDING_EXECUTION"

    r = client.post(f"{API}/applications/{app_id}/actions/execute", json={"payload": {}}, headers=tokens["ops"])
    assert r.status_code == 200, r.text
    app = r.json()
    assert app["status"] == "EXECUTED" and app["execution"]["loan_account_number"].startswith("LN")
    actions = [e["action"] for e in app["events"]]
    assert actions[:3] == ["create", "submit", "ai_review"] and actions[-1] == "execute"

    dash = client.get(f"{API}/dashboard", headers=tokens["hoc"]).json()
    assert dash["kpis"]["executed_count"] >= 1


def test_return_for_info_and_decline(client, tokens):
    pl = next(p for p in client.get(f"{API}/products", headers=tokens["sales"]).json() if p["code"] == "PL-STD")
    data = {**APPLICATION, "customer": {**APPLICATION["customer"], "national_id": "900100999", "date_of_birth": "1962-01-01"},
            "loan": {**APPLICATION["loan"], "amount": 90000, "tenor_months": 84}}
    app = client.post(f"{API}/applications", json={"product_id": pl["id"], "data": data}, headers=tokens["sales"]).json()
    r = client.post(f"{API}/applications/{app['id']}/actions/submit", json={"payload": {}}, headers=tokens["sales"])
    app = r.json()
    fails = {x["code"] for x in app["ai_overview"]["rule_results"] if x["status"] == "FAIL"}
    assert {"LIMIT_AMOUNT", "LIMIT_AGE_AT_MATURITY"} <= fails
    assert app["ai_overview"]["recommendation"] in ("REFER", "DECLINE")
    r = client.post(f"{API}/applications/{app['id']}/actions/return_for_info", json={"payload": {}}, headers=tokens["hoc"])
    assert r.status_code == 400  # notes required
    r = client.post(f"{API}/applications/{app['id']}/actions/return_for_info",
                    json={"payload": {"notes": "Provide guarantor details"}}, headers=tokens["hoc"])
    assert r.json()["status"] == "RETURNED_FOR_INFO"
    r = client.post(f"{API}/applications/{app['id']}/actions/submit", json={"payload": {}}, headers=tokens["sales"])
    assert r.json()["status"] == "PENDING_ASSIGNMENT"


def test_admin_and_permissions(client, tokens):
    assert client.get(f"{API}/admin/integrations", headers=tokens["rm"]).status_code == 403
    integ = client.get(f"{API}/admin/integrations", headers=tokens["admin"]).json()
    assert {i["key"] for i in integ} >= {"llm", "embeddings", "core_banking", "credit_bureau", "smtp", "storage"}
    r = client.put(f"{API}/admin/integrations/llm", headers=tokens["admin"],
                   json={"config": {"provider": "anthropic"}, "secrets": {"api_key": "sk-test-1234567890"}})
    body = r.json()
    assert body["secrets"]["api_key"]["is_set"] and "sk-test" not in str(body)
    client.put(f"{API}/admin/integrations/llm", headers=tokens["admin"], json={"config": {"provider": "offline"}})
    r = client.post(f"{API}/admin/integrations/storage/test", headers=tokens["admin"])
    assert r.json()["ok"]
    agents = client.get(f"{API}/admin/agents", headers=tokens["admin"]).json()
    assert agents["agents"]["credit_overview"]["model"] == "claude-opus-5-5"
    r = client.put(f"{API}/admin/agents/credit_overview", headers=tokens["admin"], json={"effort": "xhigh"})
    assert r.json()["effort"] == "xhigh"
    # Only Head of Credit manages products
    assert client.post(f"{API}/products", headers=tokens["admin"], json={"code": "X1", "name": "X"}).status_code == 403
    r = client.post(f"{API}/products", headers=tokens["hoc"], json={
        "code": "EDU-01", "name": "Education Loan", "category": "EDUCATION",
        "config": {"rules": [{"code": "R1", "description": "Bad", "expression": "metrics.dbr <"}]}})
    assert r.status_code == 422
    r = client.post(f"{API}/products", headers=tokens["hoc"], json={"code": "EDU-01", "name": "Education Loan"})
    assert r.status_code == 201
    r = client.post(f"{API}/knowledge/ask", headers=tokens["analyst"], json={"query": "What is the maximum DBR?"})
    assert "KB-" in r.json()["answer"]
    logs = client.get(f"{API}/admin/audit-logs", headers=tokens["admin"]).json()
    assert logs["total"] > 5


def test_workflow_settings_are_enforced(client, tokens):
    wf = client.get(f"{API}/admin/settings/workflow", headers=tokens["admin"]).json()
    try:
        r = client.put(f"{API}/admin/settings/workflow", headers=tokens["admin"],
                       json={"allow_originator_cancel": False, "require_ai_overview_before_assignment": True})
        assert r.status_code == 200, r.text
        pl = next(p for p in client.get(f"{API}/products", headers=tokens["rm"]).json() if p["code"] == "PL-STD")
        data = {**APPLICATION, "customer": {**APPLICATION["customer"], "national_id": "900100555"}}
        app = client.post(f"{API}/applications", json={"product_id": pl["id"], "data": data}, headers=tokens["rm"]).json()
        assert "cancel" not in {a["action"] for a in app["available_actions"]}
        r = client.post(f"{API}/applications/{app['id']}/actions/cancel", json={"payload": {"notes": "x"}}, headers=tokens["rm"])
        assert r.status_code == 403
        r = client.post(f"{API}/applications/{app['id']}/actions/cancel", json={"payload": {"notes": "Duplicate"}},
                        headers=tokens["admin"])
        assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    finally:
        client.put(f"{API}/admin/settings/workflow", headers=tokens["admin"],
                   json={k: wf[k] for k in ("allow_originator_cancel", "require_ai_overview_before_assignment")})
