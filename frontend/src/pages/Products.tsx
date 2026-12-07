import { Link, useNavigate } from "react-router-dom";
import { Copy, Plus } from "lucide-react";
import { api } from "../api";
import { useAuth } from "../auth";
import { date, humanize, money } from "../format";
import { Alert, Badge, Button, Empty, PageHeader, Spinner, toast, useAsync } from "../ui";

export default function Products() {
  const { has } = useAuth();
  const nav = useNavigate();
  const canManage = has("HEAD_OF_CREDIT");
  const { data, error, loading } = useAsync<any[]>(() => api("/products"), []);
  const clone = async (id: number) => {
    try { const p = await api(`/products/${id}/clone`, { method: "POST" }); toast(`Created ${p.code}`); nav(`/products/${p.id}`); } catch (e: any) { toast(e.message, "breach"); }
  };
  return (
    <>
      <PageHeader title="Loan products" subtitle="Each retail product carries its own code, limits, pricing, policy rules, documents, contracts and QC checklist."
        actions={canManage && <Link to="/products/new"><Button><Plus className="h-4 w-4" />New product</Button></Link>} />
      {error && <Alert>{error}</Alert>}
      {loading ? <Spinner /> : !data?.length ? <Empty title="No products yet">{canManage ? "Create the first retail product to start taking applications." : "The Head of Credit has not configured any products yet."}</Empty> : (
        <div className="overflow-hidden rounded-lg border border-line bg-white">
          <table className="w-full text-[13.5px]">
            <thead className="bg-paper/60 text-left text-[12px] text-ink-soft">
              <tr>{["Code", "Product", "Category", "Amount range", "Tenor", "Rate", "Max DBR", "Status", "Updated", ""].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}</tr>
            </thead>
            <tbody>
              {data.map((p) => {
                const l = p.config.limits, pr = p.config.pricing;
                return (
                  <tr key={p.id} className="border-t border-line/70 hover:bg-paper/40">
                    <td className="px-4 py-3 font-semibold"><Link to={`/products/${p.id}`} className="text-seal-dark hover:underline">{p.code}</Link></td>
                    <td className="px-4 py-3"><div className="font-medium">{p.name}</div><div className="line-clamp-1 max-w-[320px] text-[12px] text-ink-soft">{p.description}</div></td>
                    <td className="px-4 py-3">{humanize(p.category)}</td>
                    <td className="px-4 py-3 whitespace-nowrap">{money(l.min_amount, p.currency, 0)} to {money(l.max_amount, undefined, 0)}</td>
                    <td className="px-4 py-3 whitespace-nowrap">{l.min_tenor_months}–{l.max_tenor_months} m</td>
                    <td className="px-4 py-3">{pr.interest_rate}%</td>
                    <td className="px-4 py-3">{l.max_dbr}%</td>
                    <td className="px-4 py-3"><Badge tone={p.status === "ACTIVE" ? "pass" : p.status === "DRAFT" ? "caution" : "neutral"}>{humanize(p.status)}</Badge> <span className="text-[12px] text-ink-soft">v{p.version}</span></td>
                    <td className="px-4 py-3 text-ink-soft">{date(p.updated_at)}</td>
                    <td className="px-4 py-3 text-right">{canManage && <Button variant="ghost" aria-label={`Clone ${p.code}`} title="Clone" onClick={() => clone(p.id)}><Copy className="h-4 w-4" /></Button>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
