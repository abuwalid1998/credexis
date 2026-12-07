"""Populate a running Credexis instance with demo applications at every workflow stage.

Usage:  python scripts/demo_flow.py [--base http://localhost:8080] [--password Demo@2026]

It signs in as the seeded demo users and drives applications through the real API,
so the AI agents, rule engine, contract engine and QC pre-check all run as in production.
"""
from __future__ import annotations

import argparse
import io
import sys
import time

import httpx


def pdf(text: str) -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 720, text)
    c.save()
    return buf.getvalue()


def eml(subject: str, sender: str, body: str, attachment: str | None = None) -> bytes:
    from email.message import EmailMessage
    from email.utils import format_datetime
    from datetime import datetime, timedelta, timezone

    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, sender, "Credit Analyst <analyst@yourbank.example>"
    msg["Date"] = format_datetime(datetime.now(timezone.utc) - timedelta(hours=5))
    msg.set_content(body)
    if attachment:
        msg.add_attachment(pdf(attachment), maintype="application", subtype="pdf", filename=f"{attachment.lower().replace(' ', '_')}.pdf")
    return msg.as_bytes()


def person(name, nid, dob, employer, title, salary, start, amount, tenor, purpose, *, transfer=True, obligations=0,
           cards=0, marital="MARRIED", city="Capital", emp="PUBLIC_SECTOR"):
    return {
        "customer": {"full_name": name, "national_id": nid, "date_of_birth": dob, "mobile": "+000 599 000 000",
                     "email": f"{name.split()[0].lower()}@example.com", "marital_status": marital, "dependents": 2,
                     "address": "12 Olive Street", "city": city, "nationality": "National", "id_expiry_date": "2031-06-30"},
        "employment": {"employment_type": emp, "employer_name": employer, "job_title": title,
                       "employment_start_date": start, "monthly_net_salary": salary, "salary_transfer": transfer},
        "financials": {"existing_monthly_obligations": obligations, "credit_card_limits": cards, "other_monthly_income": 0},
        "loan": {"amount": amount, "tenor_months": tenor, "purpose": purpose, "disbursement_account": "0012-004521-001"},
        "collateral": [], "guarantors": [], "extra": {},
    }


