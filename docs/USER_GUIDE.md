# Credexis user guide

<img src="assets/credexis-logo.svg" alt="Credexis" width="320">

This guide explains how each role uses Credexis. Find your role in the contents and read **Getting started** first.

**Contents**

1. [Getting started](#1-getting-started)
2. [Relationship Manager, Customer Care and Sales Officer](#2-originators-relationship-manager-customer-care-sales-officer)
3. [Head of Credit](#3-head-of-credit)
4. [Credit Analyst](#4-credit-analyst)
5. [Chief Credit Officer and other approvers](#5-chief-credit-officer-and-other-approvers)
6. [Credit Quality Control](#6-credit-quality-control)
7. [Operations](#7-operations)
8. [Reports](#8-reports)
9. [Administrator](#9-administrator)
10. [Auditor](#10-auditor)
11. [Reference: statuses, rules and expressions](#11-reference)

---

## 1. Getting started

### Signing in

Open the address your administrator gave you and sign in with your work e-mail and password. If you were given a temporary password, Credexis asks you to choose your own before you continue: at least 10 characters, mixing three of lower case, upper case, digits and symbols. After 5 failed attempts the account is locked for 15 minutes (your bank may use different limits).

### The screen

- **Sidebar.** The pages your role can use. Most people see *Dashboard* and *Applications*; configuration pages appear only for the roles that manage them.
- **Notifications.** The bell at the top right. Credexis notifies you when a file reaches your queue, is returned to you or is decided. Select a notification to open the application.
- **Dashboard.** *Your queue* lists the applications waiting for you, oldest first, with how long each has been in its stage. Files past their service level are flagged. The cards below show the pipeline and key figures for the applications you can see.
- **Applications.** Search by reference, customer name, national ID or CIF. *My queue* shows what needs you now; *All visible* shows everything you are allowed to see, and originators also have *Created by me*.

### Reading an application

Every application page has the same layout:

- The **header** shows the customer, status, reference, product, amount and the people involved, with the actions you can take now as buttons.
- The **stage track** shows where the file is in the journey.
- The **tabs** hold the detail: *Application*, *AI credit overview*, *Analysis and decision*, *Documents*, *Contracts*, *Quality control*, *Execution* and *History*.

Content written by an AI agent has a **brass left margin** and starts with a line such as "Written by the Credit Overview Agent". Treat it as preparation for your judgement, not a decision.

### Asking the credit policy

On the *AI credit overview* tab and on the *Credit policy library* page you can type a question such as "Is a guarantor needed above 30,000?". The answer quotes the policy passages it used, with references such as `KB-1#4`.

---

## 2. Originators: Relationship Manager, Customer Care, Sales Officer

You create applications, upload the customer's documents, prepare and sign contracts with the customer, and fix anything returned to you.

### Create an application

1. Go to **Applications** and select **New application**.
2. Choose the **product**. The form adapts to it: purposes, limits, extra fields, collateral and guarantor sections.
3. Fill in the customer, employment, financial obligations and the request. The panel on the right recalculates the installment, the debt burden ratio and the policy checks as you type, so you can see breaches before submitting.
4. Add collateral and guarantors if the product needs them.
5. Select **Save draft**. You can come back to a draft at any time.

### Upload documents and submit

1. Open the draft and go to the **Documents** tab. The *Required documents* list shows what the product needs for this customer.
2. Choose the document type, pick the file (PDF, image, Word or Excel, up to 25 MB) and select **Upload**.
3. When every mandatory document is on file, select **Submit application**. Credexis checks completeness and tells you exactly what is missing if it refuses.

On submission the **Credit Overview Agent** prepares the credit memo and the file goes to the Head of Credit.

### When a file is returned to you

If the Head of Credit, the analyst or the approver needs more information, the file comes back with status *Returned to originator for information* and their notes at the top of the page. Edit the application or upload documents, then select **Submit application** again.

### Prepare and sign the contracts

After final approval the status becomes *Approved - contract preparation & signing* and you are notified.

1. Open the **Contracts** tab. The Contract Agent has filled each contract with the approved terms; the special-conditions clause it drafted is shown above them.
2. Select **Contract** to open each PDF, check it, print it and have the customer sign.
3. For each contract, select **Upload signed** and choose the scanned signed copy.
4. Upload any documents the approval conditions require (for example a salary assignment acknowledgement) on the **Documents** tab.
5. Select **Submit to Quality Control**. Credexis refuses if a contract still lacks its signed copy.

If the approved terms change, select **Regenerate** to produce fresh contracts. Earlier versions are kept as *superseded*.

### When QC returns a file

The status becomes *Returned by quality control* with the officer's notes. Fix what was asked, usually by uploading a missing or corrected document or signed copy, and select **Submit to Quality Control** again.

---

## 3. Head of Credit

You receive every submitted application, assign it to an analyst, and you own the products and the credit policy library.

### Assign applications

1. Open an application from *Your queue* (status *Pending assignment*).
2. Read the **AI credit overview**: recommendation, risk rating, policy findings and suggested conditions.
3. Select **Assign to analyst**, choose the analyst and add a note if needed.

Or select **Return to originator** with notes if the file is incomplete. You can reassign a file that is already under analysis.

### Manage loan products

Go to **Loan products**.

- **New product** starts a draft. **Clone** (copy icon) duplicates an existing product as a new draft.
- The tabs of the product editor:
  - **General**: code, name, category, currency, eligible employment types, loan purposes, standard approval conditions and a short policy summary the agents read.
  - **Limits & pricing**: amount, tenor, age, age at maturity, maximum DBR and LTV, minimum income and length of service; standard, floor and ceiling rates; admin fee and insurance.
  - **Collateral & guarantors**: whether collateral is required, accepted types and minimum coverage; when a guarantor is required, as an expression.
  - **Policy rules**: your own rules. Each has a code, a description, a *must be true* expression, an optional *only when* expression, a severity (*Hard* needs an approved exception; *Soft* is advisory) and a policy reference. Use the flask button to test an expression against a sample applicant.
  - **Documents**: required documents with the stage they are needed at and an optional condition, for example a vehicle registration only when a vehicle is pledged.
  - **Contracts**: which contract templates to generate and when, in order.
  - **QC checklist**: the checks Credit QC must complete, with an optional automatic check expression.
  - **Extra fields**: product-specific fields the originator fills in, available to rules as `extra.<key>`.
  - **Test run**: runs the saved product against a sample applicant.
- **Activate** makes the product available to originators. Credexis refuses if a bound contract template is missing.
- Saving an active product creates a **new version**. Applications already submitted keep the version they were submitted under.

### Manage contract templates

Go to **Contract templates** (shared with the administrator).

1. Prepare the contract in your PDF editor and add **form fields** where the data goes. Name fields after the data with double underscores, for example `customer__full_name`, `approved__amount`, `application__reference`, and they fill themselves.
2. Select **Upload template**, give it a code and name, and choose whether the customer must sign it.
3. For other fields, type an **expression** in *Value expression*, for example `fmt_money(approved.amount)` or `number_to_words(approved.amount, approved.currency)`.
4. Select **Check with sample data** to see every field's value, or **Sample filled** to open a filled PDF.
5. To change the wording, upload a **new version**; mappings for fields that still exist are kept.

### Manage the credit policy library

Go to **Credit policy library**.

1. Select **Add document**, give it a title, type and version, and choose whether it applies to all products or selected ones.
2. Upload a PDF, Word, Markdown or text file. Clear numbered headings help the agents cite sections precisely.
3. The document is indexed in the background; the badge shows the number of passages when it is ready. Select it to read the passages the agents will see.
4. **Retire** removes a document from retrieval without deleting it; **Re-index** rebuilds its passages.

---

## 4. Credit Analyst

You analyse the applications assigned to you and recommend a decision.

1. Open the application from *Your queue* (status *Under credit analysis*).
2. Read the **AI credit overview**. Policy findings link to the policy passages in the *Policy sources* panel. Check the bureau and exposure panel.
3. Review the **Application** and **Documents** tabs. Open documents to verify income and identity.
4. Go to **Analysis and decision**:
   - Choose the **recommendation**: approve, approve with conditions, or decline.
   - Set the **proposed amount, tenor and rate**. The panel on the right recalculates the installment, DBR and LTV and lists any hard limit breached.
   - Edit the **conditions**, one per line. They start from the AI's suggestions.
   - Under **Policy exceptions**, request an exception for every hard limit the proposed terms breach (see below).
   - Under **Correspondence**, embed the e-mails that support your study (see below).
   - Write your **comments**: your own assessment of repayment capacity, risks and mitigants.
   - Say whether you **agree with the AI overview**. Your answer is used to measure AI quality.
5. Select **Save draft** to continue later, or **Submit recommendation**. Credexis routes the file to the approver named by the approval authority matrix for the proposed amount.

If the file lacks information, select **Return to originator** with notes. If the approver sends it back to you, their notes are in *History* and you can revise and resubmit.

### Requesting policy exceptions

Exceptions are granted by the **exception authority**: the Chief Credit Officer unless your administrator has named another role.

1. The **Policy exceptions** panel lists every hard limit the proposed terms breach, with the actual value and the limit. Select **Request exception** next to a breach, or **Request other exception** for a deviation the rules do not catch, such as a missing document or a pricing concession.
2. For a breach, Credexis fills in the exception, the policy requirement and the actual value. For another exception, name it and choose the category (policy, pricing, documentation or other). Write your **justification** (at least 20 characters) and any **mitigants**, and tick the embedded e-mails that support the request.
3. Select **Send to Chief Credit Officer** (or the role your administrator named). The exception authority is notified and sees the file in *Your queue*, even while it is still with you.
4. Each request shows its status: *Pending*, *Approved* (with any conditions the authority attached), *Rejected* (with the reason) or *Withdrawn*. You can **Withdraw** a pending request and request it again with a better case.

You cannot submit an approve recommendation while a breach has no exception request or an exception was rejected: change the terms, withdraw and re-request, or recommend a decline. Pending requests can travel with the recommendation; the file cannot be approved until they are decided.

### Embedding e-mails in the study

Correspondence with the customer, the branch or other departments can be part of the credit study.

- Select **Add .eml or .msg** and choose a message saved from Outlook or any mail client. Credexis reads the sender, recipients, date, subject and text, keeps the original file in the *Correspondence* document category, and stores attachments of allowed types as documents. Attachments of other types are listed but not stored.
- Or select **Paste** and paste the message text with its subject and sender, then select **Add to study**.
- Expand an e-mail to read it, open its attachments or download the original. Fill in **Why it matters** (shown to the approver above the message), and use **Include in the credit study** to choose whether it is part of the study the approver sees.
- **Delete** removes the e-mail and its stored files. An e-mail that supports an open exception request cannot be deleted.

E-mail content is shown as plain text; links and images in HTML messages are never loaded.

---

## 5. Chief Credit Officer and other approvers

The approval authority matrix decides who approves, by amount. By default the Chief Credit Officer approves every application.

1. Open the application from *Your queue* (status *Pending final approval*).
2. Read the analyst's recommendation on **Analysis and decision**, the **AI credit overview** and the documents.
3. Select one of:
   - **Approve**: confirm or change the final terms and conditions. The dialog lists the approved exceptions; their conditions are added to the approval conditions. If the final terms breach a hard limit that has no approved exception, only the exception authority can approve, by ticking the box that grants these exceptions; anyone else must send the file back to the analyst to request them.
   - **Decline**: notes are required. The originator is notified.
   - **Send back to analyst**: notes are required.
   - **Return to originator**: notes are required.

On approval the **Contract Agent** prepares the contracts and the originator is notified.

### Deciding policy exceptions

If you are the exception authority (the Chief Credit Officer by default), files with pending exception requests appear in *Your queue* as soon as the analyst requests them, and the *Analysis and decision* tab shows a badge with the number pending.

1. Open the **Policy exceptions** panel. Each request shows the breach, the policy requirement and actual value, the analyst's justification and mitigants, and the e-mails offered as support.
2. Select **Approve** and add any conditions (one per line), or **Reject** with a reason. The analyst is notified.

A file cannot be approved while an exception is pending or rejected. When a file is declined or cancelled, pending requests are withdrawn automatically. Approved exceptions are checked again by the QC Agent before disbursement.

---

## 6. Credit Quality Control

You check the file before money leaves the bank.

1. Open the application from *Your queue* (status *Pending credit quality control*).
2. Go to **Quality control**. The QC Agent has pre-checked the file in five groups: approval conditions, contracts, documents, policy exceptions and the product's QC checklist. Each item is marked *Pass*, *Fail* or *Verify*, with the agent's note and links to the evidence documents.
3. For every *Verify* or *Fail* item, open the evidence and choose **Verified**, **Waive** (a note is required) or **Fail**. To overrule an item the agent passed, select **Override agent result**.
4. When nothing is open, select **Clear QC - send to Operations**. Credexis refuses while any item is unresolved.
5. Or select **Return to originator** with notes describing what to fix. If a file keeps coming back, the Head of Credit is alerted after the number of returns set by your administrator.

Select **Re-run pre-check** after the originator replaces documents, if needed.

---

## 7. Operations

1. Open the application from *Your queue* (status *Pending execution*).
2. Check the approved terms on **Analysis and decision** and the **Execution** tab, which shows the repayment schedule.
3. Select **Execute & disburse**. Credexis books the loan in core banking and records the loan account number. To record a loan you booked yourself, or if the core banking connection is unavailable, enter the loan account number in the dialog.
4. If something is wrong, select **Return to QC** with notes.

---

## 8. Reports

**Reports** is available to administrators, auditors, the Head of Credit, the Chief Credit Officer, Credit QC and Operations.

Choose a **period** (last 30 or 90 days, month to date, year to date, last 12 months, all time or custom dates), a **product** and a **branch**. The filters apply to every report.

| Report | What it lists |
|---|---|
| **Overview** | Totals for the period: applications, approved and declined (count and amount), approval rate, average decision time, loans past due and amount overdue, files over their service level and pending exceptions. Charts show decisions by month and loans by days past due; select a tile, a bar or a band to open the detailed report. The **Table** button shows the monthly figures as a table. |
| **Approved** | Every approved application with the requested and approved terms, the approver, approval date, exceptions granted and current status. |
| **Declined** | Every declined application with the stage it was declined at, who declined it and the reason. |
| **Past due** | Disbursed loans that are late, with days past due, overdue amount, installments overdue, outstanding balance and last payment. Filter by band (for example *31-60 days*) or include loans that are current. |
| **Delayed in process** | Open applications that have been at their current stage longer than its service level, with the stage, the person or role it is waiting on and the hours over. |
| **Exceptions** | Every exception request with its status, who requested and decided it, and the conditions attached. |

Every report can be downloaded with **Export CSV**; exports are recorded in the audit trail.

Repayment status comes from core banking. Credexis refreshes it in the background when it is older than the age your administrator sets; the line under the filters shows when it was last refreshed. The Head of Credit, the Chief Credit Officer, Operations and administrators can select **Refresh from core banking**.

---

## 9. Administrator

### Users and roles

**Users & roles** lists every user. **Add user** creates an account with one or several roles, a branch and a department; Credexis shows a temporary password once, and the user must change it at first sign-in. **Edit** changes roles or deactivates the account; the key button resets the password. You cannot remove your own administrator role or deactivate yourself.

Branches matter: originators can see and work on applications from their own branch.

### Integrations

Each card has a mode, its settings, secret fields and **Test connection**. Secrets are encrypted when saved and are never displayed again; leave a secret blank to keep the stored value.

| Integration | Options |
|---|---|
| Large Language Model | *Anthropic Claude* (API key), *OpenAI-compatible endpoint* (base URL, model and key, for on-premise models), or *Deterministic* (no AI calls). |
| Embeddings | *Built-in local model* (on-premise, no calls) or an *OpenAI-compatible embeddings endpoint*. Changing the model or dimensions requires re-indexing the library. |
| Core banking, Credit bureau | *Simulated (demo)* or *REST adapter* (base URL, key, header). See [INTEGRATIONS.md](INTEGRATIONS.md). |
| E-mail (SMTP) | Host, port, user, sender, TLS. In-app notifications always work. |
| Document storage | *Local volume* or *S3-compatible* (bucket, endpoint, region, keys). |

### AI agents

Each agent has an **Enabled** switch, a **model**, an **effort** level (higher reasons more thoroughly and costs more), output and tool-round limits, a **fallback** switch that lets the provider use another model when the primary is unavailable, and its **instructions**. **Restore default instructions** undoes your edits. **Recent runs** lists every run with mode, model, tool calls, tokens and errors. When no AI provider is connected, agents run in deterministic mode and the page says so.

### System settings

- **Institution**: names, licence, address, currencies, time zone, brand colour and logo. Contracts can use these as `bank.*`.
- **Workflow & approvals**: approval authority tiers (the last must be unlimited), service levels in hours per stage, the reference prefix, the role that decides **policy exceptions** (the Chief Credit Officer by default), and these rules: signed contracts required before QC, AI overview required before assignment, originators allowed to cancel, and the number of QC returns before the Head of Credit is alerted.
- **Reporting**: the days-past-due bands used by the past-due report (by default 30, 60 and 90 days, giving 1-30, 31-60, 61-90 and 91+) and how old repayment data may be before it is refreshed.
- **Retrieval**: passage size, overlap, passages per search and minimum relevance.
- **Security**: password length, failed sign-ins before lockout and lockout duration.
- **System**: version, database, job mode and counts.

---

## 10. Auditor

Auditors can open every application, product and template without changing anything. **Audit trail** lists every sign-in, configuration change, workflow action and document event with the user, time and IP address; filter by action (for example `workflow.` or `product.`) or by user, and select an entry to see its details. Each application's **History** tab lists its workflow events and every AI agent run with the tools the agent called.

---

## 11. Reference

### Application statuses

| Status | Meaning | Waiting for |
|---|---|---|
| Draft | Being prepared | Originator |
| Submitted - AI review in progress | AI overview running | System |
| Pending assignment (Head of Credit) | Ready to assign | Head of Credit |
| Under credit analysis | Being analysed | Assigned analyst |
| Pending final approval | Recommendation made | Approver |
| Approved - contract preparation & signing | Contracts ready | Originator |
| Pending credit quality control | Signed file submitted | Credit QC |
| Returned by quality control | Needs fixing | Originator |
| Pending execution (Operations) | Cleared by QC | Operations |
| Executed / disbursed | Loan disbursed | |
| Returned to originator for information | Needs more information | Originator |
| Declined | Declined by the approver | |
| Cancelled | Withdrawn | |

### Built-in policy checks

Every product is checked against its own limits: amount range, tenor range, minimum age, age at maturity, maximum DBR, maximum LTV (secured products), minimum income, minimum length of service, eligible employment types, rate within the pricing band, accepted collateral types and coverage, and guarantors when required. Your own rules are added to these.

### Expressions

Expressions read the application and its calculations:

| Prefix | Examples |
|---|---|
| `customer.` | `full_name`, `national_id`, `date_of_birth`, `marital_status`, `city` |
| `employment.` | `employment_type`, `employer_name`, `monthly_net_salary`, `salary_transfer` |
| `financials.` | `existing_monthly_obligations`, `credit_card_limits` |
| `loan.` | `amount`, `tenor_months`, `purpose` |
| `metrics.` | `installment`, `dbr`, `ltv`, `age`, `age_at_maturity`, `employment_months`, `disposable_income`, `admin_fee` |
| `bureau.` | `score`, `grade`, `delinquencies_24m` |
| `exposure.` | `total_outstanding`, `total_monthly_installments`, `max_days_past_due_12m` |
| `approved.` | `amount`, `tenor_months`, `interest_rate`, `installment`, `currency` (after approval) |
| `collateral`, `guarantors`, `extra.`, `product.`, `bank.`, `today` | |

Operators: `+ - * / %`, comparisons, `and`, `or`, `not`, `in`, and `a if condition else b`. Functions include `min`, `max`, `round`, `len`, `any`, `all`, `sum`, `pluck`, `contains`, `default`, `concat`, `join`, `upper`, `title`, `fmt_money`, `fmt_pct`, `fmt_date`, `number_to_words`, `add_days`, `add_months`, `years_between` and `numbered`. The full list is under *Available variables and functions* on the product's *Policy rules* tab.
