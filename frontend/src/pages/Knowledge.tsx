import { useEffect, useState } from "react";
import { BookOpenText, Download, RefreshCw, Search, Trash2, Upload } from "lucide-react";
import { api, openFile } from "../api";
import { useAuth } from "../auth";
import { date, humanize } from "../format";
import { Alert, Badge, Button, Empty, Field, Input, Modal, PageHeader, Panel, Select, Spinner, TextArea, toast, useAsync } from "../ui";

function UploadDoc({ open, onClose, onDone, products }: { open: boolean; onClose: () => void; onDone: () => void; products: any[] }) {
  const [f, setF] = useState({ title: "", description: "", doc_type: "CREDIT_POLICY", scope: "GLOBAL", version_label: "", effective_date: "" });
  const [codes, setCodes] = useState<string[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async () => {
    if (!file) return;
    setBusy(true); setError(null);
    const form = new FormData();
    Object.entries(f).forEach(([k, v]) => form.append(k, v));
    form.append("product_codes", JSON.stringify(codes));
    form.append("file", file);
    try { await api("/knowledge", { form }); toast("Uploaded. Indexing for the AI agents."); onDone(); onClose(); } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  return (
    <Modal open={open} title="Add a policy document" onClose={onClose} footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button busy={busy} disabled={!file || !f.title} onClick={submit}>Upload and index</Button></>}>
      <div className="space-y-4">
        {error && <Alert>{error}</Alert>}
        <Field label="Title"><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Type"><Select value={f.doc_type} options={["CREDIT_POLICY", "PRODUCT_PROGRAM", "PROCEDURE", "REGULATION", "CIRCULAR", "OTHER"]} onChange={(e) => setF({ ...f, doc_type: e.target.value })} /></Field>
          <Field label="Applies to"><Select value={f.scope} options={[{ value: "GLOBAL", label: "All products" }, { value: "PRODUCT", label: "Selected products" }]} onChange={(e) => setF({ ...f, scope: e.target.value })} /></Field>
          <Field label="Version"><Input value={f.version_label} placeholder="2026.1" onChange={(e) => setF({ ...f, version_label: e.target.value })} /></Field>
          <Field label="Effective date"><Input type="date" value={f.effective_date} onChange={(e) => setF({ ...f, effective_date: e.target.value })} /></Field>
        </div>
        {f.scope === "PRODUCT" && (
          <Field label="Products"><div className="flex flex-wrap gap-x-4 gap-y-2 pt-1">{products.map((p) => (
            <label key={p.code} className="inline-flex items-center gap-2"><input type="checkbox" className="h-4 w-4 accent-seal" checked={codes.includes(p.code)} onChange={(e) => setCodes(e.target.checked ? [...codes, p.code] : codes.filter((c) => c !== p.code))} />{p.code}</label>
          ))}</div></Field>
        )}
        <Field label="Description"><TextArea rows={2} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <Field label="File" hint="PDF, Word, Markdown or plain text. Headings are kept so the agents can cite sections."><input type="file" accept=".pdf,.docx,.md,.txt" className="block w-full text-[13px]" onChange={(e) => setFile(e.target.files?.[0] || null)} /></Field>
      </div>
    </Modal>
  );
}

export default function Knowledge() {
  const { has } = useAuth();
  const canEdit = has("HEAD_OF_CREDIT", "ADMIN");
  const { data, loading, reload } = useAsync<any[]>(() => api("/knowledge"), []);
  const [products, setProducts] = useState<any[]>([]);
  const [upload, setUpload] = useState(false);
  const [chunksFor, setChunksFor] = useState<any>(null);
  const [chunks, setChunks] = useState<any[] | null>(null);
  const [q, setQ] = useState("");
  const [product, setProduct] = useState("");
  const [answer, setAnswer] = useState<any>(null);
  const [hits, setHits] = useState<any[] | null>(null);
  const [asking, setAsking] = useState(false);

  useEffect(() => { api("/products").then(setProducts).catch(() => {}); }, []);
  useEffect(() => { if (data?.some((d) => d.status === "PROCESSING")) { const t = setTimeout(reload, 2500); return () => clearTimeout(t); } }, [data]);
  useEffect(() => { if (chunksFor) { setChunks(null); api(`/knowledge/${chunksFor.id}/chunks`).then(setChunks); } }, [chunksFor]);

  const ask = async () => {
    setAsking(true); setAnswer(null); setHits(null);
    try {
      const body = { query: q, product_code: product || null };
      const [a, s] = await Promise.all([api("/knowledge/ask", { body }), api("/knowledge/search", { body })]);
      setAnswer(a); setHits(s);
    } catch (e: any) { toast(e.message, "breach"); } finally { setAsking(false); }
  };
  const patch = async (d: any, body: any) => { await api(`/knowledge/${d.id}`, { method: "PATCH", body }); reload(); };
  const remove = async (d: any) => { if (confirm(`Delete "${d.title}" and its index?`)) { await api(`/knowledge/${d.id}`, { method: "DELETE" }); reload(); } };

  return (
    <>
      <PageHeader title="Credit policy library" subtitle="The documents the AI agents retrieve and cite when they review applications and check files."
        actions={canEdit && <Button onClick={() => setUpload(true)}><Upload className="h-4 w-4" />Add document</Button>} />
      <UploadDoc open={upload} onClose={() => setUpload(false)} onDone={reload} products={products} />
      <div className="grid gap-5 xl:grid-cols-[1fr_420px]">
        <Panel title="Documents" flush>
          {loading ? <div className="p-5"><Spinner /></div> : !data?.length ? <div className="p-5"><Empty title="The library is empty">Add your credit policy so the agents can cite it.</Empty></div> : (
            <table className="w-full text-[13.5px]">
              <tbody>{data.map((d) => (
                <tr key={d.id} className="border-b border-line/70 align-top last:border-0">
                  <td className="px-5 py-3">
                    <div className="flex items-center gap-2 font-medium"><BookOpenText className="h-4 w-4 text-ink-soft" />{d.title}</div>
                    <div className="text-[12px] text-ink-soft">{humanize(d.doc_type)}{d.version_label && ` / version ${d.version_label}`}{d.effective_date && ` / effective ${date(d.effective_date)}`} / {d.scope === "GLOBAL" ? "all products" : d.product_codes.join(", ")}</div>
                    {d.error && <div className="text-[12px] text-breach">{d.error}</div>}
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap">
                    {d.status === "PROCESSING" ? <Badge tone="caution">Indexing</Badge> : d.status === "FAILED" ? <Badge tone="breach">Failed</Badge> :
                      <button className="text-left" onClick={() => setChunksFor(d)}><Badge tone={d.is_active ? "pass" : "neutral"}>{d.is_active ? `${d.chunk_count} passages` : "Inactive"}</Badge></button>}
                  </td>
                  <td className="px-5 py-3 text-right whitespace-nowrap">
                    <Button variant="ghost" aria-label="Open document" onClick={() => openFile(`/knowledge/${d.id}/download`)}><Download className="h-4 w-4" /></Button>
                    {canEdit && <>
                      <Button variant="ghost" aria-label="Re-index" title="Re-index" onClick={() => api(`/knowledge/${d.id}/reindex`, { method: "POST" }).then(reload)}><RefreshCw className="h-4 w-4" /></Button>
                      <Button variant="ghost" onClick={() => patch(d, { is_active: !d.is_active })}>{d.is_active ? "Retire" : "Restore"}</Button>
                      <Button variant="ghost" aria-label="Delete" onClick={() => remove(d)}><Trash2 className="h-4 w-4" /></Button>
                    </>}
                  </td>
                </tr>
              ))}</tbody>
            </table>
          )}
        </Panel>
        <Panel title="Ask the policy">
          <div className="space-y-3">
            <TextArea rows={3} value={q} placeholder="What is the maximum DBR for a salaried customer whose salary is not domiciled?" onChange={(e) => setQ(e.target.value)} />
            <div className="flex gap-2">
              <Select value={product} onChange={(e) => setProduct(e.target.value)} options={[{ value: "", label: "All products" }, ...products.map((p) => ({ value: p.code, label: p.code }))]} />
              <Button busy={asking} disabled={!q.trim()} onClick={ask}><Search className="h-4 w-4" />Ask</Button>
            </div>
            {answer && <div className="ai-authored whitespace-pre-wrap rounded p-3 font-serif text-[14px] leading-relaxed">{answer.answer}<div className="mt-2 font-sans text-[11.5px] text-ink-soft">{answer.mode === "llm" ? `Policy Assistant (${answer.model})` : "Retrieval only: connect an AI provider for written answers"}</div></div>}
            {hits && <div><h4 className="mb-2 text-[13px] font-semibold">Passages retrieved</h4>
              <ul className="space-y-2.5">{hits.map((h) => <li key={h.ref} className="text-[12.5px]"><span className="font-semibold text-seal-dark">{h.ref}</span> <span className="text-ink-soft">{h.heading} / score {h.score}</span><p className="line-clamp-3 font-serif text-[13px]">{h.content}</p></li>)}</ul></div>}
          </div>
        </Panel>
      </div>
      <Modal open={!!chunksFor} wide title={chunksFor ? `${chunksFor.title}: indexed passages` : ""} onClose={() => setChunksFor(null)}>
        {!chunks ? <Spinner /> : <ol className="space-y-3">{chunks.map((c) => <li key={c.ref} className="border-b border-line/70 pb-3"><div className="text-[12px] font-semibold text-seal-dark">{c.ref} <span className="font-normal text-ink-soft">{c.heading}</span></div><p className="mt-1 whitespace-pre-wrap font-serif text-[13.5px]">{c.content}</p></li>)}</ol>}
      </Modal>
    </>
  );
}
