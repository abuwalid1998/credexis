"""SQLAlchemy ORM entities.

Design note: stable, query-relevant attributes are real columns (indexed); the
bank-specific, configurable parts of products and applications live in JSON
documents validated by Pydantic schemas. This keeps the model generic across
institutions without schema migrations for every new field.
"""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, EmbeddingType, JSONType, TZDateTime, utcnow


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, onupdate=utcnow, nullable=False)


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    roles: Mapped[list] = mapped_column(JSONType, default=list)
    branch: Mapped[str | None] = mapped_column(String(120))
    department: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(40))
    employee_number: Mapped[str | None] = mapped_column(String(40))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(TZDateTime)
    last_login_at: Mapped[datetime | None] = mapped_column(TZDateTime)

    def has_role(self, *roles: str) -> bool:
        return any(r in (self.roles or []) for r in roles)


class Product(TimestampMixin, Base):
    """A retail credit product, owned by the Head of Credit."""

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(40), default="PERSONAL")
    segment: Mapped[str] = mapped_column(String(20), default="RETAIL")
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    status: Mapped[str] = mapped_column(String(20), default="DRAFT", index=True)  # DRAFT | ACTIVE | INACTIVE
    version: Mapped[int] = mapped_column(Integer, default=1)
    config: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    activated_at: Mapped[datetime | None] = mapped_column(TZDateTime)


class LoanApplication(TimestampMixin, Base):
    __tablename__ = "loan_applications"

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(32), index=True, default="DRAFT")

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    product_code: Mapped[str] = mapped_column(String(40), index=True)
    product_version: Mapped[int] = mapped_column(Integer, default=1)
    product_snapshot: Mapped[dict] = mapped_column(JSONType, default=dict)

    customer_name: Mapped[str] = mapped_column(String(200), index=True)
    national_id: Mapped[str | None] = mapped_column(String(60), index=True)
    cif: Mapped[str | None] = mapped_column(String(60), index=True)
    requested_amount: Mapped[float] = mapped_column(Float, default=0)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    tenor_months: Mapped[int] = mapped_column(Integer, default=12)
    branch: Mapped[str | None] = mapped_column(String(120), index=True)
    channel: Mapped[str | None] = mapped_column(String(40))

    data: Mapped[dict] = mapped_column(JSONType, default=dict)
    metrics: Mapped[dict] = mapped_column(JSONType, default=dict)
    rule_results: Mapped[list] = mapped_column(JSONType, default=list)

    ai_overview: Mapped[dict | None] = mapped_column(JSONType)
    ai_overview_status: Mapped[str] = mapped_column(String(20), default="NOT_STARTED")
    analyst_review: Mapped[dict | None] = mapped_column(JSONType)
    approval: Mapped[dict | None] = mapped_column(JSONType)
    qc_review: Mapped[dict | None] = mapped_column(JSONType)
    qc_status: Mapped[str] = mapped_column(String(20), default="NOT_STARTED")
    contracts_status: Mapped[str] = mapped_column(String(20), default="NOT_STARTED")
    execution: Mapped[dict | None] = mapped_column(JSONType)
    return_notes: Mapped[list] = mapped_column(JSONType, default=list)

    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    assigned_analyst_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    approver_role: Mapped[str | None] = mapped_column(String(40))

    submitted_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    stage_entered_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    decided_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    executed_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    return_count: Mapped[int] = mapped_column(Integer, default=0)

    created_by = relationship("User", foreign_keys=[created_by_id], lazy="joined")
    assigned_analyst = relationship("User", foreign_keys=[assigned_analyst_id], lazy="joined")
    documents = relationship("ApplicationDocument", back_populates="application", cascade="all, delete-orphan",
                             order_by="ApplicationDocument.id")
    contracts = relationship("GeneratedContract", back_populates="application", cascade="all, delete-orphan",
                             order_by="GeneratedContract.id")
    events = relationship("WorkflowEvent", back_populates="application", cascade="all, delete-orphan",
                          order_by="WorkflowEvent.id")
    exceptions = relationship("CreditException", cascade="all, delete-orphan", order_by="CreditException.id")
    emails = relationship("ApplicationEmail", cascade="all, delete-orphan", order_by="ApplicationEmail.id")


