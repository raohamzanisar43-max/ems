import { Fragment, useEffect, useMemo, useState } from "react";
import api from "../api/client";
import MonthYearPicker from "../components/MonthYearPicker";
import { LEAVE_TYPE_ICONS } from "../components/LeaveBalance";
import { PageHeader, Card, StatusPill, EmptyState, Loading, ErrorBanner, Button, Avatar } from "../components/ui";
import { useAuth } from "../context/useAuth";

const COLUMNS = [
  { key: "PRESENT", label: "Present", className: "text-mint" },
  { key: "LATE", label: "Late", className: "text-amber" },
  { key: "ABSENT", label: "Absent", className: "text-rose" },
  { key: "LEAVE", label: "Leave", className: "text-ink" },
  { key: "SHORT_LEAVE", label: "Short", className: "text-purple" },
  { key: "HALF_DAY", label: "Half day", className: "text-signal" },
];

const FILTERS = [
  { key: "all", label: "Everyone", matches: () => true },
  { key: "late", label: "Came late", matches: (e) => e.late.length > 0 },
  { key: "absent", label: "Absent", matches: (e) => e.absent.length > 0 },
  { key: "leave", label: "Leaves", matches: (e) => e.leaves.length > 0 },
];

const FIELD_CLASS = "bg-panel2 border border-line rounded-lg px-2.5 py-1.5 text-sm text-ink outline-none focus:border-signal";

const capitalize = (word) => word.charAt(0) + word.slice(1).toLowerCase();
const days = (n) => `${n} ${n === 1 ? "day" : "days"}`;

function formatDate(dateStr) {
  return new Date(`${dateStr}T00:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
}

function formatTime(iso) {
  return iso ? new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }) : "—";
}

// "14:30:00" -> "2:30 PM"
const formatClock = (time) => formatTime(`2000-01-01T${time}`);

function leaveDates(leave) {
  const dates = leave.start_date === leave.end_date
    ? formatDate(leave.start_date)
    : `${formatDate(leave.start_date)} to ${formatDate(leave.end_date)}`;
  return leave.start_time && leave.end_time
    ? `${dates}, ${formatClock(leave.start_time)} to ${formatClock(leave.end_time)}`
    : dates;
}

const lateText = (late) => `${formatDate(late.date)} (${formatTime(late.check_in)})`;

function toCsv(employees) {
  const rows = [
    ["Employee", "Username", "Department", ...COLUMNS.map((c) => c.label), "Late on", "Absent on", "Leaves"],
    ...employees.map((e) => [
      e.name, e.username, e.department_name, ...COLUMNS.map((c) => e.counts[c.key]),
      e.late.map(lateText).join("; "),
      e.absent.map(formatDate).join("; "),
      e.leaves.map((l) => `${capitalize(l.leave_type)}: ${leaveDates(l)} (${l.status.toLowerCase()})`).join("; "),
    ]),
  ];
  const cell = (value) => {
    // A name starting with = + - @ must not run as a formula in Excel.
    const text = String(value).replace(/^(?=[=+\-@\t\r])/, "'");
    return `"${text.replaceAll('"', '""')}"`;
  };
  // The BOM makes Excel read the file as UTF-8.
  return `\uFEFF${rows.map((row) => row.map(cell).join(",")).join("\r\n")}`;
}

function DateList({ title, items, empty, className }) {
  return (
    <div>
      <h4 className="text-xs font-semibold text-muted mb-2">{title}</h4>
      {items.length === 0 ? (
        <p className="text-sm text-muted">{empty}</p>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {items.map((text) => (
            <span key={text} className={`text-xs font-medium rounded-md border px-2 py-1 ${className}`}>{text}</span>
          ))}
        </div>
      )}
    </div>
  );
}

