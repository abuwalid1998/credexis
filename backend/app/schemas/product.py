from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.expressions import compile_expression, ExpressionError


def _check_expr(value: str | None) -> str | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        compile_expression(value)
    except ExpressionError as exc:
        raise ValueError(f"Invalid expression '{value}': {exc}") from exc
    return value.strip()


class ProductLimits(BaseModel):
    min_amount: float = 1000
    max_amount: float = 50000
    min_tenor_months: int = 6
    max_tenor_months: int = 60
    min_age: int = 21
    max_age_at_maturity: int = 65
    max_dbr: float = 50.0  # debt burden ratio % (all obligations / net income)
    max_ltv: float | None = None  # loan-to-value % (secured products)
    min_monthly_income: float = 0
    min_employment_months: int = 0


class ProductPricing(BaseModel):
    rate_type: Literal["FIXED", "VARIABLE"] = "FIXED"
    interest_rate: float = 8.0  # annual %
    min_rate: float = 0
    max_rate: float = 30
    admin_fee_pct: float = 0
    admin_fee_min: float = 0
    insurance_pct: float = 0


class CollateralPolicy(BaseModel):
    required: bool = False
    allowed_types: list[str] = Field(default_factory=list)
    min_coverage_pct: float | None = None


class GuarantorPolicy(BaseModel):
    required_when: str | None = None  # expression, e.g. "loan.amount > 30000"
    min_count: int = 1

    @field_validator("required_when")
    @classmethod
    def validate_expr(cls, v):
        return _check_expr(v)


class EligibilityRule(BaseModel):
    code: str
    description: str
    expression: str
    severity: Literal["HARD", "SOFT"] = "HARD"
    applies_when: str | None = None
    policy_ref: str | None = None
    message: str | None = None

    @field_validator("expression")
    @classmethod
    def validate_expr1(cls, v):
        return _check_expr(v)
    @field_validator("applies_when")
    @classmethod
    def validate_expr2(cls, v):
        return _check_expr(v)


class RequiredDocument(BaseModel):
    code: str
    name: str
    mandatory: bool = True
    condition: str | None = None
    stage: Literal["APPLICATION", "CONTRACT", "EXECUTION"] = "APPLICATION"

    @field_validator("condition")
    @classmethod
    def validate_expr(cls, v):
        return _check_expr(v)


class ContractBinding(BaseModel):
    template_code: str
    condition: str | None = None
    order: int = 0

    @field_validator("condition")
    @classmethod
    def validate_expr(cls, v):
        return _check_expr(v)


class QcChecklistItem(BaseModel):
    code: str
    description: str
    auto_check: str | None = None
    document_type: str | None = None

    @field_validator("auto_check")
    @classmethod
    def validate_expr(cls, v):
        return _check_expr(v)


class CustomField(BaseModel):
    key: str
    label: str
    type: Literal["text", "number", "date", "select", "boolean"] = "text"
    options: list[str] = Field(default_factory=list)
    required: bool = False
    help: str | None = None


class ProductConfig(BaseModel):
    limits: ProductLimits = Field(default_factory=ProductLimits)
    pricing: ProductPricing = Field(default_factory=ProductPricing)
    collateral: CollateralPolicy = Field(default_factory=CollateralPolicy)
    guarantor: GuarantorPolicy = Field(default_factory=GuarantorPolicy)
    eligible_employment_types: list[str] = Field(
        default_factory=lambda: ["PUBLIC_SECTOR", "PRIVATE_SECTOR", "NGO", "SELF_EMPLOYED", "RETIRED"])
    loan_purposes: list[str] = Field(default_factory=list)
    rules: list[EligibilityRule] = Field(default_factory=list)
    documents: list[RequiredDocument] = Field(default_factory=list)
    contracts: list[ContractBinding] = Field(default_factory=list)
    qc_checklist: list[QcChecklistItem] = Field(default_factory=list)
    custom_fields: list[CustomField] = Field(default_factory=list)
    default_conditions: list[str] = Field(default_factory=list)
    policy_summary: str | None = None


class ProductIn(BaseModel):
    code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Z0-9][A-Z0-9_\-]*$")
    name: str = Field(min_length=2, max_length=200)
    description: str | None = None
    category: str = "PERSONAL"
    currency: str = Field(default="USD", min_length=3, max_length=3)
    config: ProductConfig = Field(default_factory=ProductConfig)


class ProductUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    currency: str | None = None
    config: ProductConfig | None = None


PRODUCT_CATEGORIES = ["PERSONAL", "AUTO", "HOUSING", "EDUCATION", "CASH_SECURED", "SALARY_ADVANCE", "OTHER"]
COLLATERAL_TYPES = ["VEHICLE", "REAL_ESTATE", "CASH_DEPOSIT", "SALARY_ASSIGNMENT", "GOLD", "SHARES", "OTHER"]
EMPLOYMENT_TYPES = ["PUBLIC_SECTOR", "PRIVATE_SECTOR", "NGO", "SELF_EMPLOYED", "RETIRED", "UNEMPLOYED"]
