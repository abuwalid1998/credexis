# Credexis solution overview

<img src="assets/credexis-logo.svg" alt="Credexis" width="360">

**Credexis** is a loan origination system for retail banking in which AI agents do the reading, checking and drafting, and bank staff make every credit decision. It is a general product: the institution profile, products, policies, contracts, approval authority, service levels, agents and integrations are all configured in the application.

This document is for credit, risk, operations and technology leaders evaluating Credexis.

## 1. The problem

Retail lending is high in volume and low in margin, but every file still passes through the same expert hands:

- **Analysts spend most of their time collecting, not judging.** A typical file means pulling the bureau report and existing exposure, recalculating the debt burden ratio, checking a dozen policy limits and finding the policy clause that applies, before any assessment starts.
- **Contracts are retyped.** Approved terms and conditions are copied by hand into several contracts per loan, and every copy is a chance for error.
- **Quality control finds problems late.** A missing signature or an unmet condition is discovered at the last control point, and the file goes back to the branch.
- **Policy lives in documents nobody can search.** Staff ask colleagues instead of the policy, and answers drift.

## 2. The solution

Credexis puts the whole journey on one governed workflow and adds three agents at the points where work piles up.

![Retail loan workflow](assets/workflow.svg)

### The workflow

| # | Stage | Owner | Outcome |
|---|---|---|---|
| 1 | Application submitted | Relationship Manager, Customer Care or Sales Officer | Complete application with mandatory documents; the AI credit overview starts automatically. |
| 2 | Assignment | Head of Credit | Assigned to a credit analyst, or returned for information. |
| 3 | Credit analysis | Credit Analyst | Recommendation with proposed terms and conditions, exception requests for any policy breach, and the supporting e-mails embedded in the study. |
| 4 | Final approval | Chief Credit Officer, or the role the approval authority matrix names for the amount | Policy exceptions decided by the exception authority (the Chief Credit Officer by default); then approved (with terms and conditions), declined, sent back to the analyst or returned. |
| 5 | Contracts and signing | The originator, with the customer | Filled contracts are printed, signed and the signed copies uploaded. |
| 6 | Credit quality control | Credit QC | Cleared to Operations, or returned to the originator with notes. |
| 7 | Execution | Operations | Loan booked and disbursed; repayment schedule recorded. |

Every move is checked by the workflow engine: only the right role can act at each stage, notes are mandatory when a file is returned or declined, and approvers are chosen by the approval authority matrix. Each stage has a service level in hours; overdue files are flagged on dashboards.

### Policy exceptions and correspondence

When the proposed terms breach a hard limit, the analyst requests an exception for that rule, with a justification, mitigants and the e-mails that support it. The request goes straight to the **exception authority** (the Chief Credit Officer unless the administrator names another role), who approves it, with conditions if needed, or rejects it with a reason. An approve recommendation cannot be submitted while a breach has no request or a request was rejected, and the file cannot be approved while any request is pending. The conditions attached to approved exceptions become approval conditions, so they flow into the contracts and the QC checklist, and the QC Agent confirms before disbursement that every breach was covered by an approved exception.

E-mails that bear on the decision, from the customer, the branch or other departments, are embedded in the credit study: the analyst uploads the message saved from Outlook or any mail client (.msg or .eml) or pastes it, and adds a note on why it matters. Credexis reads the sender, recipients, date and text, files the original and its attachments with the application documents, and shows the message as plain text to the approver. Every exception decision and embedded e-mail is recorded in the application history and the audit trail.

### Reports

The **Reports** area gives credit management, QC, Operations and auditors one view of the portfolio, filtered by period, product and branch:

- **Overview**: decisions by month, approval rate, average time to decision, arrears by days-past-due band, files over their service level and pending exceptions.
- **Approved** and **Declined** loans, with terms, approver, reasons and the exceptions granted.
- **Past due**: disbursed loans in arrears, with days past due, overdue amount and outstanding balance, by configurable band (1-30, 31-60, 61-90, 91+ days by default). Repayment status is read from core banking in the background.
- **Delayed in process**: open files over the service level of their current stage, and whom they are waiting on.
- **Exceptions**: every exception request and its decision.

Every report exports to CSV, and every export is audited.

### The agents

| Agent | Runs when | What it does | What it produces |
|---|---|---|---|
| **Credit Overview Agent** | An application is submitted | Calls tools to read the application and the product policy, calculate affordability, run the rule engine, fetch the bureau report and core-banking exposure, and search the credit policy library. | A credit memo: executive summary, applicant profile, repayment capacity, collateral assessment, strengths, risks with mitigants, policy findings with citations, suggested conditions, missing information, a risk rating and a recommendation. |
| **Contract Agent** | Final approval is given | Turns approval conditions into a formal special-conditions clause, selects the templates that apply to the product and the case, and fills them. | Filled PDF contracts with the approved amount, tenor, rate, installment, amount in words and conditions. Blank fields are reported. |
| **QC Agent** | The originator submits to QC | Checks each approval condition against the uploaded documents (reading their text), confirms signed copies of every contract, verifies mandatory documents and evaluates the product's QC checklist. | A pre-marked checklist with pass, fail or verify on each item, evidence links and observations for the QC officer. |
| **Policy Assistant** | Anyone asks a question | Searches the policy library. | An answer with citations. |

Agents never move a file. Their output is marked in the interface with a brass margin and the words "Written by the … Agent", so staff always know what was machine-written.