function LeaveList({ leaves }) {
  return (
    <div>
      <h4 className="text-xs font-semibold text-muted mb-2">Leaves</h4>
      {leaves.length === 0 ? (
        <p className="text-sm text-muted">No leave this month.</p>
      ) : (
        <ul className="divide-y divide-line border border-line rounded-lg bg-panel">
          {leaves.map((l) => (
            <li key={l.id} className="flex items-start justify-between gap-3 px-3 py-2.5">
              <div className="min-w-0">
                <p className="text-sm text-ink font-medium">
                  <i className={`${LEAVE_TYPE_ICONS[l.leave_type]} text-muted text-xs mr-2`}></i>
                  {capitalize(l.leave_type)}, {leaveDates(l)}
                </p>
                {l.leave_type !== "SHORT" && (
                  <p className="text-xs text-muted mt-0.5">
                    {days(l.days_in_month)} this month
                    {l.status !== "REJECTED" && `. Whole leave: ${days(l.paid_days)} paid, ${days(l.unpaid_days)} unpaid`}
                  </p>
                )}
                {l.reason && <p className="text-xs text-muted mt-0.5 break-words">{l.reason}</p>}
              </div>
              <StatusPill status={l.status} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// Day by day, from the same list as the Attendance page.
function DailyRecords({ employeeId, year, month }) {
  const [records, setRecords] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    const prefix = `${year}-${String(month).padStart(2, "0")}`;
    api.get("/api/attendance/attendance/", {
      params: {
        employee_id: employeeId, missing: "include", page_size: 100,
        date_from: `${prefix}-01`, date_to: `${prefix}-${new Date(year, month, 0).getDate()}`,
      },
    })
      .then(({ data }) => { if (!cancelled) setRecords([...data.results].reverse()); })
      .catch(() => { if (!cancelled) setError("Couldn't load the daily records."); });
    return () => { cancelled = true; };
  }, [employeeId, year, month]);

  if (error) return <ErrorBanner message={error} />;
  if (!records) return <Loading />;
  return (
    <div>
      <h4 className="text-xs font-semibold text-muted mb-2">Day by day</h4>
      {records.length === 0 ? (
        <p className="text-sm text-muted">No attendance this month.</p>
      ) : (
        <div className="overflow-x-auto border border-line rounded-lg bg-panel">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line text-left text-xs text-muted">
                {["Date", "Check in", "Check out", "Hours", "Status"].map((title) => (
                  <th key={title} className="px-3 py-2 font-medium">{title}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {records.map((r) => (
                <tr key={r.date} className="border-b border-line last:border-0">
                  <td className="px-3 py-2 text-ink whitespace-nowrap">{formatDate(r.date)}</td>
                  <td className="px-3 py-2 text-muted whitespace-nowrap">{formatTime(r.check_in)}</td>
                  <td className="px-3 py-2 text-muted whitespace-nowrap">{formatTime(r.check_out)}</td>
                  <td className="px-3 py-2 text-muted whitespace-nowrap">{r.hours_worked || "—"}</td>
                  <td className="px-3 py-2"><StatusPill status={r.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function EmployeeDetail({ employee, year, month }) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 bg-panel2/60 p-4 rounded-lg">
      <div className="space-y-5 min-w-0">
        <DateList
          title="Came late on" items={employee.late.map(lateText)} empty="Never late this month."
          className="bg-amber/10 border-amber/30 text-ink"
        />
        <DateList
          title="Absent on" items={employee.absent.map(formatDate)} empty="Never absent this month."
          className="bg-rose/10 border-rose/30 text-ink"
        />
        <LeaveList leaves={employee.leaves} />
      </div>
      <div className="min-w-0">
        <DailyRecords employeeId={employee.employee_id} year={year} month={month} />
      </div>
    </div>
  );
}

export default function MonthlyReport() {
  const { isHR, isAdmin } = useAuth();
  const allowed = isHR || isAdmin;
  const [period, setPeriod] = useState(() => ({ year: new Date().getFullYear(), month: new Date().getMonth() + 1 }));
  const [employees, setEmployees] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [department, setDepartment] = useState("");
  const [filter, setFilter] = useState("all");
  const [openId, setOpenId] = useState(null);
  const monthKey = `${period.year}-${String(period.month).padStart(2, "0")}`;

  useEffect(() => {
    if (!allowed) return undefined;
    let cancelled = false;
    setLoading(true);
    setError("");
    api.get("/api/attendance/attendance/monthly_report/", { params: { month: monthKey } })
      .then(({ data }) => { if (!cancelled) setEmployees(data.employees); })
      .catch(() => {
        if (cancelled) return;
        setEmployees([]);
        setError("Couldn't load the monthly report.");
      })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [allowed, monthKey]);

  const departments = useMemo(
    () => [...new Set(employees.map((e) => e.department_name).filter(Boolean))].sort(),
    [employees]
  );
  // The chosen department may have nobody in another month.
  const activeDepartment = departments.includes(department) ? department : "";

  const text = search.trim().toLowerCase();
  const { matches } = FILTERS.find((f) => f.key === filter);
  const shown = employees.filter((e) => (
    matches(e)
    && (!activeDepartment || e.department_name === activeDepartment)
    && (e.name.toLowerCase().includes(text) || e.username.toLowerCase().includes(text))
  ));

  function downloadCsv() {
    const url = window.URL.createObjectURL(new Blob([toCsv(shown)], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `monthly_report_${monthKey}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  }

  if (!allowed) {
    return <EmptyState icon="fa-solid fa-lock" title="Only HR and Admin can see the monthly report" />;
  }

  return (
    <div>
      <PageHeader
        eyebrow="Attendance and leaves"
        title="Monthly Report"
        icon="fa-solid fa-chart-column"
        action={
          <Button onClick={downloadCsv} disabled={loading || shown.length === 0}>
            <i className="fa-solid fa-file-arrow-down"></i> Export sheet
          </Button>
        }
      />

      <ErrorBanner message={error} />

      <Card className="p-5">
        <div className="flex items-center gap-3 flex-wrap mb-4">
          <MonthYearPicker year={period.year} month={period.month} onChange={(year, month) => setPeriod({ year, month })} />
          <div className="relative">
            <i className="fa-solid fa-magnifying-glass absolute left-3 top-1/2 -translate-y-1/2 text-muted text-xs"></i>
            <input
              type="search" aria-label="Search employee" placeholder="Search employee…"
              value={search} onChange={(e) => setSearch(e.target.value)}
              className={`${FIELD_CLASS} !pl-8 w-56`}
            />
          </div>
          <select aria-label="Department" value={activeDepartment} onChange={(e) => setDepartment(e.target.value)} className={FIELD_CLASS}>
            <option value="">All departments</option>
            {departments.map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
          <div className="flex gap-1.5 flex-wrap">
            {FILTERS.map((f) => (
              <button
                key={f.key} type="button" aria-pressed={filter === f.key} onClick={() => setFilter(f.key)}
                className={`px-3 py-1.5 rounded-lg text-sm font-medium border transition ${
                  filter === f.key ? "bg-signal text-white border-signal" : "bg-panel2 text-muted border-line hover:bg-line"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <Loading />
        ) : shown.length === 0 ? (
          !error && <EmptyState icon="fa-solid fa-users" title="No employees found" hint="Choose another month, or change the search and filters." />
        ) : (
          <>
            <p className="text-xs text-muted mb-2">
              {shown.length} {shown.length === 1 ? "employee" : "employees"}. Click a name for the full month.
            </p>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-line text-left text-xs text-muted">
                    <th className="px-2 py-2 font-medium">Employee</th>
                    <th className="px-2 py-2 font-medium">Department</th>
                    {COLUMNS.map((c) => <th key={c.key} className="px-2 py-2 font-medium text-right whitespace-nowrap">{c.label}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {shown.map((e) => {
                    const open = openId === e.employee_id;
                    return (
                      <Fragment key={e.employee_id}>
                        <tr className={`border-b border-line ${open ? "" : "last:border-0"}`}>
                          <td className="px-2 py-2">
                            <button
                              type="button" aria-expanded={open} onClick={() => setOpenId(open ? null : e.employee_id)}
                              className="flex items-center gap-2.5 text-left text-ink font-medium hover:text-signal transition"
                            >
                              <i className={`fa-solid fa-chevron-right text-[10px] text-muted transition-transform ${open ? "rotate-90" : ""}`}></i>
                              <Avatar name={e.name} />
                              <span className="whitespace-nowrap">{e.name}</span>
                            </button>
                          </td>
                          <td className="px-2 py-2 text-muted whitespace-nowrap">{e.department_name || "—"}</td>
                          {COLUMNS.map((c) => (
                            <td key={c.key} className={`px-2 py-2 text-right tabular-nums ${e.counts[c.key] ? `font-semibold ${c.className}` : "text-muted"}`}>
                              {e.counts[c.key]}
                            </td>
                          ))}
                        </tr>
                        {open && (
                          <tr className="border-b border-line last:border-0">
                            <td colSpan={COLUMNS.length + 2} className="p-2">
                              <EmployeeDetail employee={e} year={period.year} month={period.month} />
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
