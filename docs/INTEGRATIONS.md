# Integrations

All integrations are configured by an administrator under **Administration > Integrations** and can be tested from there. Secrets (API keys, passwords) are encrypted with Fernet before they are stored and are never returned by the API.

| Integration | Modes | Used for |
|---|---|---|
| Large Language Model | Anthropic Claude, OpenAI-compatible, Deterministic | The four AI agents |
| Embeddings | Built-in local model, OpenAI-compatible | Indexing and searching the credit policy library |
| Core banking | Simulated, REST adapter | Customer exposure; booking the loan at execution; repayment status for the past-due report |
| Credit bureau | Simulated, REST adapter | Credit report for the overview and policy rules |
| E-mail (SMTP) | Off, SMTP | Workflow e-mails in addition to in-app notifications |
| Document storage | Local volume, S3-compatible | Documents, templates, generated contracts, logo |

## Core banking and credit bureau: the REST adapter contract

Every bank's core and bureau are different, so Credexis talks to a thin **adapter** you place in front of them. The adapter is a small HTTP service that translates between your systems and the JSON below. In *REST adapter* mode Credexis calls it at the configured **Base URL**.

**Authentication.** If an API key is set, it is sent in the configured **Auth header**. With the default `Authorization` header the value is `Bearer <key>`; with any other header name the key is sent as is (for example `X-API-Key: <key>`).

**Errors.** Any non-2xx response or timeout is treated as unavailable. During the credit overview the agent records the source as unavailable and continues; at execution, Operations is asked to enter the account number manually.

### Core banking

#### `GET /health`

Returns any 2xx response. Used by **Test connection**.

#### `GET /customers/exposure?national_id=…&cif=…`

Called when the credit overview is prepared. Either parameter may be empty.

```json
{
  "source": "core_banking",
  "cif": "C1234567",
  "customer_since": "2014-03-01",
  "segment": "Mass",
  "salary_domiciled": true,
  "average_balance_6m": 2450.75,
  "existing_loans": [
    {
      "account": "LA10293847",
      "product": "Personal Loan",
      "original_amount": 12000,
      "outstanding": 6400.5,
      "monthly_installment": 260.0,
      "days_past_due": 0
    }
  ],
  "total_outstanding": 6400.5,
  "total_monthly_installments": 260.0,
  "max_days_past_due_12m": 0
}
```

The fields are available to rules and contracts as `exposure.*`.

#### `POST /loans`

Called when Operations selects **Execute & disburse** without entering an account number. Request:

```json
{
  "reference": "LN-2026-000123",
  "cif": "C1234567",
  "national_id": "900100201",
  "amount": 18000,
  "tenor_months": 60,
  "interest_rate": 7.25
}
```

Amounts are in the application's currency. Response:

```json
{ "loan_account_number": "LN0012345678", "status": "BOOKED" }
```

`loan_account_number` is required. The whole response is stored with the execution record.

#### `POST /loans/status`

Called by the background job that refreshes repayment status for the past-due report, in batches of up to 200 loans. It runs when the stored status is older than the age set under *System settings, Reporting* (24 hours by default) and when someone selects **Refresh from core banking**. Request:

```json
{ "accounts": ["LN0012345678", "LN0012345679"] }
```

Response:

```json
{
  "loans": [
    {
      "loan_account_number": "LN0012345678",
      "status": "PAST_DUE",
      "days_past_due": 42,
      "outstanding_balance": 16250.40,
      "overdue_amount": 612.80,
      "installments_overdue": 2,
      "last_payment_date": "2026-10-25",
      "next_due_date": "2026-12-25",
      "as_of": "2026-12-07"
    }
  ]
}
```

`loan_account_number` is required. A missing `days_past_due` counts as 0, and a missing `status` becomes `PAST_DUE` or `CURRENT` from it. The past-due bands are worked out from `days_past_due`. Amounts are in the loan's currency and dates are ISO dates. Accounts missing from the response keep their previous status. If the call fails, the report keeps showing the last good data and says when it was refreshed and that the last refresh failed.

### Credit bureau

#### `GET /health`

Returns any 2xx response.

#### `GET /reports?national_id=…`

```json
{
  "source": "credit_bureau",
  "national_id": "900100201",
  "score": 712,
  "grade": "B",
  "active_facilities": 2,
  "external_monthly_obligations": 250,
  "delinquencies_24m": 0,
  "bounced_cheques_12m": 0,
  "inquiries_6m": 1,
  "report_date": "2026-12-07"
}
```

The fields are available to rules as `bureau.*`, for example `bureau.grade != 'D'`. `external_monthly_obligations`, together with the core-banking installments, is reconciled against the obligations the customer declared; a shortfall is raised as a risk for the analyst to resolve. Extra fields you return are kept and visible to the agents.

### Simulated mode

The simulated connectors return realistic, deterministic data derived from the national ID, so demos and tests are repeatable. Simulated repayment status is derived from the loan account number: about six loans in ten are current and the rest are spread across the past-due bands, never more days past due than the loan's age allows. Never use simulated mode with real customers.

## Large language model

| Mode | Settings | Notes |
|---|---|---|
| **Anthropic Claude** | API key; default model (`claude-opus-5-5`) | Agents use tool calling, prompt caching of their instructions, a configurable effort level, and server-side model fallback when enabled for the agent. |
| **OpenAI-compatible** | Base URL (for example `http://vllm.internal:8000/v1`), model, optional key | For models hosted inside the bank (vLLM, Ollama, TGI and similar). The model must support tool calling. |
| **Deterministic** | None | No external calls. The rule engine, retrieval and templates produce the overview, contracts and QC pre-check. |

Each agent can override the model and effort under **AI agents**. If a call fails, the agent falls back to the deterministic engine and the overview says so.

**What is sent to the model.** The agent's instructions; the application data the agent requests through its tools (customer, employment, financials, loan, collateral, guarantors); bureau and exposure results; rule results; retrieved policy passages; and, for the QC Agent, the extracted text of the documents it reads. Choose the on-premise or deterministic mode if this data must not leave your network.

## Embeddings

| Mode | Notes |
|---|---|
| **Built-in local model** | A hashing embedder that runs inside Credexis with no external calls. Good for policy documents written in consistent terminology. |
| **OpenAI-compatible** | Any `/embeddings` endpoint, on-premise or cloud. Set the model and dimensions. |

Changing the model or dimensions makes existing passages invisible to search until you **Re-index** each document in the policy library.

## Document storage

| Mode | Settings |
|---|---|
| **Local volume** | Files are stored under `CREDEXIS_STORAGE_DIR` (`/data/storage` in Docker, on the `storage` volume). Back up the volume. |
| **S3-compatible** | Bucket, endpoint URL (blank for AWS; set for MinIO or Ceph), region, prefix, access key and secret. Enable bucket encryption and versioning. |

Switching storage affects new files only. Copy existing objects to the new location before switching if you need them.

## E-mail

Set host, port, user, password, sender address and TLS. In-app notifications are always sent; e-mail is sent in addition when the integration is enabled.
