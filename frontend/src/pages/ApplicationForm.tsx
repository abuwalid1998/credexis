import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Plus, Trash2 } from "lucide-react";
import { api } from "../api";
import { money, pct } from "../format";
import { Alert, Badge, Button, Field, Input, PageHeader, Panel, RULE_TONE, Select, Spinner, TextArea, toast } from "../ui";

type Data = Record<string, any>;
const EMPTY: Data = {
  customer: { full_name: "", national_id: "", cif: "", date_of_birth: "", gender: "", marital_status: "", dependents: 0, nationality: "", mobile: "", email: "", address: "", city: "", id_expiry_date: "" },
  employment: { employment_type: "", employer_name: "", job_title: "", employment_start_date: "", monthly_net_salary: "", salary_transfer: true },
  financials: { other_monthly_income: 0, existing_monthly_obligations: 0, credit_card_limits: 0, monthly_expenses: 0 },
  loan: { amount: "", tenor_months: "", purpose: "", interest_rate: "", disbursement_account: "" },
  collateral: [], guarantors: [], extra: {}, notes: "",
};

const EMPLOYMENT = ["PUBLIC_SECTOR", "PRIVATE_SECTOR", "NGO", "SELF_EMPLOYED", "RETIRED", "UNEMPLOYED"];
const COLLATERAL = ["VEHICLE", "REAL_ESTATE", "CASH_DEPOSIT", "SALARY_ASSIGNMENT", "GOLD", "SHARES", "OTHER"];

function num(v: unknown) { return v === "" || v === null || v === undefined ? "" : Number(v); }

