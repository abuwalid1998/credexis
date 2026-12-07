<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/credexis-logo-dark.svg">
    <img src="docs/assets/credexis-logo.svg" alt="Credexis" width="440">
  </picture>
</p>

<p align="center">
  <b>Agentic loan origination for retail banking.</b><br>
  AI agents read every application against your credit policy, draft the contracts and pre-check quality control,<br>
  while your people make every credit decision.
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="docs/SOLUTION_OVERVIEW.md">Solution overview</a> ·
  <a href="docs/USER_GUIDE.md">User guide</a> ·
  <a href="docs/DEPLOYMENT.md">Deployment</a> ·
  <a href="docs/INTEGRATIONS.md">Integrations</a>
</p>

<p align="center">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-14213d">
  <img alt="FastAPI" src="https://img.shields.io/badge/API-FastAPI-0f766e">
  <img alt="React 18" src="https://img.shields.io/badge/UI-React%2018-0f766e">
  <img alt="PostgreSQL + pgvector" src="https://img.shields.io/badge/DB-PostgreSQL%20%2B%20pgvector-14213d">
  <img alt="Docker" src="https://img.shields.io/badge/deploy-Docker%20Compose-b8892b">
</p>

---

![AI credit overview](docs/assets/screenshots/ai-credit-overview.png)

## What Credexis does

Credexis runs the full retail lending journey, from the branch to disbursement, on one governed workflow. Every stage, role, product, rule, contract and agent can be configured, so any bank can adopt it without code changes.

![Retail loan workflow](docs/assets/workflow.svg)

| Stage | Who acts | What the agents prepare |
|---|---|---|
| **Submit** | Relationship Manager, Customer Care, Sales | The **Credit Overview Agent** pulls the bureau report and existing exposure, runs the product's policy rules, searches the credit policy library and writes a cited credit memo. |
| **Assign** | Head of Credit | The memo, risk rating and policy breaches are ready before anyone opens the file. |
| **Analyse** | Credit Analyst | The analyst starts from the memo, adjusts the terms with live affordability, requests policy exceptions, embeds supporting e-mails and records whether they agree with the AI. |
| **Approve** | Chief Credit Officer, or whoever the approval authority matrix names for the amount | Every hard-limit breach needs an exception approved by the Chief Credit Officer (or the role the bank names). |
| **Sign contracts** | Originator with the customer | The **Contract Agent** drafts the special-conditions clause and fills the product's PDF contracts with the approved terms. |
| **Quality control** | Credit QC | The **QC Agent** checks every approval condition against the uploaded evidence, verifies signed contracts and mandatory documents, and pre-marks the product's QC checklist. QC clears the file or returns it with notes. |
| **Execute** | Operations | The loan is booked in core banking and the disbursement and repayment schedule are recorded. |

## Highlights

- **Agents that cite their sources.** Retrieval-augmented generation over your own credit policy: every finding links to the policy passage it relies on (`KB-1#4`), and every agent run is stored with its tool calls for audit.
- **People stay in charge.** Agents prepare and pre-check; only people assign, recommend, approve, clear QC and disburse. Segregation of duties is enforced in the workflow engine.
- **Products as configuration.** The Head of Credit creates products with their own code, limits, pricing, eligibility rules, required documents, contract templates, QC checklist and extra fields. Live products are versioned: a submitted application keeps the version it was submitted under.
- **A safe rule language.** Rules, document conditions, contract field mappings and QC checks use one sandboxed expression language (`metrics.dbr <= 45`, `number_to_words(approved.amount, approved.currency)`), with live testing against a sample applicant.
- **Fillable PDF contracts.** Upload any AcroForm PDF; fields named like `customer__full_name` map themselves, and anything else can be mapped with an expression.
- **Runs with or without an LLM.** Anthropic Claude in the cloud, any OpenAI-compatible endpoint on-premise (vLLM, Ollama), or a deterministic mode that makes no external calls at all. If the model is unavailable, the agents fall back to the deterministic engine and say so.
- **Built for a bank's infrastructure.** PostgreSQL with pgvector, Redis and Celery workers, local or S3-compatible document storage, encrypted integration secrets, account lockout, a full audit trail and Docker images that run as non-root.
- **Exceptions with a paper trail.** Analysts request an exception for each breached limit with a justification, mitigants and supporting e-mails; the Chief Credit Officer approves with conditions or rejects. Nothing is approved while an exception is pending or rejected.
- **E-mails inside the credit study.** Upload Outlook `.msg` or `.eml` files, or paste a message: sender, date, text and attachments are filed with the application and shown to the approver as plain text.
- **Reports for credit management.** Approved, declined, past-due (by days-past-due band, from core banking), delayed-in-process and exceptions reports, filtered by period, product and branch, with audited CSV export.
- **Retail first.** The data model and workflow are built for retail lending. Corporate lending is on the roadmap.

