"""Policy exceptions decided by the CCO, e-mails embedded in the credit study, and management reports."""
from datetime import timedelta
from email.message import EmailMessage

from tests.test_workflow_e2e import APPLICATION, _pdf

API = "/api/v1"


def _new_app(client, tokens, national_id: str, amount: float) -> dict:
    pl = next(p for p in client.get(f"{API}/products", headers=tokens["rm"]).json() if p["code"] == "PL-STD")
    data = {**APPLICATION, "customer": {**APPLICATION["customer"], "national_id": national_id},
            "loan": {**APPLICATION["loan"], "amount": amount}}
    app = client.post(f"{API}/applications", json={"product_id": pl["id"], "data": data}, headers=tokens["rm"]).json()
    r = client.post(f"{API}/applications/{app['id']}/actions/submit", json={"payload": {}}, headers=tokens["rm"])
    assert r.status_code == 200, r.text
    analysts = client.get(f"{API}/users/lookup", params={"role": "CREDIT_ANALYST"}, headers=tokens["hoc"]).json()
    analyst_id = next(a["id"] for a in analysts if a["email"] == "analyst@credexis.local")
    r = client.post(f"{API}/applications/{app['id']}/actions/assign", json={"payload": {"analyst_id": analyst_id}},
                    headers=tokens["hoc"])
    assert r.json()["status"] == "UNDER_ANALYSIS"
    return r.json()


def _eml() -> bytes:
    msg = EmailMessage()
    msg["Subject"] = "Re: Salary confirmation for Yara"
    msg["From"] = "HR Department <hr@employer.example>"
    msg["To"] = "Credit Analyst <analyst@bank.example>"
    msg["Cc"] = "rm@bank.example"
    msg["Date"] = "Mon, 07 Dec 2026 10:15:00 +0200"
    msg.set_content("Dear analyst,\n\nWe confirm the employee's net salary of 2,400 and permanent contract.\n\nRegards")
    msg.add_alternative("<html><body><p>Dear analyst,</p><p>We <b>confirm</b> the salary.</p>"
                        "<script>alert(1)</script></body></html>", subtype="html")
    msg.add_attachment(_pdf("Salary letter"), maintype="application", subtype="pdf", filename="salary_letter.pdf")
    msg.add_attachment(b"MZ\x90\x00", maintype="application", subtype="octet-stream", filename="tool.exe")
    return msg.as_bytes()


RECOMMEND = {"recommendation": "APPROVE_WITH_CONDITIONS", "ai_agreement": "PARTIALLY_AGREE",
             "comments": "Long-tenured public sector employee; amount above product maximum justified by salary.",
             "conditions": ["Salary assignment letter acknowledged by the employer"]}


