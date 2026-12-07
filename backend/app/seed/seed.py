"""Idempotent bootstrap: first administrator, optional demo data."""
from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import rag
from app.core.config import settings
from app.core.security import Role, hash_password
from app.models import ContractTemplate, KnowledgeDocument, Product, User
from app.schemas.product import ProductConfig
from app.seed.pdf_templates import TEMPLATES
from app.services.contract_engine import discover_fields
from app.services.settings_service import put_setting
from app.services.storage import get_storage, make_key

log = logging.getLogger(__name__)

DEMO_USERS = [
    ("hoc@credexis.local", "Huda Odeh", [Role.HEAD_OF_CREDIT], "Head Office", "Credit"),
    ("analyst@credexis.local", "Adam Nasser", [Role.CREDIT_ANALYST], "Head Office", "Credit"),
    ("analyst2@credexis.local", "Lina Saleh", [Role.CREDIT_ANALYST], "Head Office", "Credit"),
    ("cco@credexis.local", "Karim Haddad", [Role.CHIEF_CREDIT_OFFICER], "Head Office", "Credit"),
    ("rm@credexis.local", "Rami Mansour", [Role.RELATIONSHIP_MANAGER], "Main Branch", "Retail"),
    ("care@credexis.local", "Dana Yousef", [Role.CUSTOMER_CARE], "Main Branch", "Retail"),
    ("sales@credexis.local", "Omar Jaber", [Role.SALES_OFFICER], "North Branch", "Retail"),
    ("qc@credexis.local", "Nour Barakat", [Role.CREDIT_QC], "Head Office", "Credit Quality Control"),
    ("ops@credexis.local", "Samir Awad", [Role.OPERATIONS], "Head Office", "Operations"),
    ("auditor@credexis.local", "Maya Faris", [Role.AUDITOR], "Head Office", "Internal Audit"),
]

COMMON_DOCS = [
    {"code": "NATIONAL_ID", "name": "National ID copy", "mandatory": True, "stage": "APPLICATION"},
    {"code": "APPLICATION_FORM", "name": "Signed application form", "mandatory": True, "stage": "APPLICATION"},
    {"code": "SALARY_CERTIFICATE", "name": "Salary certificate (< 30 days)", "mandatory": True, "stage": "APPLICATION",
     "condition": "employment.employment_type != 'SELF_EMPLOYED'"},
    {"code": "BANK_STATEMENT", "name": "Bank statements - last 6 months", "mandatory": True, "stage": "APPLICATION",
     "condition": "not employment.salary_transfer"},
]
COMMON_QC = [
    {"code": "ID_VALID", "description": "National ID valid at disbursement date",
     "auto_check": "customer.id_expiry_date == None or customer.id_expiry_date > today"},
    {"code": "SIGNATURES", "description": "All contracts signed by borrower and attested by bank officer"},
    {"code": "KYC", "description": "KYC / AML screening completed and on file", "document_type": "KYC_SCREENING"},
]

