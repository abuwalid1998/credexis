export const money = (v: unknown, cur?: string, digits = 2) => {
  if (v === null || v === undefined || v === "") return "—";
  const n = Number(v);
  if (Number.isNaN(n)) return String(v);
  return `${cur ? cur + " " : ""}${n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
};

export const pct = (v: unknown) => (v === null || v === undefined ? "—" : `${Number(v).toFixed(2)}%`);

export const date = (v?: string | null) => (v ? new Date(v).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" }) : "—");

export const dateTime = (v?: string | null) =>
  v ? new Date(v).toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "—";

export const ago = (v?: string | null) => {
  if (!v) return "—";
  const mins = Math.round((Date.now() - new Date(v).getTime()) / 60000);
  if (mins < 60) return `${mins} min ago`;
  const h = Math.round(mins / 60);
  if (h < 48) return `${h} h ago`;
  return `${Math.round(h / 24)} days ago`;
};

export const humanize = (s?: string | null) => (s ? s.replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase()) : "—");

export const ROLE_LABELS: Record<string, string> = {
  ADMIN: "System Administrator",
  HEAD_OF_CREDIT: "Head of Credit",
  CREDIT_ANALYST: "Credit Analyst",
  CHIEF_CREDIT_OFFICER: "Chief Credit Officer",
  RELATIONSHIP_MANAGER: "Relationship Manager",
  CUSTOMER_CARE: "Customer Care Officer",
  SALES_OFFICER: "Sales Officer",
  CREDIT_QC: "Credit Quality Control",
  OPERATIONS: "Operations",
  AUDITOR: "Auditor",
};

export const ORIGINATOR_ROLES = ["RELATIONSHIP_MANAGER", "CUSTOMER_CARE", "SALES_OFFICER"];