def test_exceptions_and_correspondence(client, tokens):
    app = _new_app(client, tokens, "900200301", 80000)
    app_id = app["id"]
    terms = {"amount": 80000, "tenor_months": 60, "interest_rate": 7.5}
    assert app["can_edit_study"] is False  # the RM is not the analyst
    assert app["exception_authority"]["role"] == "CHIEF_CREDIT_OFFICER"

    # --- e-mails ---------------------------------------------------------------
    r = client.post(f"{API}/applications/{app_id}/emails/upload", headers=tokens["rm"],
                    files={"file": ("confirmation.eml", _eml(), "message/rfc822")})
    assert r.status_code == 403
    r = client.post(f"{API}/applications/{app_id}/emails/upload", headers=tokens["analyst"],
                    data={"analyst_note": "Employer confirms salary"},
                    files={"file": ("confirmation.eml", _eml(), "message/rfc822")})
    assert r.status_code == 201, r.text
    mail = r.json()
    assert mail["subject"] == "Re: Salary confirmation for Yara" and mail["source"] == "EML"
    assert mail["sender"] == "HR Department <hr@employer.example>" and "rm@bank.example" in mail["cc"]
    assert "net salary of 2,400" in mail["body_text"] and "<" not in mail["body_text"]
    assert mail["sent_at"].startswith("2026-12-07")
    saved = [a for a in mail["attachments"] if a["document_id"]]
    assert [a["filename"] for a in saved] == ["salary_letter.pdf"]
    assert any(a["filename"] == "tool.exe" and a.get("skipped") for a in mail["attachments"])
    r = client.post(f"{API}/applications/{app_id}/emails/upload", headers=tokens["analyst"],
                    files={"file": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 400

    r = client.post(f"{API}/applications/{app_id}/emails", headers=tokens["analyst"], json={
        "subject": "Branch visit notes", "sender": "rm@bank.example", "body_text": "Customer visited the branch.",
        "sent_at": "2026-12-06T09:00:00Z"})
    assert r.status_code == 201
    pasted = r.json()
    r = client.put(f"{API}/applications/{app_id}/emails/{pasted['id']}", headers=tokens["analyst"],
                   json={"include_in_study": False})
    assert r.json()["include_in_study"] is False

    detail = client.get(f"{API}/applications/{app_id}", headers=tokens["analyst"]).json()
    assert len(detail["emails"]) == 2 and detail["can_edit_study"] is True
    assert {d["doc_type"] for d in detail["documents"]} >= {"EMAIL", "EMAIL_ATTACHMENT"}

    # --- exceptions -----------------------------------------------------------------
    r = client.post(f"{API}/applications/{app_id}/actions/recommend", headers=tokens["analyst"],
                    json={"payload": {**RECOMMEND, "proposed_terms": terms}})
    assert r.status_code == 400 and "Request an exception" in r.json()["detail"]

    ex = client.get(f"{API}/applications/{app_id}/exceptions", params=terms, headers=tokens["analyst"]).json()
    hard = [s for s in ex["suggestions"] if s["severity"] == "HARD"]
    assert any(s["rule_code"] == "LIMIT_AMOUNT" for s in hard)

    body = {**hard[0], "justification": "Too short"}
    assert client.post(f"{API}/applications/{app_id}/exceptions", json=body, headers=tokens["analyst"]).status_code == 400
    assert client.post(f"{API}/applications/{app_id}/exceptions", headers=tokens["rm"],
                       json={**hard[0], "justification": "x" * 30}).status_code == 403
    created = []
    for s in hard:
        r = client.post(f"{API}/applications/{app_id}/exceptions", headers=tokens["analyst"], json={
            **s, "justification": "Twenty years of service; salary confirmed by the employer by e-mail.",
            "mitigants": "Salary assignment", "supporting_email_ids": [mail["id"], 99999]})
        assert r.status_code == 201, r.text
        assert r.json()["status"] == "PENDING" and r.json()["supporting_email_ids"] == [mail["id"]]
        created.append(r.json())
    r = client.post(f"{API}/applications/{app_id}/exceptions", headers=tokens["analyst"],
                    json={**hard[0], "justification": "Duplicate request for the same rule."})
    assert r.status_code == 400

    # The CCO sees the file in the work queue while the exception is pending
    queue = client.get(f"{API}/applications", params={"scope": "queue"}, headers=tokens["cco"]).json()
    assert any(a["id"] == app_id for a in queue["items"])

    # An e-mail that supports an exception cannot be removed
    assert client.delete(f"{API}/applications/{app_id}/emails/{mail['id']}",
                         headers=tokens["analyst"]).status_code == 409
    assert client.delete(f"{API}/applications/{app_id}/emails/{pasted['id']}",
                         headers=tokens["analyst"]).status_code == 200

    r = client.post(f"{API}/applications/{app_id}/actions/recommend", headers=tokens["analyst"],
                    json={"payload": {**RECOMMEND, "proposed_terms": terms}})
    assert r.status_code == 200, r.text
    review = r.json()["analyst_review"]
    assert review["embedded_email_ids"] == [mail["id"]]
    assert set(review["exception_ids"]) == {c["id"] for c in created}

    r = client.post(f"{API}/applications/{app_id}/actions/approve", json={"payload": {}}, headers=tokens["cco"])
    assert r.status_code == 400 and "awaiting a decision" in r.json()["detail"]

    first = created[0]
    url = f"{API}/applications/{app_id}/exceptions/{first['id']}/decision"
    assert client.post(url, json={"decision": "APPROVED"}, headers=tokens["hoc"]).status_code == 403
    assert client.post(url, json={"decision": "REJECTED"}, headers=tokens["cco"]).status_code == 400  # reason needed
    for c in created:
        r = client.post(f"{API}/applications/{app_id}/exceptions/{c['id']}/decision", headers=tokens["cco"],
                        json={"decision": "APPROVED", "notes": "Accepted on the strength of the employer letter",
                              "conditions": ["Employer salary letter dated within 30 days"]})
        assert r.status_code == 200 and r.json()["status"] == "APPROVED"
    assert client.post(url, json={"decision": "REJECTED", "notes": "x"}, headers=tokens["cco"]).status_code == 400

    r = client.post(f"{API}/applications/{app_id}/actions/approve", json={"payload": {}}, headers=tokens["cco"])
    assert r.status_code == 200, r.text
    approval = r.json()["approval"]
    assert set(approval["exception_ids"]) == {c["id"] for c in created}
    assert "Employer salary letter dated within 30 days" in approval["conditions"]
    actions = [e["action"] for e in r.json()["events"]]
    assert {"email_embedded", "exception_requested", "exception_approved"} <= set(actions)

    # --- reports ----------------------------------------------------------------------------
    assert client.get(f"{API}/reports/summary", headers=tokens["rm"]).status_code == 403
    rows = client.get(f"{API}/reports/approved", headers=tokens["hoc"]).json()["items"]
    row = next(x for x in rows if x["id"] == app_id)
    assert row["approved_amount"] == 80000 and row["exceptions"] == len(created)
    exc_rows = client.get(f"{API}/reports/exceptions", params={"status": "APPROVED"}, headers=tokens["cco"]).json()
    assert sum(1 for x in exc_rows["items"] if x["id"] == app_id) == len(created)
    csv = client.get(f"{API}/reports/exceptions", params={"format": "csv"}, headers=tokens["auditor"]
                     if "auditor" in tokens else tokens["hoc"])
    assert csv.status_code == 200 and csv.content.startswith(b"\xef\xbb\xbfReference,Customer")
    assert "attachment" in csv.headers["content-disposition"]


def test_rejected_exception_blocks_approval_then_decline(client, tokens):
    app = _new_app(client, tokens, "900200302", 80000)
    app_id = app["id"]
    terms = {"amount": 80000, "tenor_months": 60, "interest_rate": 7.5}
    hard = [s for s in client.get(f"{API}/applications/{app_id}/exceptions", params=terms,
                                  headers=tokens["analyst"]).json()["suggestions"] if s["severity"] == "HARD"]
    exc = client.post(f"{API}/applications/{app_id}/exceptions", headers=tokens["analyst"], json={
        **hard[0], "justification": "Customer requests a higher amount for renovation works."}).json()
    r = client.post(f"{API}/applications/{app_id}/exceptions/{exc['id']}/decision", headers=tokens["cco"],
                    json={"decision": "REJECTED", "notes": "Amount not supported by income"})
    assert r.json()["status"] == "REJECTED"
    r = client.post(f"{API}/applications/{app_id}/actions/recommend", headers=tokens["analyst"],
                    json={"payload": {**RECOMMEND, "proposed_terms": terms}})
    assert r.status_code == 400 and "rejected" in r.json()["detail"]
    # Withdrawing a decided exception is refused; a new pending one can be withdrawn
    assert client.post(f"{API}/applications/{app_id}/exceptions/{exc['id']}/withdraw",
                       headers=tokens["analyst"]).status_code == 400
    r = client.post(f"{API}/applications/{app_id}/actions/recommend", headers=tokens["analyst"], json={"payload": {
        **RECOMMEND, "recommendation": "DECLINE", "proposed_terms": terms}})
    assert r.status_code == 200, r.text
    r = client.post(f"{API}/applications/{app_id}/actions/decline", headers=tokens["cco"],
                    json={"payload": {"notes": "Amount exceeds the product maximum and repayment capacity."}})
    assert r.json()["status"] == "REJECTED"
    rows = client.get(f"{API}/reports/declined", headers=tokens["hoc"]).json()["items"]
    row = next(x for x in rows if x["id"] == app_id)
    assert "repayment capacity" in row["reason"] and "Loan amount" in row["policy_breaches"]
    summary = client.get(f"{API}/reports/summary", headers=tokens["hoc"]).json()
    assert summary["kpis"]["declined"] >= 1 and summary["kpis"]["exceptions_rejected"] >= 1


def test_past_due_and_delayed_reports(client, tokens):
    from app.core.database import SessionLocal, utcnow
    from app.models import LoanApplication

    a1 = _new_app(client, tokens, "900200303", 15000)
    a2 = _new_app(client, tokens, "900200304", 12000)
    db = SessionLocal()
    try:
        booked = []
        for i in range(12):  # book a small portfolio directly
            app = db.get(LoanApplication, a1["id"]) if i == 0 else None
            if app is None:
                src = db.get(LoanApplication, a1["id"])
                app = LoanApplication(reference=f"RPT-{i:04d}", status="EXECUTED", product_id=src.product_id,
                                      product_code=src.product_code, product_snapshot=src.product_snapshot,
                                      customer_name=f"Portfolio customer {i}", requested_amount=10000,
                                      created_by_id=src.created_by_id, branch=src.branch, data=src.data)
                db.add(app)
            app.status, app.executed_at, app.decided_at = "EXECUTED", utcnow() - timedelta(days=200), utcnow()
            app.approval = {"decision": "APPROVED", "terms": {"amount": 10000, "tenor_months": 36, "interest_rate": 8}}
            app.metrics = {"installment": 313.36}
            app.execution = {"loan_account_number": f"LN9{i:09d}", "disbursed_amount": 9900,
                             "disbursement_date": (utcnow() - timedelta(days=200)).date().isoformat()}
            booked.append(app)
        # a2 has waited in analysis longer than the SLA
        db.get(LoanApplication, a2["id"]).stage_entered_at = utcnow() - timedelta(hours=100)
        db.commit()
    finally:
        db.close()

    r = client.post(f"{API}/reports/past-due/refresh", headers=tokens["rm"])
    assert r.status_code == 403
    r = client.post(f"{API}/reports/past-due/refresh", headers=tokens["ops"])
    assert r.status_code == 200
    state = client.get(f"{API}/reports/past-due", headers=tokens["hoc"]).json()
    assert state["performance_sync"]["status"] == "COMPLETED" and state["performance_sync"]["loans"] >= 12
    assert state["items"], "the simulator flags part of the book as past due"
    assert all(x["days_past_due"] > 0 for x in state["items"])
    bucket = state["items"][0]["bucket"]
    only = client.get(f"{API}/reports/past-due", params={"bucket": bucket}, headers=tokens["hoc"]).json()["items"]
    assert only and all(x["bucket"] == bucket for x in only)

    delayed = client.get(f"{API}/reports/delayed", headers=tokens["hoc"]).json()["items"]
    row = next(x for x in delayed if x["id"] == a2["id"])
    assert row["hours_over_sla"] > 70 and row["owner"]

    summary = client.get(f"{API}/reports/summary", headers=tokens["cco"]).json()
    k = summary["kpis"]
    assert k["loans_on_book"] >= 12 and k["past_due"] == sum(b["count"] for b in summary["arrears_buckets"])
    assert k["delayed"] >= 1 and summary["by_product"] and summary["monthly"]
    opts = client.get(f"{API}/reports/options", headers=tokens["hoc"]).json()
    assert "PL-STD" in opts["products"] and opts["dpd_buckets"][-1] == "91+ days"
    bad = client.get(f"{API}/reports/approved", params={"date_from": "2026-12-31", "date_to": "2026-01-01"},
                     headers=tokens["hoc"])
    assert bad.status_code == 400
