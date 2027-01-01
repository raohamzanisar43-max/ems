import { useEffect, useState } from "react";
import api from "../api/client";
import { usePaginatedList } from "../hooks/usePaginatedList";
import LeaveBalance, { LEAVE_TYPE_ICONS } from "../components/LeaveBalance";
import { PageHeader, Card, StatusPill, EmptyState, Loading, ErrorBanner, Button, Pagination, Avatar } from "../components/ui";

const LEAVE_TYPES = ["CASUAL", "SHORT", "SICK", "ANNUAL", "STUDY", "UNPAID", "OTHER"];

const EMPTY_FORM = {
  leave_type: "CASUAL",
  start_date: "",
  end_date: "",
  start_time: "",
  end_time: "",
  reason: "",
};

const INPUT_CLASS = "w-full bg-panel2 border border-line rounded-lg px-3 py-2 text-ink outline-none focus:border-signal";

const OFFICE_START = "09:30";
const OFFICE_END = "17:30";

function todayStr() {
  const d = new Date();
  return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, "0")).join("-");
}

// "14:30:00" -> "2:30 PM"
function formatTime(value) {
  const [h, m] = value.split(":").map(Number);
  return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
}

function firstError(data) {
  if (!data || typeof data !== "object") return null;
  const value = data.detail || Object.values(data)[0];
  return Array.isArray(value) ? value[0] : value;
}

function days(n) {
  return `${n} ${n === 1 ? "day" : "days"}`;
}

const DECISIONS = {
  APPROVED: { icon: "fa-solid fa-circle-check", className: "text-mint", label: "Approved" },
  REJECTED: { icon: "fa-solid fa-circle-xmark", className: "text-rose", label: "Rejected" },
  PENDING: { icon: "fa-regular fa-clock", className: "text-amber", label: "Approval pending" },
};