PRODUCTS = [
    {
        "code": "PL-STD", "name": "Personal Loan - Salaried", "category": "PERSONAL", "currency": "USD",
        "description": "Unsecured personal loan for salaried employees in the public and private sectors.",
        "config": {
            "limits": {"min_amount": 1000, "max_amount": 75000, "min_tenor_months": 6, "max_tenor_months": 84,
                       "min_age": 21, "max_age_at_maturity": 65, "max_dbr": 50, "min_monthly_income": 500,
                       "min_employment_months": 12},
            "pricing": {"rate_type": "FIXED", "interest_rate": 7.5, "min_rate": 6.0, "max_rate": 12.0,
                        "admin_fee_pct": 1.0, "admin_fee_min": 50},
            "eligible_employment_types": ["PUBLIC_SECTOR", "PRIVATE_SECTOR", "NGO"],
            "loan_purposes": ["Home renovation", "Education", "Medical", "Wedding", "Travel", "Debt consolidation",
                              "Other personal needs"],
            "guarantor": {"required_when": "loan.amount > 30000 or metrics.employment_months < 12", "min_count": 1},
            "rules": [
                {"code": "DBR_NON_DOMICILED", "description": "DBR max 45% when salary is not domiciled",
                 "expression": "metrics.dbr <= 45", "applies_when": "not employment.salary_transfer",
                 "severity": "HARD", "policy_ref": "Retail Credit Policy 4.2"},
                {"code": "BUREAU_GRADE", "description": "Bureau grade not D", "expression": "bureau.grade != 'D'",
                 "applies_when": "bureau.grade != None", "severity": "HARD", "policy_ref": "Retail Credit Policy 5.2"},
                {"code": "DISPOSABLE_INCOME", "description": "Disposable income at least 300 after obligations",
                 "expression": "metrics.disposable_income >= 300", "severity": "SOFT",
                 "policy_ref": "Retail Credit Policy 4.5"},
            ],
            "documents": COMMON_DOCS + [
                {"code": "GUARANTOR_ID", "name": "Guarantor ID & income proof", "mandatory": True, "stage": "APPLICATION",
                 "condition": "len(guarantors) > 0"},
                {"code": "SALARY_ASSIGNMENT_ACK", "name": "Employer-acknowledged salary assignment", "mandatory": True,
                 "stage": "CONTRACT", "condition": "not employment.salary_transfer"},
            ],
            "contracts": [
                {"template_code": "LOAN_AGREEMENT", "order": 1},
                {"template_code": "PROMISSORY_NOTE", "order": 2},
                {"template_code": "SALARY_ASSIGNMENT", "order": 3, "condition": "not employment.salary_transfer"},
                {"template_code": "GUARANTEE", "order": 4, "condition": "len(guarantors) > 0"},
            ],
            "qc_checklist": COMMON_QC,
            "default_conditions": ["Salary to be transferred to the Bank for the life of the loan."],
            "custom_fields": [{"key": "employer_hr_contact", "label": "Employer HR contact", "type": "text",
                               "required": False}],
            "policy_summary": "Unsecured; DBR 50% (45% if salary not domiciled); guarantor above 30,000.",
        },
    },
    {
        "code": "AUTO-01", "name": "Auto Loan", "category": "AUTO", "currency": "USD",
        "description": "Financing of new and used vehicles, secured by a vehicle pledge.",
        "config": {
            "limits": {"min_amount": 5000, "max_amount": 120000, "min_tenor_months": 12, "max_tenor_months": 84,
                       "min_age": 21, "max_age_at_maturity": 65, "max_dbr": 50, "max_ltv": 80,
                       "min_employment_months": 12},
            "pricing": {"rate_type": "FIXED", "interest_rate": 6.5, "min_rate": 5.0, "max_rate": 10.0,
                        "admin_fee_pct": 0.75, "admin_fee_min": 75},
            "collateral": {"required": True, "allowed_types": ["VEHICLE"]},
            "rules": [{"code": "VEHICLE_AGE", "description": "Used vehicle not older than 5 years",
                       "expression": "int(default(primary_collateral.year, 2100)) >= int(today[:4]) - 5",
                       "severity": "HARD", "policy_ref": "Retail Credit Policy 6.2"}],
            "documents": COMMON_DOCS + [
                {"code": "VEHICLE_QUOTATION", "name": "Vehicle quotation / sales contract", "mandatory": True,
                 "stage": "APPLICATION"},
                {"code": "INSURANCE_POLICY", "name": "Comprehensive insurance (bank as loss payee)", "mandatory": True,
                 "stage": "CONTRACT"},
            ],
            "contracts": [{"template_code": "LOAN_AGREEMENT", "order": 1}, {"template_code": "PROMISSORY_NOTE", "order": 2},
                          {"template_code": "VEHICLE_PLEDGE", "order": 3}],
            "qc_checklist": COMMON_QC + [{"code": "PLEDGE_REG", "description": "Pledge registered with traffic authority",
                                          "document_type": "PLEDGE_REGISTRATION"}],
            "default_conditions": ["Vehicle pledge registered in favour of the Bank before disbursement.",
                                   "Comprehensive insurance with the Bank as first loss payee."],
            "policy_summary": "Secured by vehicle pledge; LTV 80%; disbursement to dealer.",
        },
    },
    {
        "code": "HOME-01", "name": "Housing Loan", "category": "HOUSING", "currency": "USD",
        "description": "Purchase or construction of a primary residence, secured by a first-degree mortgage.",
        "config": {
            "limits": {"min_amount": 20000, "max_amount": 400000, "min_tenor_months": 60, "max_tenor_months": 300,
                       "min_age": 21, "max_age_at_maturity": 65, "max_dbr": 55, "max_ltv": 80,
                       "min_employment_months": 24},
            "pricing": {"rate_type": "VARIABLE", "interest_rate": 5.75, "min_rate": 4.5, "max_rate": 9.0,
                        "admin_fee_pct": 0.5, "admin_fee_min": 250},
            "collateral": {"required": True, "allowed_types": ["REAL_ESTATE"]},
            "rules": [{"code": "DBR_HOUSING_LTV", "description": "DBR above 50% only with LTV <= 70%",
                       "expression": "metrics.dbr <= 50 or metrics.ltv <= 70", "severity": "HARD",
                       "policy_ref": "Retail Credit Policy 4.2"}],
            "documents": COMMON_DOCS + [
                {"code": "TITLE_DEED", "name": "Title deed / land registry extract", "mandatory": True, "stage": "APPLICATION"},
                {"code": "APPRAISAL_REPORT", "name": "Independent appraisal report", "mandatory": True, "stage": "APPLICATION"},
                {"code": "MORTGAGE_REGISTRATION", "name": "Registered mortgage certificate", "mandatory": True,
                 "stage": "CONTRACT"},
            ],
            "contracts": [{"template_code": "LOAN_AGREEMENT", "order": 1}, {"template_code": "MORTGAGE_DEED", "order": 2},
                          {"template_code": "PROMISSORY_NOTE", "order": 3}],
            "qc_checklist": COMMON_QC + [{"code": "VALUATION_AGE", "description": "Appraisal not older than 6 months",
                                          "document_type": "APPRAISAL_REPORT"}],
            "default_conditions": ["First-degree mortgage registered in favour of the Bank.",
                                   "Property insurance assigned to the Bank."],
            "policy_summary": "Mortgage-secured; LTV 80%; DBR up to 55% if LTV <= 70%.",
        },
    },
]


