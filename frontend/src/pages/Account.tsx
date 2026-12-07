import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Alert, Button, Field, Input, KV, PageHeader, Panel, toast } from "../ui";

export default function Account() {
  const { user, refresh } = useAuth();
  const [f, setF] = useState({ current_password: "", new_password: "", confirm: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    if (f.new_password !== f.confirm) return setError("The new passwords do not match.");
    setBusy(true); setError(null);
    try { await api("/auth/change-password", { body: { current_password: f.current_password, new_password: f.new_password } }); toast("Password changed"); setF({ current_password: "", new_password: "", confirm: "" }); refresh(); }
    catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  if (!user) return null;
  return (
    <>
      <PageHeader title="My account" />
      <div className="grid gap-5 xl:grid-cols-2">
        <Panel title="Profile">
          <KV cols={2} items={[["Name", user.full_name], ["E-mail", user.email], ["Roles", user.role_labels?.join(", ")], ["Branch", user.branch], ["Department", user.department], ["Employee number", (user as any).employee_number]]} />
          <p className="mt-4 text-[12.5px] text-ink-soft">Your administrator manages roles and profile details.</p>
        </Panel>
        <Panel title="Change password">
          <div className="max-w-sm space-y-4">
            {user.must_change_password && <Alert tone="caution">You are using a temporary password. Choose your own to continue.</Alert>}
            {error && <Alert>{error}</Alert>}
            <Field label="Current password"><Input type="password" autoComplete="current-password" value={f.current_password} onChange={(e) => setF({ ...f, current_password: e.target.value })} /></Field>
            <Field label="New password" hint="At least 10 characters, mixing three of: lower case, upper case, digits, symbols"><Input type="password" autoComplete="new-password" value={f.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} /></Field>
            <Field label="Repeat new password"><Input type="password" autoComplete="new-password" value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} /></Field>
            <Button busy={busy} disabled={!f.current_password || !f.new_password} onClick={submit}>Change password</Button>
          </div>
        </Panel>
      </div>
    </>
  );
}
