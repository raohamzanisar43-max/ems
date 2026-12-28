import { Card } from "./ui";

export const LEAVE_TYPE_ICONS = {
  SICK: "fa-solid fa-briefcase-medical",
  CASUAL: "fa-solid fa-umbrella-beach",
  SHORT: "fa-solid fa-clock",
  ANNUAL: "fa-solid fa-plane-departure",
  STUDY: "fa-solid fa-book-open",
  UNPAID: "fa-solid fa-money-bill-transfer",
  OTHER: "fa-solid fa-ellipsis",
};

function BalanceTile({ type, per, allowed, taken, remaining, taken_this_year: takenThisYear }) {
  return (
    <div className="rounded-xl border border-line bg-panel2 p-4">
      <p className="text-xs font-semibold text-muted flex items-center gap-2">
        <i className={LEAVE_TYPE_ICONS[type]}></i>
        {type.charAt(0) + type.slice(1).toLowerCase()}, this {per}
      </p>
      <p className="mt-2 text-2xl font-extrabold text-ink">
        {remaining} <span className="text-sm font-semibold text-muted">of {allowed} left</span>
      </p>
      <p className="text-xs text-muted mt-1">
        {taken} taken{type === "CASUAL" && `, ${takenThisYear} of ${allowed * 12} this year`}
      </p>
    </div>
  );
}

/** The signed-in person's own leaves: `balance` is /api/leaves/leaves/balance/. */
export default function LeaveBalance({ balance, action, children }) {
  return (
    <Card className="p-5 mb-6">
      <div className="flex items-center justify-between gap-3 mb-4">
        <h3 className="font-display text-base font-bold text-ink">My leave balance</h3>
        {action}
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        {balance.leaves.map((b) => (
          <BalanceTile key={b.leave_type} type={b.leave_type} {...b} />
        ))}
        <BalanceTile
          type="SHORT" per="month" allowed={balance.short_allowed}
          taken={balance.short_allowed - balance.short_remaining} remaining={balance.short_remaining}
        />
      </div>
      {children}
    </Card>
  );
}