## Quick start

You need Docker with the Compose plugin.

```bash
git clone https://github.com/<your-org>/credexis-los.git
```

```bash
cd credexis-los && cp .env.example .env
```

Edit `.env` and set at least `CREDEXIS_SECRET_KEY` and `POSTGRES_PASSWORD`, then start the stack:

```bash
docker compose up -d --build
```

Open <http://localhost:8080>. To fill the demo bank with applications at every stage of the workflow:

```bash
docker compose exec api python scripts/demo_flow.py --base http://localhost:8000
```

### Demo accounts

Demo data is seeded when `CREDEXIS_SEED_DEMO_DATA=true`. The sign-in page lists each role with a one-click fill.

| Role | E-mail | Password |
|---|---|---|
| Administrator | `admin@credexis.local` | `ChangeMe!2026` |
| Head of Credit | `hoc@credexis.local` | `Demo@2026` |
| Credit Analyst | `analyst@credexis.local` | `Demo@2026` |
| Chief Credit Officer | `cco@credexis.local` | `Demo@2026` |
| Relationship Manager | `rm@credexis.local` | `Demo@2026` |
| Customer Care | `care@credexis.local` | `Demo@2026` |
| Sales Officer | `sales@credexis.local` | `Demo@2026` |
| Credit Quality Control | `qc@credexis.local` | `Demo@2026` |
| Operations | `ops@credexis.local` | `Demo@2026` |
| Auditor | `auditor@credexis.local` | `Demo@2026` |

The demo bank comes with three products (`PL-STD` personal loan, `AUTO-01` auto loan and `HOME-01` housing loan), six contract templates and a sample retail credit policy.

### Connect an AI provider

The stack starts in deterministic mode. To switch the agents to Claude, sign in as the administrator, open **Integrations**, choose **Anthropic Claude**, paste the API key and select **Test connection**. You can also set `CREDEXIS_ANTHROPIC_API_KEY` in `.env` before the first start. Models, effort and instructions for each agent are under **AI agents**.

## Screens

| | |
|---|---|
| ![Dashboard](docs/assets/screenshots/dashboard.png) **Dashboard.** Each person's queue, pipeline by stage, service levels and AI agreement rate. | ![Analyst recommendation](docs/assets/screenshots/analyst-recommendation.png) **Analysis.** Proposed terms with live affordability and policy checks. |
| ![Contracts](docs/assets/screenshots/contracts.png) **Contracts.** Filled PDFs and AI-drafted special conditions, ready to sign. | ![Quality control](docs/assets/screenshots/quality-control.png) **Quality control.** The QC Agent's pre-check, with evidence links. |
| ![Product rules](docs/assets/screenshots/product-rules.png) **Product configuration.** Rules in a sandboxed expression language. | ![Template mapping](docs/assets/screenshots/contract-template-mapping.png) **Contract templates.** Map PDF form fields to application data. |
| ![Policy library](docs/assets/screenshots/policy-library.png) **Credit policy library.** The documents the agents retrieve and cite. | ![AI agents](docs/assets/screenshots/ai-agents.png) **AI agents.** Model, effort and instructions per agent. |
| ![Policy exceptions](docs/assets/screenshots/policy-exceptions.png) **Policy exceptions.** Requested by the analyst, decided by the Chief Credit Officer, with the e-mails behind them. | ![Reports](docs/assets/screenshots/reports.png) **Reports.** Decisions, arrears, delays and exceptions, with CSV export. |