class WorkflowEvent(Base):
    __tablename__ = "workflow_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("loan_applications.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(40))
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str | None] = mapped_column(String(32))
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    actor_name: Mapped[str] = mapped_column(String(200), default="System")
    actor_role: Mapped[str | None] = mapped_column(String(40))
    notes: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow)

    application = relationship("LoanApplication", back_populates="events")


class ApplicationDocument(Base):
    __tablename__ = "application_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("loan_applications.id", ondelete="CASCADE"), index=True)
    doc_type: Mapped[str] = mapped_column(String(60))
    category: Mapped[str] = mapped_column(String(30), default="SUPPORTING")  # SUPPORTING | SIGNED_CONTRACT | QC | OPERATIONS
    filename: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(500))
    mime_type: Mapped[str | None] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str | None] = mapped_column(String(64))
    extracted_text: Mapped[str | None] = mapped_column(Text)
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    uploaded_by_name: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow)

    application = relationship("LoanApplication", back_populates="documents")


class CreditException(TimestampMixin, Base):
    """A policy exception requested by the credit analyst and decided by the exception authority (the CCO)."""

    __tablename__ = "credit_exceptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("loan_applications.id", ondelete="CASCADE"), index=True)
    rule_code: Mapped[str | None] = mapped_column(String(60), index=True)
    category: Mapped[str] = mapped_column(String(30), default="POLICY")  # POLICY | PRICING | DOCUMENTATION | OTHER
    severity: Mapped[str | None] = mapped_column(String(10))  # HARD | SOFT (from the rule)
    title: Mapped[str] = mapped_column(String(300))
    policy_requirement: Mapped[str | None] = mapped_column(String(300))
    actual_value: Mapped[str | None] = mapped_column(String(200))
    justification: Mapped[str] = mapped_column(Text)
    mitigants: Mapped[str | None] = mapped_column(Text)
    supporting_email_ids: Mapped[list] = mapped_column(JSONType, default=list)
    status: Mapped[str] = mapped_column(String(20), default="PENDING", index=True)  # PENDING|APPROVED|REJECTED|WITHDRAWN
    requested_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    requested_by_name: Mapped[str | None] = mapped_column(String(200))
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    decided_by_name: Mapped[str | None] = mapped_column(String(200))
    decided_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    decision_notes: Mapped[str | None] = mapped_column(Text)
    decision_conditions: Mapped[list] = mapped_column(JSONType, default=list)


class ApplicationEmail(Base):
    """E-mail correspondence the analyst embeds into the credit study."""

    __tablename__ = "application_emails"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("loan_applications.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(20), default="PASTED")  # EML | MSG | PASTED
    subject: Mapped[str] = mapped_column(String(500), default="")
    sender: Mapped[str | None] = mapped_column(String(500))
    recipients: Mapped[str | None] = mapped_column(Text)
    cc: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    body_text: Mapped[str] = mapped_column(Text, default="")
    analyst_note: Mapped[str | None] = mapped_column(Text)
    include_in_study: Mapped[bool] = mapped_column(Boolean, default=True)
    document_id: Mapped[int | None] = mapped_column(ForeignKey("application_documents.id", ondelete="SET NULL"))
    attachments: Mapped[list] = mapped_column(JSONType, default=list)  # [{filename, document_id, size_bytes}]
    added_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    added_by_name: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow)


class LoanPerformance(Base):
    """Latest repayment status of an executed loan, as reported by the core banking system."""

    __tablename__ = "loan_performance"

    application_id: Mapped[int] = mapped_column(ForeignKey("loan_applications.id", ondelete="CASCADE"),
                                                primary_key=True)
    loan_account_number: Mapped[str] = mapped_column(String(60), index=True)
    status: Mapped[str] = mapped_column(String(20), default="CURRENT")  # CURRENT | PAST_DUE | CLOSED | WRITTEN_OFF
    days_past_due: Mapped[int] = mapped_column(Integer, default=0, index=True)
    outstanding_balance: Mapped[float] = mapped_column(Float, default=0)
    overdue_amount: Mapped[float] = mapped_column(Float, default=0)
    installments_overdue: Mapped[int] = mapped_column(Integer, default=0)
    last_payment_date: Mapped[date | None] = mapped_column(Date)
    next_due_date: Mapped[date | None] = mapped_column(Date)
    as_of: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str | None] = mapped_column(String(60))
    updated_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, onupdate=utcnow)