def ensure_admin(db: Session) -> None:
    if db.scalar(select(User).where(User.email == settings.first_admin_email)):
        return
    db.add(User(email=settings.first_admin_email, full_name="System Administrator", roles=[Role.ADMIN],
                password_hash=hash_password(settings.first_admin_password), department="IT",
                must_change_password=settings.environment == "production"))
    db.commit()
    log.info("Created first administrator %s", settings.first_admin_email)


def seed_demo(db: Session) -> None:
    if db.scalar(select(Product).limit(1)) is not None:
        return
    log.info("Seeding demo data")
    pw = hash_password(settings.demo_password)
    for email, name, roles, branch, dept in DEMO_USERS:
        if not db.scalar(select(User).where(User.email == email)):
            db.add(User(email=email, full_name=name, roles=[r.value for r in roles], branch=branch, department=dept,
                        password_hash=pw))
    put_setting(db, "institution", {"name": "Credexis Demo Bank", "legal_name": "Credexis Demo Bank P.L.C.",
                                    "short_name": "CDB", "address": "1 Finance Avenue, Capital City",
                                    "country": "Demo Country", "phone": "+000 2 000 0000",
                                    "email": "retail@demo-bank.example"})
    storage = get_storage(db)
    for t in TEMPLATES:
        data = t["builder"]()
        key = make_key("templates", f"{t['code']}.pdf")
        storage.put(key, data, "application/pdf")
        db.add(ContractTemplate(code=t["code"], name=t["name"], description=t["description"], filename=f"{t['code']}.pdf",
                                storage_key=key, fields=discover_fields(data), field_mappings=t["mappings"]))
    for p in PRODUCTS:
        db.add(Product(code=p["code"], name=p["name"], category=p["category"], currency=p["currency"],
                       description=p["description"], status="ACTIVE", version=1,
                       config=ProductConfig.model_validate(p["config"]).model_dump()))
    policy = (Path(__file__).parent / "retail_credit_policy.md").read_bytes()
    key = make_key("knowledge", "retail_credit_policy.md")
    storage.put(key, policy, "text/markdown")
    doc = KnowledgeDocument(title="Retail Credit Policy (Sample)", description="Bank-wide retail credit policy",
                            doc_type="CREDIT_POLICY", scope="GLOBAL", product_codes=[], version_label="2026.1",
                            filename="retail_credit_policy.md", storage_key=key, mime_type="text/markdown")
    db.add(doc)
    db.commit()
    rag.index_document(db, doc.id)


def run(db: Session) -> None:
    ensure_admin(db)
    if settings.seed_demo_data:
        seed_demo(db)