## Architecture

```
            browser
               │  HTTPS (TLS at your reverse proxy / load balancer)
        ┌──────▼──────┐
        │  web        │  nginx: React app + /api reverse proxy, security headers
        └──────┬──────┘
        ┌──────▼──────┐        ┌──────────────┐
        │  api        │───────▶│  redis       │  job queue
        │  FastAPI    │        └──────┬───────┘
        └──┬───────┬──┘        ┌──────▼───────┐
           │       │           │  worker      │  Celery: AI agents, contract filling,
           │       │           │              │  QC pre-check, policy indexing
           │       │           └──┬────────┬──┘
     ┌─────▼───────▼──────────────▼─┐   ┌──▼──────────────────────────────┐
     │  PostgreSQL + pgvector       │   │  LLM: Claude / on-prem / none   │
     │  data, audit, embeddings     │   │  core banking, credit bureau,   │
     └──────────────────────────────┘   │  SMTP, S3-compatible storage    │
                                        └─────────────────────────────────┘
```

| Layer | Technology |
|---|---|
| API | Python 3.12, FastAPI, SQLAlchemy 2, Pydantic 2 |
| Jobs | Celery with Redis |
| Data | PostgreSQL 16 with pgvector (SQLite for development and tests) |
| AI | Anthropic Messages API with tool use, any OpenAI-compatible endpoint, or a deterministic engine |
| Retrieval | Heading-aware chunking, pgvector cosine search with a lexical boost, built-in local embedder or an embeddings endpoint |
| Documents | pypdf for AcroForm filling, reportlab for the starter templates, local volume or S3 |
| Web | React 18, TypeScript, Vite, Tailwind CSS, served by unprivileged nginx |

```
credexis-los/
├── backend/            FastAPI app, agents, workflow engine, seed data, tests
│   ├── app/ai/         agents, LLM providers, RAG, embeddings, prompts
│   ├── app/services/   workflow, policy engine, contract engine, storage, audit
│   ├── app/api/        REST routes (OpenAPI at /api/v1/docs)
│   └── scripts/        demo_flow.py
├── frontend/           React app and nginx config
├── docs/               solution overview, user guide, deployment, integrations
├── docker-compose.yml
└── docker-compose.prod.yml
```

## Development

```bash
cd backend && pip install -r requirements.txt pytest && python -m pytest -q
```

```bash
cd backend && uvicorn app.main:app --reload
```

```bash
cd frontend && npm install && npm run dev
```

The dev server on <http://localhost:5173> proxies `/api` to the backend on port 8000. Without configuration the backend uses SQLite and runs agent jobs in background threads. To run the tests on PostgreSQL, point `CREDEXIS_TEST_DATABASE_URL` at an empty database.

## Documentation

- [Solution overview](docs/SOLUTION_OVERVIEW.md): the business case, the workflow, the agents and the control framework.
- [User guide](docs/USER_GUIDE.md): step-by-step instructions for every role.
- [Deployment guide](docs/DEPLOYMENT.md): servers, configuration, TLS, backups, scaling and upgrades.
- [Integrations](docs/INTEGRATIONS.md): the adapter contract for core banking and the credit bureau, LLM and storage options.

## Roadmap

- Corporate and SME lending: group exposure, financial spreading, committee approvals.
- Single sign-on with OpenID Connect and LDAP group to role mapping.
- E-signature providers for remote contract signing.
- Portfolio monitoring and early-warning agents after disbursement.
- Arabic and other right-to-left interfaces and contract templates.

## Security

Report vulnerabilities privately to the maintainers rather than in a public issue. See the security section of the [deployment guide](docs/DEPLOYMENT.md#security-checklist) before going live.