export default function ApplicationForm() {
  const { id } = useParams();
  const nav = useNavigate();
  const [products, setProducts] = useState<any[]>([]);
  const [productId, setProductId] = useState<number | "">("");
  const [data, setData] = useState<Data>(EMPTY);
  const [calc, setCalc] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    (async () => {
      const ps = await api("/products?status=ACTIVE");
      setProducts(ps);
      if (id) {
        const a = await api(`/applications/${id}`);
        setProductId(a.product_snapshot.id);
        setData({ ...EMPTY, ...a.data, customer: { ...EMPTY.customer, ...a.data.customer }, employment: { ...EMPTY.employment, ...a.data.employment }, financials: { ...EMPTY.financials, ...a.data.financials }, loan: { ...EMPTY.loan, ...a.data.loan } });
      }
      setLoading(false);
    })().catch((e) => setError(e.message));
  }, [id]);

  const product = useMemo(() => products.find((p) => p.id === productId), [products, productId]);

  useEffect(() => {
    if (!productId) return;
    const t = setTimeout(() => {
      api("/applications/calculate", { body: { product_id: productId, data } }).then(setCalc).catch(() => {});
    }, 400);
    return () => clearTimeout(t);
  }, [productId, data]);

  const set = (section: string, key: string, value: unknown) => setData((d) => ({ ...d, [section]: { ...d[section], [key]: value } }));
  const setList = (section: "collateral" | "guarantors", i: number, key: string, value: unknown) =>
    setData((d) => ({ ...d, [section]: d[section].map((x: any, j: number) => (j === i ? { ...x, [key]: value } : x)) }));

  const save = async () => {
    if (!productId) { setError("Choose a product first."); return; }
    setBusy(true); setError(null);
    try {
      const clean = { ...data, employment: { ...data.employment, monthly_net_salary: num(data.employment.monthly_net_salary) }, loan: { ...data.loan, amount: num(data.loan.amount), tenor_months: num(data.loan.tenor_months), interest_rate: data.loan.interest_rate === "" ? null : Number(data.loan.interest_rate) } };
      const a = id ? await api(`/applications/${id}`, { method: "PUT", body: { data: clean, product_id: productId } })
        : await api("/applications", { body: { product_id: productId, data: clean, channel: "BRANCH" } });
      toast(id ? "Draft saved" : `Draft ${a.reference} created`);
      nav(`/applications/${a.id}`);
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };

  if (loading) return <Spinner />;
  const c = data.customer, e = data.employment, f = data.financials, l = data.loan;
  const lim = product?.config?.limits;
  const m = calc?.metrics;
  const fails = (calc?.rules || []).filter((r: any) => r.status === "FAIL");

  return (
    <>
      <PageHeader title={id ? "Edit application" : "New loan application"} subtitle="Capture the customer's request. You can upload documents and submit on the next screen." />
      {error && <div className="mb-4"><Alert>{error}</Alert></div>}
      <div className="grid gap-5 xl:grid-cols-[1fr_340px]">
        <div className="space-y-5">
          <Panel title="Product">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Loan product">
                <Select value={productId} onChange={(ev) => setProductId(Number(ev.target.value) || "")} placeholder="Choose a product"
                  options={products.map((p) => ({ value: String(p.id), label: `${p.name} (${p.code})` }))} />
              </Field>
              {product && <div className="text-[13px] text-ink-soft sm:pt-6">{product.description}<br />{money(lim.min_amount, product.currency, 0)} to {money(lim.max_amount, product.currency, 0)}, {lim.min_tenor_months}–{lim.max_tenor_months} months, from {product.config.pricing.interest_rate}% p.a.</div>}
            </div>
          </Panel>

          <Panel title="Customer">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <Field label="Full name" className="lg:col-span-2"><Input value={c.full_name} onChange={(ev) => set("customer", "full_name", ev.target.value)} /></Field>
              <Field label="National ID"><Input value={c.national_id} onChange={(ev) => set("customer", "national_id", ev.target.value)} /></Field>
              <Field label="Customer number (CIF)" hint="Leave empty for new customers"><Input value={c.cif} onChange={(ev) => set("customer", "cif", ev.target.value)} /></Field>
              <Field label="Date of birth"><Input type="date" value={c.date_of_birth} onChange={(ev) => set("customer", "date_of_birth", ev.target.value)} /></Field>
              <Field label="ID expiry date"><Input type="date" value={c.id_expiry_date} onChange={(ev) => set("customer", "id_expiry_date", ev.target.value)} /></Field>
              <Field label="Gender"><Select value={c.gender} onChange={(ev) => set("customer", "gender", ev.target.value)} options={["FEMALE", "MALE"]} placeholder="Select" /></Field>
              <Field label="Marital status"><Select value={c.marital_status} onChange={(ev) => set("customer", "marital_status", ev.target.value)} options={["SINGLE", "MARRIED", "DIVORCED", "WIDOWED"]} placeholder="Select" /></Field>
              <Field label="Dependents"><Input type="number" min={0} value={c.dependents} onChange={(ev) => set("customer", "dependents", Number(ev.target.value))} /></Field>
              <Field label="Mobile"><Input value={c.mobile} onChange={(ev) => set("customer", "mobile", ev.target.value)} /></Field>
              <Field label="E-mail"><Input type="email" value={c.email} onChange={(ev) => set("customer", "email", ev.target.value)} /></Field>
              <Field label="Nationality"><Input value={c.nationality} onChange={(ev) => set("customer", "nationality", ev.target.value)} /></Field>
              <Field label="Address" className="lg:col-span-2"><Input value={c.address} onChange={(ev) => set("customer", "address", ev.target.value)} /></Field>
              <Field label="City"><Input value={c.city} onChange={(ev) => set("customer", "city", ev.target.value)} /></Field>
            </div>
          </Panel>

          <Panel title="Employment and income">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <Field label="Employment type"><Select value={e.employment_type} onChange={(ev) => set("employment", "employment_type", ev.target.value)} options={EMPLOYMENT} placeholder="Select" /></Field>
              <Field label="Employer"><Input value={e.employer_name} onChange={(ev) => set("employment", "employer_name", ev.target.value)} /></Field>
              <Field label="Job title"><Input value={e.job_title} onChange={(ev) => set("employment", "job_title", ev.target.value)} /></Field>
              <Field label="Employed since"><Input type="date" value={e.employment_start_date} onChange={(ev) => set("employment", "employment_start_date", ev.target.value)} /></Field>
              <Field label="Monthly net salary"><Input type="number" min={0} value={e.monthly_net_salary} onChange={(ev) => set("employment", "monthly_net_salary", ev.target.value)} /></Field>
              <Field label="Other monthly income" hint="Documented, regular income only"><Input type="number" min={0} value={f.other_monthly_income} onChange={(ev) => set("financials", "other_monthly_income", Number(ev.target.value))} /></Field>
              <Field label="Salary domiciled with the bank">
                <Select value={e.salary_transfer ? "yes" : "no"} onChange={(ev) => set("employment", "salary_transfer", ev.target.value === "yes")} options={[{ value: "yes", label: "Yes" }, { value: "no", label: "No" }]} />
              </Field>
            </div>
          </Panel>

          <Panel title="Existing obligations">
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Monthly loan installments" hint="All banks, as declared"><Input type="number" min={0} value={f.existing_monthly_obligations} onChange={(ev) => set("financials", "existing_monthly_obligations", Number(ev.target.value))} /></Field>
              <Field label="Total credit card limits" hint="5% counts as monthly obligation"><Input type="number" min={0} value={f.credit_card_limits} onChange={(ev) => set("financials", "credit_card_limits", Number(ev.target.value))} /></Field>
              <Field label="Monthly living expenses"><Input type="number" min={0} value={f.monthly_expenses} onChange={(ev) => set("financials", "monthly_expenses", Number(ev.target.value))} /></Field>
            </div>
          </Panel>

          <Panel title="Loan request">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <Field label={`Amount${product ? ` (${product.currency})` : ""}`}><Input type="number" min={0} value={l.amount} onChange={(ev) => set("loan", "amount", ev.target.value)} /></Field>
              <Field label="Tenor (months)"><Input type="number" min={1} value={l.tenor_months} onChange={(ev) => set("loan", "tenor_months", ev.target.value)} /></Field>
              <Field label="Interest rate (% p.a.)" hint={product ? `Product rate ${product.config.pricing.interest_rate}%` : undefined}><Input type="number" step="0.01" value={l.interest_rate} placeholder={product?.config.pricing.interest_rate} onChange={(ev) => set("loan", "interest_rate", ev.target.value)} /></Field>
              <Field label="Purpose">
                {product?.config.loan_purposes?.length ? <Select value={l.purpose} onChange={(ev) => set("loan", "purpose", ev.target.value)} options={product.config.loan_purposes.map((p: string) => ({ value: p, label: p }))} placeholder="Select" />
                  : <Input value={l.purpose} onChange={(ev) => set("loan", "purpose", ev.target.value)} />}
              </Field>
              <Field label="Disbursement account"><Input value={l.disbursement_account} onChange={(ev) => set("loan", "disbursement_account", ev.target.value)} /></Field>
            </div>
          </Panel>

          <Panel title="Collateral" actions={<Button variant="secondary" onClick={() => setData((d) => ({ ...d, collateral: [...d.collateral, { type: product?.config.collateral.allowed_types?.[0] || "VEHICLE", description: "", value: "", reference: "", year: "" }] }))}><Plus className="h-4 w-4" />Add collateral</Button>}>
            {data.collateral.length === 0 ? <p className="text-ink-soft">No collateral. {product?.config.collateral.required && <Badge tone="caution">This product requires collateral</Badge>}</p> :
              data.collateral.map((col: any, i: number) => (
                <div key={i} className="mb-3 grid gap-3 border-b border-line pb-3 last:mb-0 last:border-0 last:pb-0 sm:grid-cols-[150px_1fr_130px_150px_90px_36px]">
                  <Field label="Type"><Select value={col.type} onChange={(ev) => setList("collateral", i, "type", ev.target.value)} options={COLLATERAL} /></Field>
                  <Field label="Description"><Input value={col.description} onChange={(ev) => setList("collateral", i, "description", ev.target.value)} /></Field>
                  <Field label="Value"><Input type="number" value={col.value} onChange={(ev) => setList("collateral", i, "value", Number(ev.target.value))} /></Field>
                  <Field label="Plate / deed no."><Input value={col.reference} onChange={(ev) => setList("collateral", i, "reference", ev.target.value)} /></Field>
                  <Field label="Year"><Input value={col.year} onChange={(ev) => setList("collateral", i, "year", ev.target.value)} /></Field>
                  <button className="mt-6 self-start rounded p-2 text-ink-soft hover:bg-breach-tint hover:text-breach" aria-label="Remove collateral" onClick={() => setData((d) => ({ ...d, collateral: d.collateral.filter((_: any, j: number) => j !== i) }))}><Trash2 className="h-4 w-4" /></button>
                </div>
              ))}
          </Panel>

          <Panel title="Guarantors" actions={<Button variant="secondary" onClick={() => setData((d) => ({ ...d, guarantors: [...d.guarantors, { full_name: "", national_id: "", relationship: "", mobile: "", monthly_income: "" }] }))}><Plus className="h-4 w-4" />Add guarantor</Button>}>
            {data.guarantors.length === 0 ? <p className="text-ink-soft">No guarantor.</p> :
              data.guarantors.map((g: any, i: number) => (
                <div key={i} className="mb-3 grid gap-3 border-b border-line pb-3 last:mb-0 last:border-0 last:pb-0 sm:grid-cols-[1fr_140px_140px_140px_120px_36px]">
                  <Field label="Full name"><Input value={g.full_name} onChange={(ev) => setList("guarantors", i, "full_name", ev.target.value)} /></Field>
                  <Field label="National ID"><Input value={g.national_id} onChange={(ev) => setList("guarantors", i, "national_id", ev.target.value)} /></Field>
                  <Field label="Relationship"><Input value={g.relationship} onChange={(ev) => setList("guarantors", i, "relationship", ev.target.value)} /></Field>
                  <Field label="Mobile"><Input value={g.mobile} onChange={(ev) => setList("guarantors", i, "mobile", ev.target.value)} /></Field>
                  <Field label="Monthly income"><Input type="number" value={g.monthly_income} onChange={(ev) => setList("guarantors", i, "monthly_income", Number(ev.target.value))} /></Field>
                  <button className="mt-6 self-start rounded p-2 text-ink-soft hover:bg-breach-tint hover:text-breach" aria-label="Remove guarantor" onClick={() => setData((d) => ({ ...d, guarantors: d.guarantors.filter((_: any, j: number) => j !== i) }))}><Trash2 className="h-4 w-4" /></button>
                </div>
              ))}
          </Panel>

          {product?.config.custom_fields?.length > 0 && (
            <Panel title="Additional information">
              <div className="grid gap-4 sm:grid-cols-2">
                {product.config.custom_fields.map((cf: any) => (
                  <Field key={cf.key} label={cf.label + (cf.required ? " *" : "")} hint={cf.help}>
                    {cf.type === "select" ? <Select value={data.extra[cf.key] || ""} onChange={(ev) => set("extra", cf.key, ev.target.value)} options={cf.options} placeholder="Select" />
                      : cf.type === "boolean" ? <Select value={data.extra[cf.key] ? "yes" : "no"} onChange={(ev) => set("extra", cf.key, ev.target.value === "yes")} options={[{ value: "yes", label: "Yes" }, { value: "no", label: "No" }]} />
                      : <Input type={cf.type === "number" ? "number" : cf.type === "date" ? "date" : "text"} value={data.extra[cf.key] || ""} onChange={(ev) => set("extra", cf.key, ev.target.value)} />}
                  </Field>
                ))}
              </div>
            </Panel>
          )}

          <Panel title="Originator notes">
            <TextArea rows={3} value={data.notes} placeholder="Context the credit team should know (relationship, purpose details, mitigants)" onChange={(ev) => setData((d) => ({ ...d, notes: ev.target.value }))} />
          </Panel>
        </div>

        <aside className="xl:sticky xl:top-20 xl:self-start">
          <Panel title="Live affordability">
            {!m ? <p className="text-ink-soft">Choose a product and enter amount, tenor and income to see the installment and policy checks.</p> : (
              <>
                <div className="text-[12.5px] text-ink-soft">Monthly installment</div>
                <div className="text-[28px] font-semibold tracking-tight">{money(m.installment, product?.currency)}</div>
                <dl className="mt-3 space-y-1.5 text-[13px]">
                  {[["Debt burden ratio", pct(m.dbr), lim && m.dbr != null && m.dbr > lim.max_dbr], ["Disposable income", money(m.disposable_income), m.disposable_income < 0],
                    ["Age at maturity", m.age_at_maturity ?? "—", lim && m.age_at_maturity > lim.max_age_at_maturity], ["Loan-to-value", pct(m.ltv), lim?.max_ltv && m.ltv > lim.max_ltv],
                    ["Total interest", money(m.total_interest)], ["Administration fee", money(m.admin_fee)]].map(([k, v, bad]) => (
                    <div key={k as string} className="flex justify-between gap-3"><dt className="text-ink-soft">{k}</dt><dd className={bad ? "font-semibold text-breach" : "font-medium"}>{v as string}</dd></div>
                  ))}
                </dl>
                <div className="mt-4 border-t border-line pt-3">
                  {fails.length === 0 ? <Badge tone="pass">All policy checks pass</Badge> : (
                    <ul className="space-y-1.5">
                      {fails.map((r: any) => <li key={r.code} className="flex items-start gap-2 text-[12.5px]"><Badge tone={r.severity === "HARD" ? RULE_TONE.FAIL : "caution"}>{r.severity === "HARD" ? "Breach" : "Check"}</Badge><span>{r.description}</span></li>)}
                    </ul>
                  )}
                </div>
              </>
            )}
            <Button className="mt-5 w-full" onClick={save} busy={busy}>{id ? "Save changes" : "Save draft and add documents"}</Button>
          </Panel>
        </aside>
      </div>
    </>
  );
}