class ContractTemplate(TimestampMixin, Base):
    __tablename__ = "contract_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(10), default="en")
    filename: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(500))
    fields: Mapped[list] = mapped_column(JSONType, default=list)
    field_mappings: Mapped[dict] = mapped_column(JSONType, default=dict)
    requires_signature: Mapped[bool] = mapped_column(Boolean, default=True)
    flatten_output: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class GeneratedContract(Base):
    __tablename__ = "generated_contracts"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("loan_applications.id", ondelete="CASCADE"), index=True)
    template_id: Mapped[int | None] = mapped_column(ForeignKey("contract_templates.id"))
    template_code: Mapped[str] = mapped_column(String(60))
    template_name: Mapped[str] = mapped_column(String(200))
    template_version: Mapped[int] = mapped_column(Integer, default=1)
    filename: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(500))
    field_values: Mapped[dict] = mapped_column(JSONType, default=dict)
    unfilled_fields: Mapped[list] = mapped_column(JSONType, default=list)
    requires_signature: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(30), default="GENERATED")  # GENERATED | SIGNED_UPLOADED | SUPERSEDED
    signed_document_id: Mapped[int | None] = mapped_column(ForeignKey("application_documents.id"))
    generated_by: Mapped[str] = mapped_column(String(200), default="Contract Agent")
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow)

    application = relationship("LoanApplication", back_populates="contracts")


class KnowledgeDocument(TimestampMixin, Base):
    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    doc_type: Mapped[str] = mapped_column(String(40), default="CREDIT_POLICY")
    scope: Mapped[str] = mapped_column(String(20), default="GLOBAL")  # GLOBAL | PRODUCT
    product_codes: Mapped[list] = mapped_column(JSONType, default=list)
    version_label: Mapped[str | None] = mapped_column(String(40))
    effective_date: Mapped[date | None] = mapped_column(Date)
    filename: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(500))
    mime_type: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="PROCESSING")  # PROCESSING | INDEXED | FAILED
    error: Mapped[str | None] = mapped_column(Text)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    embedding_model: Mapped[str | None] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    chunks = relationship("KnowledgeChunk", back_populates="document", cascade="all, delete-orphan")


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str | None] = mapped_column(String(500))
    content: Mapped[str] = mapped_column(Text)
    embedding = mapped_column(EmbeddingType)
    embedding_model: Mapped[str] = mapped_column(String(120), index=True)
    embedding_dim: Mapped[int] = mapped_column(Integer)

    document = relationship("KnowledgeDocument", back_populates="chunks")


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONType, default=dict)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, onupdate=utcnow)


class Integration(Base):
    __tablename__ = "integrations"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    config: Mapped[dict] = mapped_column(JSONType, default=dict)
    secrets_encrypted: Mapped[dict] = mapped_column(JSONType, default=dict)
    last_test_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean)
    last_test_message: Mapped[str | None] = mapped_column(Text)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, onupdate=utcnow)


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("loan_applications.id", ondelete="CASCADE"), index=True)
    agent: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(20), default="RUNNING")  # RUNNING | COMPLETED | FAILED
    provider: Mapped[str | None] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(120))
    mode: Mapped[str | None] = mapped_column(String(20))  # llm | deterministic | fallback
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    trace: Mapped[list] = mapped_column(JSONType, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(TZDateTime)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(255))
    body: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(255))
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    actor_email: Mapped[str | None] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(60), index=True)
    entity_id: Mapped[str | None] = mapped_column(String(60))
    details: Mapped[dict | None] = mapped_column(JSONType)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, index=True)