### Retrieval over your own policy

Credit policies, product programmes, procedures and circulars are uploaded to the **Credit policy library** as PDF, Word, Markdown or text. Credexis splits them along their headings, stores vector embeddings in PostgreSQL (pgvector), and retrieves passages with a hybrid of vector similarity and keyword overlap. Documents can apply to all products or to named products, and can be retired without deletion. Each retrieved passage carries a reference such as `KB-1#4` that appears next to the finding it supports.

## 3. Configuration without code

| Area | Who configures | What can be configured |
|---|---|---|
| **Loan products** | Head of Credit | Code, name, category, currency; amount, tenor, age, income, service, DBR and LTV limits; pricing band, fees and insurance; collateral and guarantor policy; eligible employment types; purposes; custom eligibility rules (hard or advisory, with policy references); required documents with conditions; contract templates with conditions; QC checklist with automatic checks; extra application fields; standard conditions; a policy summary for the agents. |
| **Contract templates** | Head of Credit, Administrator | Upload fillable PDFs, map fields with expressions, preview with sample data, version, require signature, lock fields. |
| **Policy library** | Head of Credit, Administrator | Upload, scope to products, version, retire, re-index. |
| **Workflow** | Administrator | Reference prefix, approval authority tiers, the role that decides policy exceptions, service levels per stage, QC and assignment rules. |
| **Reporting** | Administrator | Days-past-due bands and how often repayment status is refreshed from core banking. |
| **AI agents** | Administrator | Enable or disable, model, effort, output limits, tool rounds, fallback model, instructions. |
| **Integrations** | Administrator | LLM provider, embeddings, core banking, credit bureau, e-mail, document storage. Secrets are encrypted and never displayed again. |
| **Institution** | Administrator | Names, licence, address, currencies, time zone, brand colour and logo (also available to contracts). |
| **Users** | Administrator | Users with one or several roles, branches and departments; password resets. |

Live products are versioned. Saving an active product creates a new version, and every application keeps a snapshot of the version it was submitted under, so policy changes never rewrite decisions already in progress.

### The expression language

One small, sandboxed language is used everywhere a rule is needed. It reads application data such as `customer.date_of_birth`, `employment.salary_transfer`, `loan.amount`, `metrics.dbr`, `bureau.grade`, `exposure.total_outstanding`, `approved.amount` and `bank.legal_name`, and offers helpers such as `fmt_money`, `number_to_words`, `add_months`, `years_between`, `pluck` and `concat`. Expressions are parsed against a whitelist; they cannot import, call arbitrary code or reach the file system. Every editor has a test button that evaluates the expression against a sample applicant.

## 4. Control framework

| Control | How Credexis enforces it |
|---|---|
| Segregation of duties | Role-based permissions per workflow action; originators cannot analyse or approve; analysts cannot approve. |
| Delegated authority | Approval authority matrix by amount; every hard-limit breach needs an exception approved by the exception authority, requested with a written justification. |
| Four-eyes on documentation | Credit QC reviews every file before disbursement; waivers require a note. |
| Explainability | Rule results show actual value, limit and policy reference; AI findings cite policy passages. |
| Auditability | Every sign-in, configuration change, workflow action and document event is in the audit trail with user and IP; every agent run is stored with model, tokens and tool calls. |
| Management information | Reports on approvals, declines, arrears, service-level breaches and exceptions, filtered by period, product and branch, with audited CSV export. |
| AI quality monitoring | Analysts record whether they agree with each AI overview; the dashboard reports the agreement rate. |
| Data protection | Integration secrets are encrypted at rest; uploads are type- and size-checked; documents can be kept on-premise; the LLM can run on-premise or be switched off. |
| Access security | Strong passwords, forced change of temporary passwords, lockout after failed sign-ins, signed session tokens. |

## 5. Deployment

Credexis ships as Docker images and runs on one server or several:

- **web**: nginx serving the interface and proxying the API, with security headers.
- **api**: FastAPI application, horizontally scalable.
- **worker**: Celery workers that run the agents, contract filling, QC pre-checks and policy indexing.
- **db**: PostgreSQL 16 with pgvector.
- **redis**: job queue.
- **init**: one-shot job that prepares the database and seeds initial data.

It can run entirely inside the bank's network: deterministic mode or an on-premise LLM, the local embedding model and local document storage. See the [deployment guide](DEPLOYMENT.md).

## 6. Scope and roadmap

This release covers **retail lending**: personal, auto, housing, education, cash-secured and salary-advance products for individuals. Planned next:

1. Corporate and SME lending: group exposure, financial statement spreading, credit committee approvals.
2. Single sign-on (OpenID Connect, LDAP groups to roles).
3. E-signature integration for remote signing.
4. Post-disbursement monitoring and early-warning agents.
5. Right-to-left interface and bilingual contracts.

## 7. Glossary

| Term | Meaning |
|---|---|
| DBR | Debt burden ratio: all monthly installments, including the new one, divided by net monthly income. |
| LTV | Loan-to-value: loan amount divided by the value of the collateral. |
| Hard rule | A policy limit whose breach needs an approved exception. |
| Soft rule | An advisory check that informs the analyst but does not block approval. |
| Originator | The Relationship Manager, Customer Care or Sales officer who submitted the application. |
| RAG | Retrieval-augmented generation: the agent searches the bank's own documents and cites them. |
