import { useEffect, useState } from "react";
import api from "../api/client";
import { PERMISSIONS, ROLES, coveredByRole, personName, roleLabel } from "../constants/access";
import { Avatar, Button, Card, ErrorBanner, SuccessBanner } from "./ui";

const FIELD = "w-full bg-panel2 border border-line rounded-lg px-3 py-2 text-ink outline-none focus:border-signal disabled:opacity-60";

/** HR/Admin: change one person's role and give them extra permissions. */
export default function PersonPermissions({ customRoles }) {
  const [people, setPeople] = useState([]);
  const [personId, setPersonId] = useState("");
  const [role, setRole] = useState("");
  const [given, setGiven] = useState([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  async function loadPeople() {
    try {
      const { data } = await api.get("/api/auth/employees/", { params: { page_size: 500 } });
      setPeople((data.results || data).sort((a, b) => personName(a).localeCompare(personName(b))));
    } catch {
      setError("Couldn't load the employees.");
    }
  }

  useEffect(() => { loadPeople(); }, []);

  const person = people.find((p) => String(p.id) === String(personId));
  const customRole = customRoles.find((r) => r.id === person?.custom_role);
  const byRole = coveredByRole(role);
  const withExtra = people.filter((p) => p.extra_permissions.length > 0);

  function select(p) {
    setPersonId(p?.id || "");
    setRole(p?.role || "");
    setGiven(p?.extra_permissions || []);
    setError("");
    setSuccess("");
  }

  function toggle(key) {
    setGiven((keys) => (keys.includes(key) ? keys.filter((k) => k !== key) : [...keys, key]));
  }

  async function save(target, changes, message) {
    setSaving(true);
    setError("");
    setSuccess("");
    try {
      await api.patch(`/api/auth/employees/${target.id}/`, changes);
      await loadPeople();
      setSuccess(message);
      return true;
    } catch (err) {
      const data = err.response?.data;
      setError(data?.detail || data?.role?.[0] || "Couldn't save the permissions.");
      return false;
    } finally {
      setSaving(false);
    }
  }

  function handleSubmit(e) {
    e.preventDefault();
    const changes = { extra_permissions: given.filter((key) => !byRole.includes(key)) };
    if (role !== person.role) changes.role = role;
    save(person, changes, `${personName(person)}'s access was updated. They will see it after refreshing the page.`);
  }

  async function removeAll(p) {
    if (!window.confirm(`Remove all extra permissions from ${personName(p)}?`)) return;
    const removed = await save(p, { extra_permissions: [] }, `${personName(p)}'s extra permissions were removed.`);
    if (removed && p.id === person?.id) setGiven([]);
  }

  return (
    <Card className="p-5 mb-6">
      <h2 className="text-ink font-semibold">Give access to a person</h2>
      <p className="text-sm text-muted mt-1 mb-4">Choose their role, then add anything else they should be able to do.</p>

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="access-person" className="block text-xs text-muted mb-1.5">Employee</label>
            <select id="access-person" className={FIELD} value={personId}
              onChange={(e) => select(people.find((p) => String(p.id) === e.target.value))}>
              <option value="">Select an employee</option>
              {people.map((p) => <option key={p.id} value={p.id}>{personName(p)} ({p.username})</option>)}
            </select>
          </div>
          {person && (
            <div>
              <label htmlFor="access-role" className="block text-xs text-muted mb-1.5">Role</label>
              <select id="access-role" className={FIELD} value={role} disabled={person.role === "ADMIN"}
                onChange={(e) => setRole(e.target.value)}>
                {(person.role === "ADMIN" ? ["ADMIN"] : ROLES).map((r) => <option key={r} value={r}>{roleLabel(r)}</option>)}
              </select>
            </div>
          )}
        </div>

        {person && (
          <>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {PERMISSIONS.map((p) => {
                const source = byRole.includes(p.key) ? "role" : customRole?.[p.key] ? `"${customRole.name}" role` : null;
                return (
                  <label key={p.key} className={`flex items-start gap-2.5 bg-panel2 border border-line rounded-lg px-3 py-2.5 ${source ? "opacity-70" : "cursor-pointer"}`}>
                    <input type="checkbox" className="w-4 h-4 mt-0.5 rounded accent-signal shrink-0"
                      checked={Boolean(source) || given.includes(p.key)} disabled={Boolean(source)}
                      onChange={() => toggle(p.key)} />
                    <span>
                      <span className="block text-sm text-ink">{p.label}</span>
                      <span className="block text-xs text-muted mt-0.5">{source ? `Included in their ${source}.` : p.hint}</span>
                    </span>
                  </label>
                );
              })}
            </div>
            <Button type="submit" disabled={saving}>
              <i className="fa-solid fa-floppy-disk"></i> {saving ? "Saving…" : "Save access"}
            </Button>
          </>
        )}
      </form>

      {withExtra.length > 0 && (
        <div className="mt-6 pt-5 border-t border-line">
          <h3 className="text-sm text-ink font-medium mb-3">People with extra permissions</h3>
          <ul className="space-y-3">
            {withExtra.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <Avatar name={personName(p)} />
                <span className="text-sm text-ink">{personName(p)}</span>
                <span className="text-xs text-muted">{roleLabel(p.role)}</span>
                <span className="flex flex-wrap gap-1.5">
                  {PERMISSIONS.filter((f) => p.extra_permissions.includes(f.key)).map((f) => (
                    <span key={f.key} className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-signal/10 text-signal border border-signal/20">{f.label}</span>
                  ))}
                </span>
                <span className="ml-auto flex gap-3 text-xs font-medium">
                  <button type="button" onClick={() => select(p)} className="text-signal hover:underline">Change</button>
                  <button type="button" disabled={saving} onClick={() => removeAll(p)} className="text-rose hover:underline">Remove all</button>
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}
