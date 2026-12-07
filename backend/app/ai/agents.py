"""The Credexis AI agents.

* Credit Overview Agent - reviews a newly submitted application against the
  product policy and the bank's credit policy (RAG) and writes the credit
  overview for the analyst.
* Contract Agent - after final approval, selects the contract templates by
  rule, drafts the special-conditions clauses and fills the PDF contracts.
* QC Agent - when signed contracts are submitted, pre-reviews approval
  conditions, contracts and documents for Credit Quality Control.
* Policy Assistant - answers ad-hoc credit policy questions with citations.

Every agent has a deterministic path, used when no LLM is configured or the
LLM call fails, so the workflow never blocks on AI availability.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from app.ai import rag
from app.ai.llm import AgentOutcome, LLMError, ToolDef, get_provider
from app.core.database import utcnow
from app.integrations.clients import CoreBankingClient, CreditBureauClient, IntegrationError
from app.models import AgentRun, LoanApplication
from app.services import contract_engine
from app.services.calculators import compute_metrics
from app.services.policy_engine import _n, build_context, document_checklist, evaluate_rules, summarize_rules
from app.services.settings_service import get_agent_settings, get_setting

log = logging.getLogger(__name__)


# ---------------------------------------------------------------- utilities ---

class _Run:
    """Context manager that records an AgentRun (audit trail of AI activity)."""

    def __init__(self, db: Session, agent: str, application_id: int | None):
        self.db = db
        self.row = AgentRun(application_id=application_id, agent=agent, status="RUNNING", trace=[])
        db.add(self.row)
        db.commit()

    def finish(self, mode: str, outcome: AgentOutcome | None = None, error: str | None = None, extra_trace=None):
        r = self.row
        r.mode = mode
        r.status = "COMPLETED"
        r.finished_at = utcnow()
        r.error = error
        trace = []
        if outcome:
            r.provider, r.model = outcome.provider, outcome.model
            r.input_tokens, r.output_tokens = outcome.input_tokens, outcome.output_tokens
            trace.extend(outcome.trace)
        trace.extend(extra_trace or [])
        r.trace = trace

    def fail(self, error: str):
        self.row.status, self.row.error, self.row.finished_at = "FAILED", error[:4000], utcnow()


def _agent_enabled(db: Session, key: str):
    s = get_agent_settings(db, key)
    provider, default_model = get_provider(db)
    if not s.get("enabled", True):
        provider = None
    return s, provider, (s.get("model") or default_model)


def _citation_collector():
    store: dict[str, dict[str, Any]] = {}

    def search(db: Session, query: str, product_code: str | None, top_k: int | None = None) -> list[dict[str, Any]]:
        try:
            with db.begin_nested():  # a failed query must not poison the outer transaction
                hits = rag.search(db, query, product_code, top_k)
        except Exception as exc:  # noqa: BLE001 - retrieval outage degrades to "no passages"
            log.exception("Policy search failed for %r", query)
            store.setdefault("_error", {"error": f"Policy search unavailable: {exc}"[:300]})
            return []
        for h in hits:
            store.setdefault(h["ref"], {k: h[k] for k in ("ref", "document_id", "document_title", "version",
                                                         "heading", "content", "score")})
        return hits

    return store, search


def _app_view(app: LoanApplication) -> dict[str, Any]:
    d = app.data or {}
    return {
        "reference": app.reference, "status": app.status, "product_code": app.product_code,
        "product_name": (app.product_snapshot or {}).get("name"), "currency": app.currency,
        "branch": app.branch, "channel": app.channel,
        "customer": d.get("customer"), "employment": d.get("employment"), "financials": d.get("financials"),
        "loan_request": d.get("loan"), "collateral": d.get("collateral"), "guarantors": d.get("guarantors"),
        "additional_fields": d.get("extra"),
        "documents": [{"id": doc.id, "type": doc.doc_type, "filename": doc.filename, "category": doc.category}
                      for doc in app.documents],
        "originator_notes": d.get("notes"),
    }


# ---------------------------------------------------- credit overview agent ---

OVERVIEW_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["executive_summary", "recommendation", "risk_rating", "applicant_profile", "repayment_capacity",
                 "collateral_assessment", "strengths", "risks", "policy_findings", "suggested_conditions",
                 "missing_information"],
    "properties": {
        "executive_summary": {"type": "string", "description": "4-8 sentence overview of the request and key findings."},
        "recommendation": {"type": "string", "enum": ["APPROVE", "APPROVE_WITH_CONDITIONS", "REFER", "DECLINE"]},
        "risk_rating": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH"]},
        "applicant_profile": {"type": "string"},
        "repayment_capacity": {"type": "string"},
        "collateral_assessment": {"type": "string"},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "risks": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["description", "severity", "mitigant"],
            "properties": {"description": {"type": "string"}, "severity": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH"]},
                           "mitigant": {"type": "string"}}}},
        "policy_findings": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["topic", "status", "detail", "citation"],
            "properties": {"topic": {"type": "string"},
                           "status": {"type": "string", "enum": ["COMPLIANT", "BREACH", "EXCEPTION_REQUIRED",
                                                                  "NEEDS_REVIEW", "NOT_APPLICABLE"]},
                           "detail": {"type": "string"},
                           "citation": {"type": "string", "description": "KB reference like KB-3#12, or empty"}}}},
        "suggested_conditions": {"type": "array", "items": {"type": "string"}},
        "missing_information": {"type": "array", "items": {"type": "string"}},
    },
}

_EMPTY = {"type": "object", "additionalProperties": False, "properties": {}}

OVERVIEW_TOOLS = [
    ToolDef("get_application", "Returns the full loan application: customer, employment, financials, requested loan, "
            "collateral, guarantors and uploaded documents.", _EMPTY),
    ToolDef("get_product_policy", "Returns the product's configured limits, pricing, collateral and guarantor policy, "
            "eligibility rules, required documents and the product policy summary.", _EMPTY),
    ToolDef("calculate_affordability", "Deterministic affordability metrics (installment, DBR, LTV, age at maturity, "
            "disposable income). Optionally pass alternative terms to test a counter-offer scenario.",
            {"type": "object", "additionalProperties": False, "properties": {
                "amount": {"type": "number"}, "tenor_months": {"type": "integer"}, "interest_rate": {"type": "number"}}}),
    ToolDef("evaluate_policy_rules", "Runs the product's rule engine and document checklist. Returns PASS/FAIL per rule.",
            _EMPTY),
    ToolDef("get_customer_exposure", "Existing relationship and exposure from the core banking system.", _EMPTY),
    ToolDef("get_credit_bureau_report", "Credit bureau score, external obligations and delinquencies.", _EMPTY),
    ToolDef("search_credit_policy", "Semantic search over the bank's credit policy and product policy documents. "
            "Returns passages with references like KB-3#12 to cite.",
            {"type": "object", "additionalProperties": False, "required": ["query"],
             "properties": {"query": {"type": "string"}, "top_k": {"type": "integer"}}}),
    ToolDef("submit_credit_overview", "Submit the final credit overview. Call exactly once, at the end.",
            OVERVIEW_SCHEMA, strict=True),
]


def _fetch_external(db: Session, app: LoanApplication) -> tuple[dict, dict]:
    data = dict(app.data or {})
    cust = data.get("customer") or {}
    exposure, bureau = data.get("exposure") or {}, data.get("bureau") or {}
    try:
        exposure = CoreBankingClient(db).customer_exposure(cust.get("national_id"), app.cif)
    except IntegrationError as exc:
        exposure = {"error": str(exc)}
    try:
        bureau = CreditBureauClient(db).report(cust.get("national_id"), cust.get("full_name"))
    except IntegrationError as exc:
        bureau = {"error": str(exc)}
    data["exposure"], data["bureau"] = exposure, bureau
    app.data = data
    return exposure, bureau


def _fmt(n: Any, cur: str = "") -> str:
    if n is None:
        return "n/a"
    return f"{cur + ' ' if cur else ''}{float(n):,.2f}"


def deterministic_overview(db: Session, app: LoanApplication, ctx: dict, rules: list, docs: list,
                           exposure: dict, bureau: dict, search) -> dict[str, Any]:
    m = ctx["metrics"]
    cfg = (app.product_snapshot or {}).get("config") or {}
    lim = cfg.get("limits") or {}
    cur = app.currency
    cust, emp = ctx["customer"], ctx["employment"]
    hard = [r for r in rules if r["status"] == "FAIL" and r["severity"] == "HARD"]
    soft = [r for r in rules if r["status"] == "FAIL" and r["severity"] == "SOFT"]
    insufficient = [r for r in rules if r["status"] in ("INSUFFICIENT_DATA", "ERROR")]
    missing_docs = [d for d in docs if d["mandatory"] and not d["provided"]]

    score = 0
    dbr = m.get("dbr")
    if dbr is not None and lim.get("max_dbr"):
        score += 2 if dbr > lim["max_dbr"] else 1 if dbr > lim["max_dbr"] * 0.85 else 0
    grade = bureau.get("grade")
    score += {"A": 0, "B": 0, "C": 1, "D": 3}.get(grade, 1)
    score += min(len(hard), 3) + (1 if bureau.get("delinquencies_24m") else 0)
    score += 1 if (exposure.get("max_days_past_due_12m") or 0) > 0 else 0
    risk = "LOW" if score <= 1 else "MEDIUM" if score <= 3 else "HIGH"

    if len(hard) >= 3 or grade == "D":
        rec = "DECLINE"
    elif hard or insufficient:
        rec = "REFER"
    elif soft or missing_docs or cfg.get("default_conditions") or risk != "LOW":
        rec = "APPROVE_WITH_CONDITIONS"
    else:
        rec = "APPROVE"

    strengths, risks = [], []
    if dbr is not None and lim.get("max_dbr") and dbr <= lim["max_dbr"] * 0.7:
        strengths.append(f"Comfortable debt burden ratio of {dbr:.2f}% against a {lim['max_dbr']:.2f}% limit.")
    if (m.get("employment_months") or 0) >= 36:
        strengths.append(f"Stable employment: {m['employment_months']} months with {emp.get('employer_name') or 'current employer'}.")
    if emp.get("salary_transfer"):
        strengths.append("Salary is (or will be) domiciled with the bank.")
    if grade in ("A", "B"):
        strengths.append(f"Good bureau standing: score {bureau.get('score')} (grade {grade}).")
    if m.get("ltv") is not None and lim.get("max_ltv") and m["ltv"] <= lim["max_ltv"]:
        strengths.append(f"Collateral cover adequate: LTV {m['ltv']:.2f}% within {lim['max_ltv']:.2f}% limit.")
    for r in hard + soft:
        risks.append({"description": f"{r['description']}: actual {r['actual']} vs limit {r['limit']}.",
                      "severity": "HIGH" if r["severity"] == "HARD" else "MEDIUM",
                      "mitigant": "Requires policy exception approval by the approving authority." if r["severity"] == "HARD"
                      else "Consider pricing/terms adjustment or additional security."})
    if bureau.get("delinquencies_24m"):
        risks.append({"description": f"{bureau['delinquencies_24m']} delinquency record(s) in the last 24 months.",
                      "severity": "MEDIUM", "mitigant": "Obtain explanation and evidence of settlement."})
    declared = float((ctx["financials"] or {}).get("existing_monthly_obligations") or 0)
    core_inst = float(exposure.get("total_monthly_installments") or 0)
    ext_inst = float(bureau.get("external_monthly_obligations") or 0)
    if core_inst + ext_inst > declared + 1:
        risks.append({"description": f"Declared obligations ({_fmt(declared, cur)}) are lower than obligations on record "
                                     f"(core banking {_fmt(core_inst, cur)} + bureau {_fmt(ext_inst, cur)}).",
                      "severity": "MEDIUM", "mitigant": "Analyst to reconcile obligations and recompute DBR."})
    if (exposure.get("max_days_past_due_12m") or 0) > 0:
        risks.append({"description": f"Internal facilities show up to {exposure['max_days_past_due_12m']} days past due in 12 months.",
                      "severity": "MEDIUM", "mitigant": "Review repayment history with the branch."})

    findings = []
    topic_queries = {
        "LIMIT_DBR": "maximum debt burden ratio", "LIMIT_AGE_AT_MATURITY": "maximum age at maturity of the loan",
        "LIMIT_MIN_AGE": "minimum age of borrower", "LIMIT_LTV": "loan to value ratio collateral",
        "LIMIT_AMOUNT": "maximum loan amount", "LIMIT_TENOR": "maximum tenor of the loan",
        "LIMIT_EMPLOYMENT": "minimum length of service employment", "GUARANTOR_REQUIRED": "guarantor requirements",
        "COLLATERAL_REQUIRED": "acceptable collateral", "EMPLOYMENT_TYPE": "eligible employment",
        "LIMIT_MIN_INCOME": "minimum income requirement",
    }
    for r in rules:
        if r["status"] == "NOT_APPLICABLE":
            continue
        query = topic_queries.get(r["code"], r["description"])
        hits = search(db, query, app.product_code, 1)
        status = {"PASS": "COMPLIANT", "FAIL": "EXCEPTION_REQUIRED" if r["severity"] == "HARD" else "NEEDS_REVIEW"}.get(
            r["status"], "NEEDS_REVIEW")
        detail = f"Actual: {_n(r['actual'])}; policy limit: {r['limit']}." if r["actual"] is not None else (r.get("message") or "")
        findings.append({"topic": r["description"], "status": status, "detail": detail.strip(),
                         "citation": hits[0]["ref"] if hits else ""})

    conditions = list(cfg.get("default_conditions") or [])
    if emp.get("salary_transfer") is False:
        conditions.append("Salary assignment letter from the employer to be obtained before disbursement.")
    for d in missing_docs:
        conditions.append(f"Obtain {d['name']} prior to disbursement.")
    if any(r["code"] == "GUARANTOR_REQUIRED" and r["status"] == "FAIL" for r in rules):
        conditions.append("Acceptable guarantor to be provided and guarantee agreement signed.")

    missing = [f"{d['name']} (mandatory document not uploaded)" for d in missing_docs]
    missing += [f"{r['description']}: {r.get('message') or 'data missing'}" for r in insufficient]

    summary = (
        f"{cust.get('full_name', 'The applicant')} requests a {ctx['product'].get('name') or app.product_code} of "
        f"{_fmt(m['amount'], cur)} over {m['tenor_months']} months at {m['interest_rate']:.2f}% p.a., giving a monthly "
        f"installment of {_fmt(m['installment'], cur)}. The debt burden ratio after the new installment is "
        f"{'n/a' if dbr is None else f'{dbr:.2f}%'} against a policy maximum of {lim.get('max_dbr', 'n/a')}%. "
        f"{len([r for r in rules if r['status'] == 'PASS'])} of {len(rules)} policy checks pass"
        f"{f', {len(hard)} hard limit(s) are breached' if hard else ''}"
        f"{f', {len(soft)} soft rule(s) need attention' if soft else ''}. "
        f"Bureau grade is {grade or 'unavailable'}. Overall risk is assessed as {risk}; recommendation: "
        f"{rec.replace('_', ' ').title()}. This overview was produced by the deterministic analysis engine."
    )
    return {
        "executive_summary": summary,
        "recommendation": rec,
        "risk_rating": risk,
        "applicant_profile": (f"{cust.get('full_name', '')}, aged {m.get('age')}, {cust.get('marital_status', '').lower() or 'marital status n/a'}, "
                              f"{emp.get('job_title') or 'occupation n/a'} at {emp.get('employer_name') or 'n/a'} "
                              f"({(emp.get('employment_type') or '').replace('_', ' ').lower()}), "
                              f"{m.get('employment_months') or 'n/a'} months of service."),
        "repayment_capacity": (f"Net monthly income {_fmt(m['monthly_income'], cur)}; existing obligations "
                               f"{_fmt(m['existing_obligations'], cur)}; new installment {_fmt(m['installment'], cur)}; "
                               f"disposable income after obligations {_fmt(m['disposable_income'], cur)}."),
        "collateral_assessment": (f"Collateral value {_fmt(m['collateral_value'], cur)}, LTV {m['ltv']:.2f}%."
                                  if m.get("ltv") is not None else "No collateral pledged (clean facility)."),
        "strengths": strengths or ["No specific strengths identified by the deterministic engine."],
        "risks": risks,
        "policy_findings": findings,
        "suggested_conditions": list(dict.fromkeys(conditions)),
        "missing_information": missing,
    }


def run_credit_overview(db: Session, application_id: int) -> dict[str, Any]:
    app = db.get(LoanApplication, application_id)
    if app is None:
        raise ValueError("Application not found")
    settings, provider, model = _agent_enabled(db, "credit_overview")
    run = _Run(db, "credit_overview", app.id)
    app.ai_overview_status = "RUNNING"
    db.commit()
    try:
        institution = get_setting(db, "institution")
        exposure, bureau = _fetch_external(db, app)
        ctx = build_context(app, institution)
        cfg = (app.product_snapshot or {}).get("config") or {}
        rules = evaluate_rules(ctx, cfg)
        docs = document_checklist(ctx, cfg, {d.doc_type for d in app.documents}, stage="APPLICATION")
        citations, search = _citation_collector()

        def execute(name: str, args: dict[str, Any]) -> Any:
            if name == "get_application":
                return _app_view(app)
            if name == "get_product_policy":
                snap = app.product_snapshot or {}
                return {"code": snap.get("code"), "name": snap.get("name"), "category": snap.get("category"),
                        "currency": snap.get("currency"), **{k: cfg.get(k) for k in (
                            "limits", "pricing", "collateral", "guarantor", "eligible_employment_types", "rules",
                            "documents", "default_conditions", "policy_summary")}}
            if name == "calculate_affordability":
                terms = {k: v for k, v in args.items() if v not in (None, "")}
                return compute_metrics(app.data or {}, cfg, terms or None)
            if name == "evaluate_policy_rules":
                return {"rules": rules, "summary": summarize_rules(rules), "document_checklist": docs}
            if name == "get_customer_exposure":
                return exposure
            if name == "get_credit_bureau_report":
                return bureau
            if name == "search_credit_policy":
                hits = search(db, args.get("query", ""), app.product_code, min(int(args.get("top_k") or 6), 10))
                return [{"ref": h["ref"], "document": h["document_title"], "section": h["heading"],
                         "text": h["content"]} for h in hits] or "No matching policy passages found."
            raise ValueError(f"Unknown tool {name}")

        memo, outcome, mode, error = None, None, "deterministic", None
        if provider is not None:
            try:
                outcome = provider.run_agent(
                    system=settings["system_prompt"],
                    user_message=f"Prepare the credit overview for application {app.reference}. Today is "
                                 f"{utcnow().date().isoformat()}. Institution: {institution.get('name')}.",
                    tools=OVERVIEW_TOOLS, executor=execute, final_tool="submit_credit_overview", model=model,
                    effort=settings.get("effort"), max_tokens=int(settings.get("max_tokens", 16000)),
                    max_iterations=int(settings.get("max_iterations", 14)),
                    use_fallbacks=bool(settings.get("use_fallbacks", True)))
                memo = outcome.final_input
                mode = "llm"
                if not memo:
                    error, mode = "Agent finished without submitting an overview", "fallback"
            except LLMError as exc:
                error, mode = str(exc), "fallback"
                log.warning("Credit overview LLM failed for %s: %s", app.reference, exc)
        if not memo:
            memo = deterministic_overview(db, app, ctx, rules, docs, exposure, bureau, search)
        overview = {
            **memo,
            "metrics": ctx["metrics"], "rule_results": rules, "rule_summary": summarize_rules(rules),
            "document_checklist": docs, "exposure": exposure, "bureau": bureau,
            "citations": [c for k, c in citations.items() if k != "_error"], "generated_at": utcnow().isoformat(), "mode": mode,
            "provider": outcome.provider if outcome else None, "model": outcome.model if outcome else None,
            "error": error or (citations.get("_error") or {}).get("error"),
        }
        app.ai_overview, app.metrics, app.rule_results = overview, ctx["metrics"], rules
        app.ai_overview_status = "COMPLETED"
        run.finish(mode, outcome, error)
        db.commit()
        return overview
    except Exception as exc:
        db.rollback()
        run.fail(str(exc))
        app = db.get(LoanApplication, application_id)
        app.ai_overview_status = "FAILED"
        db.commit()
        raise


# ------------------------------------------------------------ contract agent ---

def _draft_special_conditions(db: Session, app: LoanApplication, conditions: list[str]):
    settings, provider, model = _agent_enabled(db, "contract")
    if not conditions:
        return "", None, "deterministic", None
    if provider is not None and settings.get("draft_special_conditions", True):
        try:
            outcome = provider.run_agent(
                system=settings["system_prompt"],
                user_message="Approved conditions:\n" + "\n".join(f"- {c}" for c in conditions) +
                             f"\n\nLoan reference {app.reference}, currency {app.currency}.",
                tools=[], executor=lambda n, a: None, final_tool=None, model=model,
                effort=settings.get("effort"), max_tokens=int(settings.get("max_tokens", 8000)), max_iterations=1,
                use_fallbacks=bool(settings.get("use_fallbacks", True)))
            if outcome.text.strip():
                return outcome.text.strip(), outcome, "llm", None
        except LLMError as exc:
            return _numbered(conditions), None, "fallback", str(exc)
    return _numbered(conditions), None, "deterministic", None


def _numbered(items: list[str]) -> str:
    return "\n".join(f"{i}. The Borrower shall ensure that: {c.rstrip('.')}." for i, c in enumerate(items, 1))


def run_contract_generation(db: Session, application_id: int, generated_by: str = "Contract Agent") -> dict[str, Any]:
    app = db.get(LoanApplication, application_id)
    if app is None:
        raise ValueError("Application not found")
    run = _Run(db, "contract", app.id)
    app.contracts_status = "RUNNING"
    db.commit()
    try:
        approval = dict(app.approval or {})
        text, outcome, mode, error = _draft_special_conditions(db, app, approval.get("conditions") or [])
        approval["special_conditions_text"] = text
        app.approval = approval
        ctx = build_context(app, get_setting(db, "institution"))
        contracts = contract_engine.generate_contracts(db, app, ctx, generated_by)
        trace = [{"type": "contracts", "generated": [{"template": c.template_code, "unfilled": c.unfilled_fields}
                                                     for c in contracts]}]
        app.contracts_status = "COMPLETED" if contracts else "NO_TEMPLATES"
        run.finish(mode, outcome, error, trace)
        db.commit()
        return {"contracts": [c.id for c in contracts], "mode": mode, "error": error}
    except Exception as exc:
        db.rollback()
        run.fail(str(exc))
        app = db.get(LoanApplication, application_id)
        app.contracts_status = "FAILED"
        db.commit()
        raise


# ------------------------------------------------------------------ QC agent ---

QC_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["conditions", "observations"],
    "properties": {
        "conditions": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["index", "status", "rationale", "evidence_document_ids"],
            "properties": {"index": {"type": "integer", "description": "0-based index of the approval condition"},
                           "status": {"type": "string", "enum": ["MET", "NOT_MET", "NEEDS_REVIEW"]},
                           "rationale": {"type": "string"},
                           "evidence_document_ids": {"type": "array", "items": {"type": "integer"}}}}},
        "observations": {"type": "array", "items": {"type": "string"},
                         "description": "Other issues the QC officer should know about (inconsistencies, gaps)."},
    },
}

QC_TOOLS = [
    ToolDef("get_qc_context", "Approved terms, approval conditions, generated contracts (with filled values) and the "
            "list of documents in the file.", _EMPTY),
    ToolDef("read_document", "Extracted text of one uploaded document.",
            {"type": "object", "additionalProperties": False, "required": ["document_id"],
             "properties": {"document_id": {"type": "integer"}}}),
    ToolDef("search_credit_policy", "Semantic search over the bank's credit policy. Returns citable passages.",
            {"type": "object", "additionalProperties": False, "required": ["query"],
             "properties": {"query": {"type": "string"}}}),
    ToolDef("submit_qc_assessment", "Submit the QC pre-assessment. Call exactly once, at the end.", QC_SCHEMA, strict=True),
]

_WORD = re.compile(r"[a-z]{4,}")


def _heuristic_condition(cond: str, documents: list, approved_at: str | None) -> dict[str, Any]:
    words = set(_WORD.findall(cond.lower())) - {"before", "prior", "disbursement", "shall", "must", "obtained",
                                                 "provided", "with", "from", "that", "loan", "customer", "borrower"}
    best, best_score = None, 0
    for d in documents:
        hay = f"{d.doc_type} {d.filename} {(d.extracted_text or '')[:4000]}".lower().replace("_", " ")
        score = sum(1 for w in words if w in hay)
        if score > best_score:
            best, best_score = d, score
    if best and best_score >= max(1, len(words) // 3):
        return {"status": "MANUAL", "note": f"Possible evidence: document #{best.id} ({best.doc_type}, {best.filename}). "
                                            f"Verify that it satisfies the condition.", "evidence": [best.id]}
    return {"status": "MANUAL", "note": "No matching evidence detected automatically. Verify manually.", "evidence": []}


def run_qc_precheck(db: Session, application_id: int) -> dict[str, Any]:
    app = db.get(LoanApplication, application_id)
    if app is None:
        raise ValueError("Application not found")
    settings, provider, model = _agent_enabled(db, "qc")
    run = _Run(db, "qc", app.id)
    app.qc_status = "RUNNING"
    db.commit()
    try:
        institution = get_setting(db, "institution")
        ctx = build_context(app, institution)
        cfg = (app.product_snapshot or {}).get("config") or {}
        approval = app.approval or {}
        terms = approval.get("terms") or {}
        conditions = approval.get("conditions") or []
        active_contracts = [c for c in app.contracts if c.status != "SUPERSEDED"]
        docs = list(app.documents)
        items: list[dict[str, Any]] = []

        def add(category, code, description, status, note="", evidence=None, source="RULE"):
            items.append({"id": f"{category}:{code}", "category": category, "code": code, "description": description,
                          "status": status, "note": note, "evidence": evidence or [], "source": source,
                          "officer_status": None, "officer_note": None, "resolved_by": None, "resolved_at": None})

        # 1. Contracts signed & consistent with approval
        if not active_contracts:
            add("CONTRACT", "NONE", "Contracts generated for the approved facility", "FAIL",
                "No contracts were generated. Check the product's contract bindings.")
        for c in active_contracts:
            if c.requires_signature:
                add("CONTRACT", f"SIGNED_{c.id}", f"Signed copy of {c.template_name} uploaded",
                    "PASS" if c.signed_document_id else "FAIL",
                    "" if c.signed_document_id else "Signed copy missing.",
                    [c.signed_document_id] if c.signed_document_id else [])
            snap = (c.field_values or {}).get("_terms") or {}
            same = all(str(snap.get(k)) == str(terms.get(k)) for k in ("amount", "tenor_months", "interest_rate"))
            add("CONTRACT", f"TERMS_{c.id}", f"{c.template_name} reflects the approved terms",
                "PASS" if same else "FAIL", "" if same else "Contract was generated with terms that differ from the "
                                                            "approval. Regenerate the contract.")
            if c.unfilled_fields:
                add("CONTRACT", f"FIELDS_{c.id}", f"All fields of {c.template_name} completed", "MANUAL",
                    "Fields left blank by the system: " + ", ".join(c.unfilled_fields[:15]))

        # 2. Required documents (all stages up to contract)
        uploaded = {d.doc_type for d in docs}
        for d in document_checklist(ctx, cfg, uploaded):
            if d["stage"] == "EXECUTION":
                continue
            if d["mandatory"]:
                add("DOCUMENT", d["code"], f"{d['name']} on file", "PASS" if d["provided"] else "FAIL",
                    "" if d["provided"] else "Mandatory document missing.")

        # 3. Policy exceptions approved by the exception authority
        breaches = [r for r in (app.rule_results or []) if r.get("status") == "FAIL" and r.get("severity") == "HARD"]
        granted = {e.rule_code: e for e in app.exceptions if e.status == "APPROVED"}
        for r in breaches:
            e = granted.get(r["code"])
            add("POLICY", f"EXC_{r['code']}", f"Exception approved for: {r['description']}",
                "PASS" if e else "FAIL",
                f"Approved by {e.decided_by_name} on {e.decided_at:%Y-%m-%d}." if e and e.decided_at else
                "No approved exception covers this hard-limit breach.")
        for e in app.exceptions:
            if e.status == "APPROVED" and e.rule_code not in {r["code"] for r in breaches}:
                add("POLICY", f"EXC_{e.id}", f"Exception approved: {e.title}", "PASS",
                    f"Approved by {e.decided_by_name}" + (f". Conditions: {'; '.join(e.decision_conditions)}"
                                                          if e.decision_conditions else "."))

        # 4. Product QC checklist
        for q in cfg.get("qc_checklist") or []:
            if q.get("auto_check"):
                from app.core.expressions import ExpressionError, evaluate

                try:
                    ok = bool(evaluate(q["auto_check"], {**ctx, "documents": sorted(uploaded)}))
                    add("CHECKLIST", q["code"], q["description"], "PASS" if ok else "FAIL",
                        f"Automatic check: {q['auto_check']}")
                except ExpressionError as exc:
                    add("CHECKLIST", q["code"], q["description"], "MANUAL", f"Auto-check error: {exc}")
            elif q.get("document_type"):
                present = q["document_type"] in uploaded
                add("CHECKLIST", q["code"], q["description"], "MANUAL",
                    f"Document '{q['document_type']}' {'is on file' if present else 'NOT found'} - verify content.")
            else:
                add("CHECKLIST", q["code"], q["description"], "MANUAL", "Manual verification.")

        # 5. Approval conditions - AI assessed
        outcome, mode, error, observations = None, "deterministic", None, []
        ai_conditions: dict[int, dict] = {}
        if conditions and provider is not None:
            citations, search = _citation_collector()

            def execute(name: str, args: dict[str, Any]) -> Any:
                if name == "get_qc_context":
                    return {
                        "reference": app.reference, "approved_terms": terms,
                        "approval_conditions": [{"index": i, "condition": c} for i, c in enumerate(conditions)],
                        "approved_by": approval.get("approved_by_name"), "approved_at": approval.get("approved_at"),
                        "contracts": [{"id": c.id, "template": c.template_name, "signed_document_id": c.signed_document_id,
                                       "values": {k: v for k, v in (c.field_values or {}).items() if not k.startswith("_")}}
                                      for c in active_contracts],
                        "documents": [{"id": d.id, "type": d.doc_type, "category": d.category, "filename": d.filename,
                                       "uploaded_at": d.created_at.isoformat(), "has_text": bool(d.extracted_text)}
                                      for d in docs],
                    }
                if name == "read_document":
                    doc = next((d for d in docs if d.id == int(args.get("document_id", 0))), None)
                    if not doc:
                        raise ValueError("Document not found in this application")
                    return (doc.extracted_text or "[No extractable text - scanned image. Mark NEEDS_REVIEW.]")[:20000]
                if name == "search_credit_policy":
                    return [{"ref": h["ref"], "text": h["content"]}
                            for h in search(db, args.get("query", ""), app.product_code, 4)]
                raise ValueError(f"Unknown tool {name}")

            try:
                outcome = provider.run_agent(
                    system=settings["system_prompt"],
                    user_message=f"Pre-review loan file {app.reference} for Credit Quality Control.",
                    tools=QC_TOOLS, executor=execute, final_tool="submit_qc_assessment", model=model,
                    effort=settings.get("effort"), max_tokens=int(settings.get("max_tokens", 12000)),
                    max_iterations=int(settings.get("max_iterations", 12)),
                    use_fallbacks=bool(settings.get("use_fallbacks", True)))
                if outcome.final_input:
                    mode = "llm"
                    for c in outcome.final_input.get("conditions") or []:
                        ai_conditions[int(c.get("index", -1))] = c
                    observations = outcome.final_input.get("observations") or []
                else:
                    mode, error = "fallback", "Agent finished without submitting an assessment"
            except LLMError as exc:
                mode, error = "fallback", str(exc)
        for i, cond in enumerate(conditions):
            if i in ai_conditions:
                c = ai_conditions[i]
                status = {"MET": "PASS", "NOT_MET": "FAIL"}.get(c.get("status"), "MANUAL")
                add("CONDITION", str(i + 1), cond, status, c.get("rationale", ""), c.get("evidence_document_ids"), "AI")
            else:
                h = _heuristic_condition(cond, docs, approval.get("approved_at"))
                add("CONDITION", str(i + 1), cond, h["status"], h["note"], h["evidence"], "HEURISTIC")

        summary = {s: sum(1 for it in items if it["status"] == s) for s in ("PASS", "FAIL", "MANUAL")}
        app.qc_review = {"items": items, "observations": observations, "summary": summary, "mode": mode,
                         "error": error, "generated_at": utcnow().isoformat(),
                         "model": outcome.model if outcome else None, "decision": None}
        app.qc_status = "COMPLETED"
        run.finish(mode, outcome, error)
        db.commit()
        return app.qc_review
    except Exception as exc:
        db.rollback()
        run.fail(str(exc))
        app = db.get(LoanApplication, application_id)
        app.qc_status = "FAILED"
        db.commit()
        raise


# ----------------------------------------------------------- policy assistant ---

ASSIST_TOOLS = [
    ToolDef("search_credit_policy", "Semantic search over the credit policy knowledge base.",
            {"type": "object", "additionalProperties": False, "required": ["query"],
             "properties": {"query": {"type": "string"}}}),
]


def ask_policy(db: Session, question: str, product_code: str | None = None) -> dict[str, Any]:
    settings, provider, model = _agent_enabled(db, "policy_assistant")
    citations, search = _citation_collector()
    if provider is not None:
        try:
            outcome = provider.run_agent(
                system=settings["system_prompt"], user_message=question + (
                    f"\n\n(Product context: {product_code})" if product_code else ""),
                tools=ASSIST_TOOLS, final_tool=None, model=model, effort=settings.get("effort"),
                executor=lambda n, a: [{"ref": h["ref"], "document": h["document_title"], "text": h["content"]}
                                       for h in search(db, a.get("query", ""), product_code, 6)],
                max_tokens=int(settings.get("max_tokens", 6000)), max_iterations=int(settings.get("max_iterations", 6)),
                use_fallbacks=bool(settings.get("use_fallbacks", True)))
            return {"answer": outcome.text, "citations": [c for k, c in citations.items() if k != "_error"], "mode": "llm", "model": outcome.model}
        except LLMError as exc:
            error = str(exc)
        else:  # pragma: no cover
            error = None
    else:
        error = None
    hits = search(db, question, product_code, 4)
    if not hits:
        answer = "No relevant passage was found in the credit policy knowledge base."
    else:
        def passage(h):
            body = h["content"].strip()
            heading = h["heading"] or h["document_title"]
            if heading and body.startswith(heading):
                body = body[len(heading):].lstrip(" :\n")
            return f"[{h['ref']}] {heading}\n{body[:600]}"

        answer = ("Most relevant policy passages (retrieval only; connect an AI provider for a written answer):\n\n"
                  + "\n\n".join(passage(h) for h in hits))
    return {"answer": answer, "citations": [c for k, c in citations.items() if k != "_error"], "mode": "deterministic", "error": error}


def json_dumps(value: Any) -> str:
    return json.dumps(value, default=str)