class Demo:
    def __init__(self, base: str, password: str):
        self.c = httpx.Client(base_url=base.rstrip("/") + "/api/v1", timeout=300)
        self.password = password
        self.tokens: dict[str, dict] = {}

    def h(self, who: str) -> dict:
        if who not in self.tokens:
            r = self.c.post("/auth/login", json={"email": f"{who}@credexis.local", "password": self.password})
            r.raise_for_status()
            self.tokens[who] = {"Authorization": f"Bearer {r.json()['access_token']}"}
        return self.tokens[who]

    def act(self, who, app_id, action, payload=None):
        r = self.c.post(f"/applications/{app_id}/actions/{action}", json={"payload": payload or {}}, headers=self.h(who))
        if r.status_code >= 400:
            sys.exit(f"{action} failed for #{app_id}: {r.text}")
        return self.wait(who, app_id)

    def wait(self, who, app_id, timeout=600):
        """Agents run in the background (Celery or threads); wait until none is pending."""
        deadline = time.time() + timeout
        while True:
            app = self.c.get(f"/applications/{app_id}", headers=self.h(who)).json()
            busy = [k for k in ("ai_overview_status", "contracts_status", "qc_status") if app.get(k) in ("PENDING", "RUNNING")]
            if not busy or time.time() > deadline:
                return app
            time.sleep(1.5)

    def upload(self, who, app_id, doc_type, name=None):
        r = self.c.post(f"/applications/{app_id}/documents", data={"doc_type": doc_type},
                        files={"file": (name or f"{doc_type.lower()}.pdf", pdf(doc_type), "application/pdf")}, headers=self.h(who))
        r.raise_for_status()

    def create(self, who, product_code, data):
        prod = next(p for p in self.c.get("/products", headers=self.h(who)).json() if p["code"] == product_code)
        r = self.c.post("/applications", json={"product_id": prod["id"], "data": data}, headers=self.h(who))
        r.raise_for_status()
        app = r.json()
        for d in app["document_checklist"]:
            if d["mandatory"] and d["stage"] == "APPLICATION" and not d["provided"]:
                self.upload(who, app["id"], d["code"])
        return app

    def add_email(self, aid, subject, sender, body, note=None, attachment=None):
        r = self.c.post(f"/applications/{aid}/emails/upload", headers=self.h("analyst"), data={"analyst_note": note or ""},
                        files={"file": (f"{subject[:40]}.eml", eml(subject, sender, body, attachment), "message/rfc822")})
        r.raise_for_status()
        return r.json()

    def request_exceptions(self, aid, terms, justification, email_ids=()):
        ex = self.c.get(f"/applications/{aid}/exceptions", params=terms, headers=self.h("analyst")).json()
        out = []
        for s in ex["suggestions"]:
            if s["severity"] != "HARD":
                continue
            r = self.c.post(f"/applications/{aid}/exceptions", headers=self.h("analyst"), json={
                **s, "justification": justification, "mitigants": "Salary assignment and life insurance assigned to the bank",
                "supporting_email_ids": list(email_ids)})
            r.raise_for_status()
            out.append(r.json())
        return out

    def to_stage(self, who, product, data, stage, terms=None, conditions=None, emails=(), exception_note=None,
                 decide_exceptions=True, decline=None, disbursed_days_ago=0):
        app = self.create(who, product, data)
        aid = app["id"]
        if stage == "DRAFT":
            return app
        app = self.act(who, aid, "submit")
        if stage == "PENDING_ASSIGNMENT":
            return app
        analyst = next(a for a in self.c.get("/users/lookup", params={"role": "CREDIT_ANALYST"}, headers=self.h("hoc")).json()
                       if a["email"] == "analyst@credexis.local")
        app = self.act("hoc", aid, "assign", {"analyst_id": analyst["id"], "notes": "Please review against the retail policy."})
        if stage == "UNDER_ANALYSIS":
            return app
        ov = app["ai_overview"] or {}
        terms = terms or {"amount": data["loan"]["amount"], "tenor_months": data["loan"]["tenor_months"],
                          "interest_rate": app["metrics"]["interest_rate"]}
        email_ids = [self.add_email(aid, *e)["id"] for e in emails]
        exceptions = self.request_exceptions(aid, terms, exception_note, email_ids) if exception_note else []
        if stage == "UNDER_ANALYSIS_WITH_STUDY":
            return self.wait("analyst", aid)
        if decline:
            app = self.act("analyst", aid, "recommend", {
                "recommendation": "DECLINE", "comments": decline, "proposed_terms": terms, "ai_agreement": "AGREE"})
            approver = {"CHIEF_CREDIT_OFFICER": "cco", "HEAD_OF_CREDIT": "hoc"}[app["approver_role"]]
            return self.act(approver, aid, "decline", {"notes": decline})
        app = self.act("analyst", aid, "recommend", {
            "recommendation": "APPROVE_WITH_CONDITIONS",
            "comments": "Stable employment and repayment capacity within the DBR limit. Bureau record is clean; "
                        "the conditions below mitigate the residual risks identified in the AI overview.",
            "proposed_terms": terms,
            "conditions": conditions or (ov.get("suggested_conditions") or [])[:3], "ai_agreement": "AGREE"})
        if decide_exceptions:
            for e in exceptions:
                self.c.post(f"/applications/{aid}/exceptions/{e['id']}/decision", headers=self.h("cco"), json={
                    "decision": "APPROVED", "notes": "Accepted given length of service and the salary assignment.",
                    "conditions": ["Life insurance policy assigned to the bank before disbursement"]}).raise_for_status()
        if stage == "PENDING_APPROVAL":
            return self.wait("analyst", aid)
        approver = {"CHIEF_CREDIT_OFFICER": "cco", "HEAD_OF_CREDIT": "hoc"}[app["approver_role"]]
        app = self.act(approver, aid, "approve", {"notes": "Approved as recommended."})
        if stage == "CONTRACT_PREPARATION":
            return app
        for c in app["contracts"]:
            if c["status"] != "SUPERSEDED" and c["requires_signature"]:
                self.c.post(f"/applications/{aid}/contracts/{c['id']}/signed", headers=self.h(who),
                            files={"file": (f"signed_{c['template_code'].lower()}.pdf", pdf("Signed"), "application/pdf")}).raise_for_status()
        self.upload(who, aid, "KYC_SCREENING", "kyc_screening.pdf")
        app = self.act(who, aid, "submit_to_qc")
        if stage == "PENDING_QC":
            return app
        for item in app["qc_review"]["items"]:
            if item["status"] != "PASS":
                self.c.put(f"/applications/{aid}/qc/items", headers=self.h("qc"),
                           json={"item_id": item["id"], "officer_status": "PASS", "officer_note": "Verified against original"}).raise_for_status()
        app = self.act("qc", aid, "qc_clear", {"notes": "File complete."})
        if stage == "PENDING_EXECUTION":
            return app
        from datetime import date, timedelta

        return self.act("ops", aid, "execute", {"notes": "Disbursed to salary account.",
                                               "disbursement_date": (date.today() - timedelta(days=disbursed_days_ago)).isoformat()})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8080")
    ap.add_argument("--password", default="Demo@2026")
    a = ap.parse_args()
    d = Demo(a.base, a.password)
    plan = [
        ("rm", "PL-STD", person("Yara Haddad", "900100201", "1990-02-15", "Ministry of Health", "Pharmacist", 2400, "2015-03-01", 20000, 60, "Home renovation", transfer=False, obligations=150, cards=2000), "EXECUTED"),
        ("rm", "PL-STD", person("Omar Khalil", "900100209", "1985-07-02", "National Telecom Co.", "Network Engineer", 3100, "2012-09-01", 25000, 72, "Wedding expenses", emp="PRIVATE_SECTOR", obligations=300), "PENDING_QC"),
        ("sales", "PL-STD", person("Lina Saeed", "900100211", "1993-11-20", "City Hospital", "Nurse", 1650, "2018-01-15", 12000, 48, "Education", marital="SINGLE"), "UNDER_ANALYSIS"),
        ("care", "PL-STD", person("Sami Nasser", "900100213", "1979-04-09", "Ministry of Education", "Teacher", 1450, "2004-09-01", 15000, 60, "Debt consolidation", obligations=420, cards=3000), "PENDING_ASSIGNMENT"),
        ("rm", "PL-STD", person("Hadi Mansour", "900100205", "1988-12-01", "Regional Water Authority", "Accountant", 2800, "2011-05-01", 30000, 60, "Car purchase"), "PENDING_APPROVAL"),
        ("rm", "PL-STD", person("Maya Odeh", "900100217", "1995-03-30", "Global Relief NGO", "Program Officer", 2100, "2020-02-01", 9000, 36, "Medical expenses", emp="NGO", marital="SINGLE"), "CONTRACT_PREPARATION"),
        ("sales", "PL-STD", person("Karim Aziz", "900100219", "1991-06-18", "Ministry of Finance", "Auditor", 2600, "2016-10-01", 18000, 60, "Home furniture"), "DRAFT"),
    ]
    hr = ("Re: Employment and salary confirmation", "HR Department <hr@employer.example>",
          "Dear Credit Department,\n\nWe confirm that the employee holds a permanent contract with us and that the "
          "monthly net salary stated in the application is correct. We will honour the salary assignment letter once "
          "signed.\n\nKind regards,\nHuman Resources", "Employer confirms permanent contract and salary", "Salary letter")
    rm_note = ("Customer visit - additional income", "Relationship Manager <rm@yourbank.example>",
               "Met the customer at the branch today. He also receives a monthly rental income of about 600 from an "
               "apartment he owns; lease contract to follow. He asked for the full amount to settle a car loan at "
               "another bank.", "Additional rental income not in the application")
    plan += [
        ("rm", "PL-STD", person("Rami Darwish", "900100221", "1982-08-14", "Ministry of Interior", "Senior Officer", 3400, "2006-04-01", 80000, 84, "Settle external car loan", obligations=250),
         "PENDING_APPROVAL", {"emails": [hr, rm_note], "decide_exceptions": False,
                              "exception_note": "Twenty years of public service; employer confirms permanent contract and salary by e-mail. The facility consolidates an external car loan, so total obligations fall after disbursement."}),
        ("sales", "PL-STD", person("Nour Fares", "900100223", "1987-01-25", "Retail Stores Ltd.", "Store Supervisor", 1300, "2019-06-01", 24000, 60, "Furniture", emp="PRIVATE_SECTOR", obligations=380), "DECLINE",
         {"decline": "Repayment capacity is insufficient: the debt burden ratio at the requested terms exceeds the policy limit and the customer has no domiciled salary."}),
        ("sales", "PL-STD", person("Hala Yousef", "900100225", "1989-09-12", "Central Statistics Bureau", "Data Analyst", 2300, "2014-02-01", 16000, 60, "Home appliances", marital="SINGLE"), "UNDER_ANALYSIS_WITH_STUDY",
         {"emails": [hr]}),
    ]
    for i, (name, nid, emp) in enumerate([("Tariq Bishara", "900100302", "Ministry of Justice"), ("Dana Hourani", "900100229", "Public Transport Authority"),
                                          ("Fadi Jaber", "900100231", "National Library"), ("Reem Khoury", "900100305", "Ministry of Agriculture"),
                                          ("Ziad Qasem", "900100310", "Civil Defence")]):
        plan.append(("rm", "PL-STD", person(name, nid, "1986-05-10", emp, "Officer", 2200 + i * 150, "2010-01-01", 10000 + i * 2500, 48, "Personal needs"), "EXECUTED",
                     {"disbursed_days_ago": 60 + i * 55}))
    for row in plan:
        who, product, data, stage = row[:4]
        opts = row[4] if len(row) > 4 else {}
        app = d.to_stage(who, product, data, stage, **opts)
        print(f"{app['reference']}  {data['customer']['full_name']:<16} -> {app['status']}")


if __name__ == "__main__":
    main()