// One side of the approval: what the line manager, or HR, decided.
function Decision({ title, decision, needed, waitingFor }) {
  const open = decision.status === "PENDING";
  // Nobody waits for it once the other side rejects, or if there is no line manager.
  const { icon, className, label } = open && !needed
    ? { icon: "fa-solid fa-minus", className: "text-muted", label: "No decision needed" }
    : DECISIONS[decision.status];
  const name = open ? needed && waitingFor : decision.by;
  return (
    <div className="flex items-center gap-2 bg-panel2 border border-line rounded-lg px-3 py-2 text-xs">
      <i className={`${icon} ${className}`}></i>
      <span>
        <span className="text-muted">{title}: </span>
        <span className={`font-medium ${className}`}>{label}</span>
        {name && <span className="text-muted">{open ? ` (${name})` : ` by ${name}`}</span>}
        {!open && decision.at && (
          <span className="text-muted">, {new Date(decision.at).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</span>
        )}
      </span>
    </div>
  );
}

export default function Leaves() {
  const [balance, setBalance] = useState(null);
  const {
    items: leaves, page, count, hasNext, hasPrevious, loading, error, setError, goToPage, reload,
  } = usePaginatedList("/api/leaves/leaves/", "Couldn't load leave requests.");
  const [showForm, setShowForm] = useState(false);
  const [comment, setComment] = useState({});
  const [form, setForm] = useState(EMPTY_FORM);
  const isShort = form.leave_type === "SHORT";
  const isOneDay = isShort || form.leave_type === "CASUAL";

  function loadBalance() {
    api.get("/api/leaves/leaves/balance/")
      .then(({ data }) => setBalance(data))
      .catch(() => {});
  }

  useEffect(loadBalance, []);

  async function handleSubmit(e) {
    e.preventDefault();
    try {
      await api.post("/api/leaves/leaves/", {
        ...form,
        end_date: isOneDay ? form.start_date : form.end_date,
        start_time: isShort ? form.start_time : null,
        end_time: isShort ? form.end_time : null,
      });
      setError("");
      setShowForm(false);
      setForm(EMPTY_FORM);
      goToPage(1);
      loadBalance();
    } catch (err) {
      setError(firstError(err.response?.data) || "Couldn't submit that leave request.");
    }
  }

  async function handleReview(id, status) {
    try {
      await api.post(`/api/leaves/leaves/${id}/review/`, {
        status,
        review_comment: comment[id] || "",
      });
      reload();
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't submit that review.");
      reload();
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Time off"
        title="Leaves"
        icon="fa-solid fa-calendar-minus"
        action={
          <Button onClick={() => setShowForm((s) => !s)}>
            <i className={`fa-solid ${showForm ? "fa-xmark" : "fa-plus"}`}></i>
            {showForm ? "Cancel" : "Request leave"}
          </Button>
        }
      />

      <ErrorBanner message={error} />

      {balance && (
        <LeaveBalance balance={balance}>
          <p className="text-xs text-muted mt-4">
            Days beyond these, and all other leave types, are unpaid. Saturdays and Sundays are not counted. Nothing carries over. A short leave is at least {balance.short_min_minutes} minutes; apply before it starts.
          </p>
        </LeaveBalance>
      )}

      {showForm && (
        <Card className="p-5 mb-6">
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <label className="block text-xs text-muted mb-1.5">Type</label>
                <select
                  className="w-full bg-panel2 border border-line rounded-lg px-3 py-2 text-ink outline-none focus:border-signal"
                  value={form.leave_type}
                  onChange={(e) => setForm({ ...form, leave_type: e.target.value })}
                >
                  {LEAVE_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
                {form.leave_type === "CASUAL" && (
                  <p className="text-xs text-muted mt-1.5">One day at a time, once a month. For more days choose ANNUAL.</p>
                )}
                {form.leave_type === "ANNUAL" && balance && (
                  <p className="text-xs text-muted mt-1.5">Up to {balance.annual_max_days} days together. Saturdays and Sundays are not counted.</p>
                )}
                {["UNPAID", "OTHER"].includes(form.leave_type) && (
                  <p className="text-xs text-amber mt-1.5">This type is unpaid.</p>
                )}
              </div>
              <div>
                <label className="block text-xs text-muted mb-1.5">{isOneDay ? "Date" : "Start date"}</label>
                <input
                  type="date" required min={isShort ? todayStr() : undefined}
                  className="w-full bg-panel2 border border-line rounded-lg px-3 py-2 text-ink outline-none focus:border-signal"
                  value={form.start_date}
                  onChange={(e) => setForm({ ...form, start_date: e.target.value })}
                />
              </div>
              {isShort ? (
                <div className="grid grid-cols-2 gap-2">
                  <label className="block text-xs text-muted">
                    From
                    <input
                      type="time" required min={OFFICE_START} max={OFFICE_END} className={`${INPUT_CLASS} mt-1.5`}
                      value={form.start_time}
                      onChange={(e) => setForm({ ...form, start_time: e.target.value })}
                    />
                  </label>
                  <label className="block text-xs text-muted">
                    To
                    <input
                      type="time" required min={OFFICE_START} max={OFFICE_END} className={`${INPUT_CLASS} mt-1.5`}
                      value={form.end_time}
                      onChange={(e) => setForm({ ...form, end_time: e.target.value })}
                    />
                  </label>
                </div>
              ) : !isOneDay && (
                <div>
                  <label className="block text-xs text-muted mb-1.5">End date</label>
                  <input
                    type="date" required className={INPUT_CLASS}
                    value={form.end_date}
                    onChange={(e) => setForm({ ...form, end_date: e.target.value })}
                  />
                </div>
              )}
            </div>
            <div>
              <label className="block text-xs text-muted mb-1.5">Reason</label>
              <textarea
                rows={2}
                className="w-full bg-panel2 border border-line rounded-lg px-3 py-2 text-ink outline-none focus:border-signal"
                value={form.reason}
                onChange={(e) => setForm({ ...form, reason: e.target.value })}
              />
            </div>
            <Button type="submit">Submit request</Button>
          </form>
        </Card>
      )}

      {loading ? (
        <Loading />
      ) : leaves.length === 0 ? (
        <EmptyState icon="fa-solid fa-calendar-minus" title="No leave requests yet" hint="Submitted leave requests will show up here." />
      ) : (
        <>
        <div className="space-y-3">
          {leaves.map((l) => (
            <Card key={l.id} className="p-5">
              <div className="flex items-start justify-between mb-2 gap-3">
                <div className="flex items-center gap-3">
                  <Avatar name={l.employee_username} size="md" />
                  <div>
                    <p className="text-ink font-medium flex items-center gap-2">
                      {l.employee_username}
                      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-muted bg-panel2 border border-line rounded-full px-2.5 py-0.5">
                        <i className={LEAVE_TYPE_ICONS[l.leave_type] || "fa-solid fa-calendar"}></i>
                        {l.leave_type}
                      </span>
                    </p>
                    <p className="text-xs text-muted font-mono mt-0.5">
                      {l.leave_type === "SHORT" && l.start_time && l.end_time
                        ? `${l.start_date}, ${formatTime(l.start_time)} → ${formatTime(l.end_time)}`
                        : `${l.start_date} → ${l.end_date}`}
                    </p>
                    {l.status !== "REJECTED" && l.leave_type !== "SHORT" && (
                      <p className="text-xs mt-1">
                        <span className="text-mint font-medium">{days(l.paid_days)} paid</span>
                        <span className="text-muted"> · </span>
                        <span className={l.unpaid_days > 0 ? "text-amber font-medium" : "text-muted"}>{days(l.unpaid_days)} unpaid</span>
                      </p>
                    )}
                    {l.can_review && l.balance && (
                      <p className="text-xs text-muted mt-1">
                        {l.leave_type.toLowerCase()} leave that {l.balance.per}: {l.balance.taken} taken, {l.balance.remaining} of {l.balance.allowed} left
                      </p>
                    )}
                  </div>
                </div>
                <StatusPill status={l.status} />
              </div>
              {l.reason && <p className="text-sm text-muted mb-3 pl-3 border-l-2 border-line">{l.reason}</p>}

              <div className="flex flex-wrap gap-2 mb-3">
                <Decision
                  title="Line manager" decision={l.approvals.manager} needed={l.waiting_for.includes("manager") || l.can_add_approval}
                  waitingFor={l.approvals.manager.line_managers.join(", ")}
                />
                <Decision title="HR" decision={l.approvals.hr} needed={l.waiting_for.includes("hr") || l.can_add_approval} />
              </div>
              {l.waiting_for.length === 1 && Object.values(l.approvals).some((a) => a.status === "APPROVED") && (
                <p className="text-xs text-muted mb-3">
                  One approval done. The leave is approved once {l.waiting_for[0] === "hr" ? "HR" : "the line manager"} approves too.
                </p>
              )}

              {l.review_comment && (
                <div className="flex items-start gap-2 text-xs text-mint bg-mint/10 border border-mint/20 rounded-lg px-3 py-2 mb-3">
                  <i className="fa-solid fa-message mt-0.5"></i>
                  <span>Review note: {l.review_comment}</span>
                </div>
              )}

              {l.can_add_approval && (
                <Button variant="ghost" onClick={() => handleReview(l.id, "APPROVED")}>
                  <i className="fa-solid fa-check text-mint"></i> Add my approval
                </Button>
              )}

              {l.can_review && (
                <div className="flex gap-2 mt-2 flex-wrap">
                  <input
                    placeholder="Add a review note (optional)"
                    className="flex-1 min-w-[180px] bg-panel2 border border-line rounded-lg px-3 py-1.5 text-sm text-ink outline-none focus:border-signal"
                    value={comment[l.id] || ""}
                    onChange={(e) => setComment({ ...comment, [l.id]: e.target.value })}
                  />
                  <Button variant="ghost" onClick={() => handleReview(l.id, "APPROVED")}>
                    <i className="fa-solid fa-check text-mint"></i> Approve
                  </Button>
                  <Button variant="danger" onClick={() => handleReview(l.id, "REJECTED")}>
                    <i className="fa-solid fa-xmark"></i> Reject
                  </Button>
                </div>
              )}
            </Card>
          ))}
        </div>
        <Pagination page={page} count={count} hasNext={hasNext} hasPrevious={hasPrevious} onPageChange={goToPage} />
        </>
      )}
    </div>
  );
}
