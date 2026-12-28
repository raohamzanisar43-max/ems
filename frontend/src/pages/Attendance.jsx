import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import api from "../api/client";
import { useAuth } from "../context/useAuth";
import { usePaginatedList } from "../hooks/usePaginatedList";
import LeaveBalance from "../components/LeaveBalance";
import { PageHeader, Card, StatusPill, EmptyState, Loading, ErrorBanner, Button, Avatar, Pagination } from "../components/ui";

const ATTENDANCE_STYLES = `
.attendance-page { width: 100%; }
.attendance-welcome {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  min-height: 114px;
  padding: 24px 26px;
  margin-bottom: 18px;
  background: #fff;
  border: 1px solid #c1c6d4;
  border-radius: 10px;
  box-shadow: 0 4px 15px rgba(0,0,0,.05);
  overflow: hidden;
}
.attendance-welcome::after {
  content: "";
  position: absolute;
  width: 260px;
  height: 260px;
  right: -90px;
  top: -150px;
  border-radius: 50%;
  background: rgba(0,95,183,.08);
  filter: blur(28px);
}
.attendance-welcome h2 { position: relative; z-index: 1; margin: 0; font-size: 25px; line-height: 1.2; font-weight: 700; color: #171c1f; }
.attendance-welcome p { position: relative; z-index: 1; margin: 7px 0 0; font-size: 14px; color: #414752; }
.attendance-current-status { position: relative; z-index: 2; text-align: right; flex: 0 0 auto; }
.attendance-current-status > p { margin: 0; color: #00478c; font-size: 12px; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; }
.attendance-status-pill {
  display: inline-flex; align-items: center; gap: 7px; margin-top: 6px;
  padding: 7px 12px; border-radius: 999px; font-size: 14px; font-weight: 500;
}
.attendance-status-success { color: #10b981; background: rgba(16,185,129,.08); border: 1px solid rgba(16,185,129,.3); }
.attendance-status-neutral { color: #727783; background: #f0f4f8; border: 1px solid #c1c6d4; }
.attendance-status-dot { width: 8px; height: 8px; border-radius: 50%; background: currentColor; }
.attendance-status-success .attendance-status-dot { animation: attendance-pulse 1.8s ease-in-out infinite; box-shadow: 0 0 8px rgba(16,185,129,.75); }
@keyframes attendance-pulse { 0%,100% { transform: scale(1); opacity: 1; } 50% { transform: scale(.7); opacity: .65; } }

.attendance-actions { display: flex; justify-content: flex-end; align-items: center; gap: 9px; flex-wrap: wrap; margin-bottom: 18px; }
.attendance-metrics { margin-bottom: 2px; }
.attendance-flip-card { height: 138px; perspective: 1000px; }
.attendance-flip-inner {
  position: relative; width: 100%; height: 100%;
  transition: transform .6s cubic-bezier(.4,0,.2,1);
  transform-style: preserve-3d; cursor: pointer;
}
.attendance-flip-card:hover .attendance-flip-inner { transform: rotateY(180deg); }
.attendance-flip-face {
  position: absolute; inset: 0; backface-visibility: hidden; -webkit-backface-visibility: hidden;
  background: #fff; border: 1px solid #c1c6d4; border-radius: 10px;
  box-shadow: 0 4px 15px rgba(0,0,0,.05);
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  padding: 20px; transition: box-shadow .3s ease, border-color .3s ease;
}
.attendance-flip-card:hover .attendance-flip-face { border-color: rgba(0,71,140,.3); box-shadow: 0 10px 30px -5px rgba(0,0,0,.1); }
.attendance-flip-back { transform: rotateY(180deg); }
.attendance-tile-icon { color: #00478c; font-size: 31px; line-height: 1; margin-bottom: 18px; }
.attendance-tile-label { margin: 0; color: #414752; font-size: 12px; line-height: 16px; font-weight: 700; letter-spacing: .05em; text-transform: uppercase; text-align: center; }
.attendance-tile-value { color: #171c1f; font-size: 34px; line-height: 1; font-weight: 700; letter-spacing: -.02em; }
.attendance-tile-hint { margin: 7px 0 0; color: #414752; font-size: 14px; }
.attendance-filter {
  padding: 6px 11px; border-radius: 999px; border: 1px solid #c1c6d4;
  background: #fff; color: #414752; font-size: 12px; font-weight: 500; cursor: pointer;
  transition: all .2s ease;
}
.attendance-filter:hover { background: #f0f4f8; color: #171c1f; }
.attendance-filter.active { color: #00478c; border-color: #00478c; background: rgba(0,95,183,.08); box-shadow: 0 0 10px rgba(0,95,183,.1); }
.attendance-report-card { min-width: 0; }
.attendance-table th { padding: 0 8px 10px; font-weight: 600; }
.attendance-table td { padding: 12px 8px; font-size: 13px; }
.attendance-table tbody tr { transition: background .2s ease; }
.attendance-table tbody tr:hover { background: #f6fafe; }
@media (max-width: 768px) {
  .attendance-welcome { align-items: flex-start; flex-direction: column; }
  .attendance-current-status { text-align: left; }
  .attendance-actions { justify-content: flex-start; }
  .attendance-flip-card { height: 126px; }
  .attendance-tile-icon { margin-bottom: 12px; }
  .attendance-tile-value { font-size: 28px; }
}
@media (prefers-reduced-motion: reduce) {
  .attendance-flip-inner { transition: none; }
  .attendance-status-success .attendance-status-dot { animation: none; }
}
`;

const STATUS_DOT = {
  PRESENT: "bg-mint",
  LATE: "bg-amber",
  ABSENT: "bg-rose",
  NOT_CHECKED_IN: "bg-rose",
  HALF_DAY: "bg-signal",
  SHORT_LEAVE: "bg-purple",
  LEAVE: "bg-muted",
};

const WEEKDAY_LABELS = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];
const MONTH_NAMES = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const ROLE_LABELS = {
  ADMIN: "Admin",
  CEO: "CEO",
  COO: "COO",
  CTO: "CTO",
  HR: "HR",
  OPERATION_MANAGER: "Operation Manager",
  BUSINESS_HEAD: "Business Head",
  INFORMATION_SECURITY: "Information Security",
  PROJECT_MANAGER: "Project Manager",
  FINANCE: "Finance",
  TEAM_LEAD: "Team Lead",
  EMPLOYEE: "Employee",
};

// Saturday and Sunday are off.
function isWeeklyOff(date) {
  return [0, 6].includes(date.getDay());
}

// Local calendar date (toISOString gives the UTC date, which can be a day off).
function todayStr() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function pad2(n) {
  return String(n).padStart(2, "0");
}

function isoDate(year, month1based, day) {
  return `${year}-${pad2(month1based)}-${pad2(day)}`;
}

function monthLabel(year, month1based) {
  return new Date(year, month1based - 1, 1).toLocaleDateString("en-US", { month: "long", year: "numeric" });
}

function formatTime(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
}

function employeeName(emp) {
  const full = `${emp.first_name || ""} ${emp.last_name || ""}`.trim();
  return full || emp.username;
}

async function fetchAllPages(endpoint, extraParams = {}) {
  const { data } = await api.get(endpoint, { params: { page_size: 500, ...extraParams } });
  return Array.isArray(data?.results) ? data.results : (Array.isArray(data) ? data : []);
}

/* ============================== Mini calendar ============================== */

function MiniCalendar({ year, month, recordsByDate, onPrev, onNext }) {
  const daysInMonth = new Date(year, month, 0).getDate();
  const startWeekday = new Date(year, month - 1, 1).getDay();
  const cells = [...Array(startWeekday).fill(null), ...Array.from({ length: daysInMonth }, (_, i) => i + 1)];
  const today = todayStr();

  return (
    <Card className="p-5">
      <div className="flex items-center justify-between mb-4">
        <h3 className="font-display text-base font-bold text-ink">Month Overview</h3>
        <div className="flex items-center gap-1.5">
          <button onClick={onPrev} className="w-7 h-7 rounded-lg hover:bg-panel2 text-muted hover:text-ink transition flex items-center justify-center">
            <i className="fa-solid fa-chevron-left text-xs"></i>
          </button>
          <span className="text-xs font-semibold text-muted min-w-[7rem] text-center">{monthLabel(year, month)}</span>
          <button onClick={onNext} className="w-7 h-7 rounded-lg hover:bg-panel2 text-muted hover:text-ink transition flex items-center justify-center">
            <i className="fa-solid fa-chevron-right text-xs"></i>
          </button>
        </div>
      </div>

      <div className="grid grid-cols-7 gap-1.5 text-center">
        {WEEKDAY_LABELS.map((w) => (
          <span key={w} className="text-[10px] font-bold text-muted uppercase py-1">{w}</span>
        ))}
        {cells.map((day, i) => {
          if (day === null) return <span key={`empty-${i}`}></span>;
          const dateStr = isoDate(year, month, day);
          const record = recordsByDate[dateStr];
          const isToday = dateStr === today;
          return (
            <div
              key={dateStr}
              className={`aspect-square rounded-lg flex items-center justify-center text-xs font-semibold relative ${
                isToday ? "border-2 border-signal shadow-[0_0_10px_rgba(0,95,183,0.2)]" : "border"
              } ${
                record?.status === "PRESENT" ? "bg-mint/10 text-mint border-mint/30" :
                record?.status === "LATE" ? "bg-amber/10 text-amber border-amber/30" :
                record?.status === "ABSENT" ? "bg-rose/10 text-rose border-rose/30" :
                record?.status === "HALF_DAY" ? "bg-signal/10 text-signal border-signal/30" :
                record?.status === "SHORT_LEAVE" ? "bg-purple/10 text-purple border-purple/30" :
                record?.status === "LEAVE" ? "bg-panel2 text-ink border-line" :
                "bg-transparent border-transparent text-muted"
              }`}
              title={record?.status_display}
            >
              {day}
            </div>
          );
        })}
      </div>

      <div className="flex flex-wrap items-center gap-3 mt-4 pt-3 border-t border-line text-[11px] text-muted">
        <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-mint"></span>Present</span>
        <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-amber"></span>Late</span>
        <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-signal"></span>Half day</span>
        <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-rose"></span>Absent</span>
        <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-purple"></span>Short</span>
        <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-muted"></span>Leave</span>
      </div>
    </Card>
  );
}

function StatTile({ icon, label, value, hint }) {
  return (
    <div className="attendance-flip-card">
      <div className="attendance-flip-inner">
        <div className="attendance-flip-face attendance-flip-front">
          <span className="attendance-tile-icon">
            <i className={icon}></i>
          </span>
          <p className="attendance-tile-label">{label}</p>
        </div>
        <div className="attendance-flip-face attendance-flip-back">
          <div className="attendance-tile-value">{value}</div>
          {hint && <p className="attendance-tile-hint">{hint}</p>}
        </div>
      </div>
    </div>
  );
}
function MonthYearPicker({ year, month, onChange }) {
  const currentYear = new Date().getFullYear();
  const years = [currentYear, currentYear - 1];
  return (
    <div className="flex items-center gap-1.5">
      <select
        value={month}
        onChange={(e) => onChange(year, Number(e.target.value))}
        className="bg-panel2 border border-line rounded-lg px-2.5 py-1.5 text-sm text-ink outline-none focus:border-signal"
      >
        {MONTH_NAMES.map((m, i) => (
          <option key={m} value={i + 1}>{m}</option>
        ))}
      </select>
      <select
        value={year}
        onChange={(e) => onChange(Number(e.target.value), month)}
        className="bg-panel2 border border-line rounded-lg px-2.5 py-1.5 text-sm text-ink outline-none focus:border-signal"
      >
        {years.map((y) => (
          <option key={y} value={y}>{y}</option>
        ))}
      </select>
    </div>
  );
}

/* ============================== Self (personal) attendance ============================== */

function MyAttendancePanel({ user }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [viewYear, setViewYear] = useState(() => new Date().getFullYear());
  const [viewMonth, setViewMonth] = useState(() => new Date().getMonth() + 1);
  const [reportFilter, setReportFilter] = useState("last10");
  const [todayRow, setTodayRow] = useState(null);
  const [balance, setBalance] = useState(null);
  const latestLoad = useRef(0);
  const today = todayStr();
  const monthParams = {
    employee_id: user?.id,
    date_from: isoDate(viewYear, viewMonth, 1),
    date_to: isoDate(viewYear, viewMonth, new Date(viewYear, viewMonth, 0).getDate()),
    missing: "include",
  };

  async function load() {
    const thisLoad = ++latestLoad.current;
    setLoading(true);
    try {
      const [list, now] = await Promise.all([
        fetchAllPages("/api/attendance/attendance/", monthParams),
        fetchAllPages("/api/attendance/attendance/", { employee_id: user?.id, date_from: today, date_to: today }),
      ]);
      if (thisLoad !== latestLoad.current) return;
      setRows(list);
      setTodayRow(now[0] || null);
    } catch {
      if (thisLoad === latestLoad.current) setError("Couldn't load your attendance.");
    } finally {
      if (thisLoad === latestLoad.current) setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id, viewYear, viewMonth]);

  useEffect(() => {
    api.get("/api/leaves/leaves/balance/")
      .then(({ data }) => setBalance(data))
      .catch(() => {});
  }, [user?.id]);

  const monthPrefix = `${viewYear}-${pad2(viewMonth)}`;
  const monthRows = useMemo(
    () => rows.filter((r) => r.date?.startsWith(monthPrefix)).sort((a, b) => (a.date < b.date ? 1 : -1)),
    [rows, monthPrefix]
  );

  const recordsByDate = useMemo(() => {
    const map = {};
    monthRows.forEach((r) => { map[r.date] = r; });
    return map;
  }, [monthRows]);

  const isCheckedIn = Boolean(todayRow?.check_in);
  const isCheckedOut = Boolean(todayRow?.check_out);

  const presentCount = monthRows.filter((r) => (
    ["PRESENT", "LATE", "HALF_DAY"].includes(r.status) || (r.status === "SHORT_LEAVE" && r.check_in)
  )).length;
  const leaveCount = monthRows.filter((r) => r.status === "LEAVE").length;
  const absentCount = monthRows.filter((r) => r.status === "ABSENT").length;
  // Approved leave, and today before checking in, do not lower the attendance rate.
  const recordedCount = monthRows.filter((r) => !["LEAVE", "NOT_CHECKED_IN"].includes(r.status)).length;
  const monthlyRate = recordedCount > 0 ? Math.round((presentCount / recordedCount) * 100) : 0;

  const withHours = monthRows.filter((r) => r.check_in && r.check_out);
  const avgMinutes = withHours.length
    ? Math.round(
        withHours.reduce(
          (sum, r) => sum + (new Date(r.check_out) - new Date(r.check_in)) / 60000,
          0
        ) / withHours.length
      )
    : 0;
  const avgHoursLabel = withHours.length
    ? `${Math.floor(avgMinutes / 60)}h ${pad2(avgMinutes % 60)}m`
    : "—";

  const dailyRows = useMemo(() => {
    const daysInMonth = new Date(viewYear, viewMonth, 0).getDate();
    const out = [];
    for (let day = 1; day <= daysInMonth; day += 1) {
      const dateStr = isoDate(viewYear, viewMonth, day);
      if (dateStr > today) break;
      const date = new Date(viewYear, viewMonth - 1, day);
      out.push({
        dateStr,
        day,
        dayLabel: date.toLocaleDateString("en-US", { weekday: "short" }),
        record: recordsByDate[dateStr] || null,
        isWeekend: isWeeklyOff(date),
      });
    }
    return out.reverse();
  }, [viewYear, viewMonth, recordsByDate, today]);

  const reportRows = reportFilter === "last10" ? dailyRows.slice(0, 10) : dailyRows;

  const statusLabel = isCheckedOut ? "Checked Out" : isCheckedIn ? "Checked In" : "Not Checked In";
  const statusClass = isCheckedIn ? "attendance-status-success" : "attendance-status-neutral";

  async function checkIn() {
    setBusy(true);
    setError("");
    try {
      await api.post("/api/attendance/attendance/check_in/");
      await load();
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't check in.");
    } finally {
      setBusy(false);
    }
  }

  async function checkOut() {
    setBusy(true);
    setError("");
    try {
      await api.post("/api/attendance/attendance/check_out/");
      await load();
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't check out — did you check in today?");
    } finally {
      setBusy(false);
    }
  }

  function shiftMonth(delta) {
    let m = viewMonth + delta;
    let y = viewYear;
    if (m < 1) { m = 12; y -= 1; }
    if (m > 12) { m = 1; y += 1; }
    setViewMonth(m);
    setViewYear(y);
    setReportFilter("last10");
  }

  async function downloadCsv() {
    try {
      const { data } = await api.get("/api/attendance/attendance/export_csv/", {
        params: monthParams,
        responseType: "blob",
      });
      const url = window.URL.createObjectURL(new Blob([data], { type: "text/csv" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = `attendance_${viewYear}-${pad2(viewMonth)}.csv`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch {
      setError("Couldn't download attendance CSV.");
    }
  }

  return (
    <div className="attendance-page">
      <div className="attendance-welcome">
        <div>
          <h2>Good Morning, {user?.first_name || user?.username || "there"}</h2>
          <p>Here is your attendance overview for {monthLabel(viewYear, viewMonth)}.</p>
        </div>
        <div className="attendance-current-status">
          <p>Current Status</p>
          <span className={`attendance-status-pill ${statusClass}`}>
            <span className="attendance-status-dot"></span>
            {statusLabel}
          </span>
        </div>
      </div>

      <div className="attendance-actions">
        <MonthYearPicker
          year={viewYear}
          month={viewMonth}
          onChange={(y, m) => { setViewYear(y); setViewMonth(m); }}
        />
        <Button variant="ghost" onClick={checkIn} disabled={busy || isCheckedIn}>
          <i className="fa-solid fa-right-to-bracket"></i> Check in
        </Button>
        <Button onClick={checkOut} disabled={busy || !isCheckedIn || isCheckedOut}>
          <i className="fa-solid fa-right-from-bracket"></i> Check out
        </Button>
        <Button variant="ghost" onClick={downloadCsv}>
          <i className="fa-solid fa-file-arrow-down"></i> Download CSV
        </Button>
      </div>

      <ErrorBanner message={error} />

      {loading ? (
        <Loading />
      ) : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-4 attendance-metrics">
            <StatTile icon="fa-solid fa-percent" label="Monthly Rate" value={`${monthlyRate}%`} />
            <StatTile icon="fa-solid fa-calendar-check" label="Total Present" value={presentCount} hint="Days" />
            <StatTile icon="fa-solid fa-calendar-xmark" label="Total Leaves" value={leaveCount} hint="Days" />
            <StatTile icon="fa-solid fa-user-xmark" label="Total Absent" value={absentCount} hint="Days" />
            <StatTile icon="fa-solid fa-clock" label="Avg Work Hours" value={avgHoursLabel} hint="Hrs/Day" />
          </div>

          {balance && (
            <div className="mt-5">
              <LeaveBalance
                balance={balance}
                action={<Link to="/leaves" className="text-xs font-semibold text-signal hover:underline">See my leaves</Link>}
              />
            </div>
          )}

          <div className="grid grid-cols-1 xl:grid-cols-[332px_minmax(0,1fr)] gap-6 attendance-lower">
            <MiniCalendar
              year={viewYear}
              month={viewMonth}
              recordsByDate={recordsByDate}
              onPrev={() => shiftMonth(-1)}
              onNext={() => shiftMonth(1)}
            />

            <Card className="p-5 attendance-report-card">
              <div className="flex items-center justify-between mb-4 gap-3 flex-wrap">
                <h3 className="font-display text-lg font-bold text-ink">Monthly Attendance Report</h3>
                <div className="flex gap-2">
                  <button
                    onClick={() => setReportFilter("last10")}
                    className={`attendance-filter ${reportFilter === "last10" ? "active" : ""}`}
                  >
                    Last 10 Days
                  </button>
                  <button
                    onClick={() => setReportFilter("full")}
                    className={`attendance-filter ${reportFilter === "full" ? "active" : ""}`}
                  >
                    Full Month
                  </button>
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse attendance-table">
                  <thead>
                    <tr className="border-b border-line text-muted text-xs">
                      <th>Date</th>
                      <th>Status</th>
                      <th>Check-In</th>
                      <th>Check-Out</th>
                      <th>Hours</th>
                      <th>Location</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reportRows.map((d) => {
                      const r = d.record;
                      let status = r?.status;
                      if (!status && d.isWeekend) status = "WEEKLY_OFF";
                      return (
                        <tr key={d.dateStr} className="border-b border-line last:border-0">
                          <td className="font-medium text-ink whitespace-nowrap">
                            {new Date(`${d.dateStr}T00:00:00`).toLocaleDateString("en-US", {
                              month: "short",
                              day: "numeric",
                              weekday: "short",
                            })}
                          </td>
                          <td className="whitespace-nowrap">
                            {status === "WEEKLY_OFF" ? (
                              <span className="text-xs text-muted">Weekly Off</span>
                            ) : r ? (
                              <StatusPill status={r.status} />
                            ) : (
                              <span className="text-xs text-muted">No record</span>
                            )}
                          </td>
                          <td className="text-muted whitespace-nowrap">{formatTime(r?.check_in)}</td>
                          <td className="text-muted whitespace-nowrap">{formatTime(r?.check_out)}</td>
                          <td className={`whitespace-nowrap ${r?.hours_worked ? "text-signal font-semibold" : "text-muted"}`}>
                            {r?.hours_worked || "—"}
                          </td>
                          <td className="text-muted whitespace-nowrap">{(r?.check_in && r.location_display) || "—"}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {reportRows.length === 0 && (
                <EmptyState icon="fa-solid fa-calendar" title="No attendance data" hint="Check in to start logging attendance." />
              )}

              <div className="flex justify-center mt-4 pt-3 border-t border-line">
                <button
                  onClick={() => setReportFilter("full")}
                  className="font-semibold text-xs text-signal hover:underline"
                >
                  View Full History
                </button>
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

/* ============================== Manager: employee detail drill-down ============================== */

function MarkPresentModal({ employee, dateStr, onClose, onDone }) {
  const isToday = dateStr === todayStr();
  const nowHHMM = `${pad2(new Date().getHours())}:${pad2(new Date().getMinutes())}`;
  const [time, setTime] = useState(isToday && nowHHMM < "09:30" ? nowHHMM : "09:30");
  const [status, setStatus] = useState("PRESENT");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(e) {
    e.preventDefault();
    if (!reason.trim()) {
      setError("Please enter a reason for authorizing this attendance.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api.post("/api/attendance/attendance/mark_present/", {
        employee_id: employee.id,
        date: dateStr,
        check_in_time: time,
        status,
        reason: reason.trim(),
      });
      onDone();
    } catch (err) {
      const d = err?.response?.data;
      setError(d?.detail || d?.reason || d?.check_in_time || d?.status || d?.date || "Couldn't mark attendance.");
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <form onSubmit={submit} onClick={(e) => e.stopPropagation()} className="w-full max-w-md bg-white rounded-xl border border-line shadow-xl p-6 space-y-4">
        <div>
          <h3 className="font-display text-lg font-extrabold text-ink">Authorize Attendance</h3>
          <p className="text-xs text-muted mt-1">
            Mark attendance for <span className="font-semibold text-ink">{employeeName(employee)}</span> on{" "}
            <span className="font-semibold text-ink">{dateStr}</span>. This action is logged with your name.
          </p>
        </div>
        <ErrorBanner message={error} />
        <div className="grid grid-cols-2 gap-3">
          <label className="block text-xs font-medium text-muted">
            Status
            <select value={status} onChange={(e) => setStatus(e.target.value)}
              className="mt-1 w-full rounded-lg border border-line px-3 py-2 text-sm text-ink bg-white">
              <option value="PRESENT">Present</option>
              <option value="LATE">Late</option>
              <option value="HALF_DAY">Half day</option>
            </select>
          </label>
          <label className="block text-xs font-medium text-muted">
            Arrival time
            <input type="time" value={time} max={isToday ? nowHHMM : undefined} onChange={(e) => setTime(e.target.value)} required
              className="mt-1 w-full rounded-lg border border-line px-3 py-2 text-sm text-ink" />
          </label>
        </div>
        <label className="block text-xs font-medium text-muted">
          Reason (required)
          <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={500}
            placeholder="e.g. Reached the office at 9:25 AM but forgot to check in."
            className="mt-1 w-full rounded-lg border border-line px-3 py-2 text-sm text-ink" />
        </label>
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="px-4 py-2 rounded-lg bg-panel2 border border-line text-sm text-ink hover:bg-line transition">Cancel</button>
          <Button type="submit" disabled={busy}>{busy ? "Saving…" : "Mark Attendance"}</Button>
        </div>
      </form>
    </div>
  );
}

function EmployeeAttendanceDetail({ employee, onBack }) {
  const { user: authUser } = useAuth();
  // Mirrors can_authorize_attendance on the backend (which is the real gate).
  const isAdmin = authUser?.role === "COO" || authUser?.username?.toLowerCase() === "superadmin";
  const [markDate, setMarkDate] = useState(null);
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [viewYear, setViewYear] = useState(() => new Date().getFullYear());
  const [viewMonth, setViewMonth] = useState(() => new Date().getMonth() + 1);
  const [page, setPage] = useState(1);
  const PAGE_SIZE = 10;

  const monthParams = {
    employee_id: employee.id,
    date_from: isoDate(viewYear, viewMonth, 1),
    date_to: isoDate(viewYear, viewMonth, new Date(viewYear, viewMonth, 0).getDate()),
    missing: "include",
  };
  const latestLoad = useRef(0);

  async function load() {
    const thisLoad = ++latestLoad.current;
    setLoading(true);
    setError("");
    try {
      const list = await fetchAllPages("/api/attendance/attendance/", monthParams);
      if (thisLoad === latestLoad.current) setRows(list);
    } catch {
      if (thisLoad === latestLoad.current) setError("Couldn't load this employee's attendance.");
    } finally {
      if (thisLoad === latestLoad.current) setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [employee.id, viewYear, viewMonth]);

  useEffect(() => {
    setPage(1);
  }, [viewYear, viewMonth]);

  const monthPrefix = `${viewYear}-${pad2(viewMonth)}`;
  const monthRows = useMemo(
    () => rows.filter((r) => r.date?.startsWith(monthPrefix)),
    [rows, monthPrefix]
  );
  const recordsByDate = useMemo(() => {
    const map = {};
    monthRows.forEach((r) => { map[r.date] = r; });
    return map;
  }, [monthRows]);

  const daysInMonth = new Date(viewYear, viewMonth, 0).getDate();
  const dailyRows = useMemo(() => {
    const out = [];
    for (let d = 1; d <= daysInMonth; d++) {
      const dateStr = isoDate(viewYear, viewMonth, d);
      const date = new Date(viewYear, viewMonth - 1, d);
      const isWeekend = isWeeklyOff(date);
      const record = recordsByDate[dateStr];
      out.push({
        dateStr,
        dayLabel: date.toLocaleDateString("en-US", { weekday: "short" }),
        isWeekend,
        record: record || null,
      });
    }
    return out;
  }, [daysInMonth, viewYear, viewMonth, recordsByDate]);

  const workingDaysTotal = dailyRows.filter((d) => !d.isWeekend).length;
  const presentDays = monthRows.filter((r) => r.status === "PRESENT").length;
  const halfDays = monthRows.filter((r) => r.status === "HALF_DAY").length;
  const absentDays = monthRows.filter((r) => r.status === "ABSENT").length;
  const lateDays = monthRows.filter((r) => r.status === "LATE").length;
  const shortDays = monthRows.filter((r) => r.status === "SHORT_LEAVE").length;
  const leaveDays = monthRows.filter((r) => r.status === "LEAVE").length;

  const totalPages = Math.max(1, Math.ceil(dailyRows.length / PAGE_SIZE));
  const pageRows = dailyRows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  function shiftMonth(delta) {
    let m = viewMonth + delta;
    let y = viewYear;
    if (m < 1) { m = 12; y -= 1; }
    if (m > 12) { m = 1; y += 1; }
    setViewMonth(m);
    setViewYear(y);
  }

  async function downloadCsv() {
    try {
      const { data } = await api.get("/api/attendance/attendance/export_csv/", {
        params: monthParams,
        responseType: "blob",
      });
      const url = window.URL.createObjectURL(new Blob([data], { type: "text/csv" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = `attendance_${viewYear}-${pad2(viewMonth)}_${employee.username}.csv`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch {
      setError("Couldn't download this employee's attendance CSV.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-2 text-xs text-muted">
        <button onClick={onBack} className="hover:text-signal transition">Attendance</button>
        <i className="fa-solid fa-chevron-right text-[9px]"></i>
        <span className="text-ink font-medium">Employee Attendance</span>
      </div>

      <Card className="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <button onClick={onBack} className="w-9 h-9 rounded-lg bg-panel2 border border-line text-ink hover:bg-line transition flex items-center justify-center shrink-0">
            <i className="fa-solid fa-arrow-left text-xs"></i>
          </button>
          <Avatar name={employeeName(employee)} size="md" />
          <div>
            <h2 className="font-display text-lg font-extrabold text-ink">{employeeName(employee)}</h2>
            <p className="text-xs text-muted">{ROLE_LABELS[employee.role] || employee.role}{employee.department_name ? ` · ${employee.department_name}` : ""}</p>
          </div>
        </div>
        <div className="flex items-center gap-2.5 flex-wrap">
          <MonthYearPicker year={viewYear} month={viewMonth} onChange={(y, m) => { setViewYear(y); setViewMonth(m); }} />
          <Button onClick={downloadCsv}>
            <i className="fa-solid fa-file-arrow-down"></i> Download CSV
          </Button>
        </div>
      </Card>

      <ErrorBanner message={error} />

      {markDate && (
        <MarkPresentModal
          employee={employee}
          dateStr={markDate}
          onClose={() => setMarkDate(null)}
          onDone={() => { setMarkDate(null); load(); }}
        />
      )}

      {loading ? (
        <Loading />
      ) : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-4">
            <StatTile icon="fa-solid fa-briefcase" label="Total working days" value={workingDaysTotal} />
            <StatTile icon="fa-solid fa-calendar-check" label="Present days" value={presentDays} />
            <StatTile icon="fa-solid fa-mug-hot" label="Half days" value={halfDays} />
            <StatTile icon="fa-solid fa-calendar-xmark" label="Absent days" value={absentDays} />
            <StatTile icon="fa-solid fa-clock" label="Late days" value={lateDays} />
            <StatTile icon="fa-solid fa-person-walking-arrow-right" label="Short days" value={shortDays} />
            <StatTile icon="fa-solid fa-umbrella-beach" label="Leave days" value={leaveDays} />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-[1fr_360px] gap-6">
            <Card className="p-5">
              <h3 className="font-display text-base font-bold text-ink mb-3">Daily Attendance Record</h3>
              <div className="overflow-x-auto -mx-1">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-line text-left text-[11px] uppercase tracking-wide text-muted">
                      <th className="px-1 py-2 font-medium">Date</th>
                      <th className="px-1 py-2 font-medium">Day</th>
                      <th className="px-1 py-2 font-medium">Check in</th>
                      <th className="px-1 py-2 font-medium">Check out</th>
                      <th className="px-1 py-2 font-medium">Hours</th>
                      <th className="px-1 py-2 font-medium">Location</th>
                      <th className="px-1 py-2 font-medium">Status</th>
                      {isAdmin && <th className="px-1 py-2 font-medium">Action</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {pageRows.map((d) => (
                      <tr key={d.dateStr} className="border-b border-line last:border-0">
                        <td className="px-1 py-2 text-ink font-medium whitespace-nowrap">{d.dateStr}</td>
                        <td className="px-1 py-2 text-muted whitespace-nowrap">{d.dayLabel}</td>
                        <td className="px-1 py-2 text-muted font-mono whitespace-nowrap">{d.record ? formatTime(d.record.check_in) : "—"}</td>
                        <td className="px-1 py-2 text-muted font-mono whitespace-nowrap">{d.record ? formatTime(d.record.check_out) : "—"}</td>
                        <td className="px-1 py-2 text-muted font-mono whitespace-nowrap">{d.record?.hours_worked || "—"}</td>
                        <td className="px-1 py-2 text-muted whitespace-nowrap">{(d.record?.check_in && d.record.location_display) || "—"}</td>
                        <td className="px-1 py-2 whitespace-nowrap">
                          {d.record ? (
                            <StatusPill status={d.record.status} />
                          ) : d.isWeekend ? (
                            <span className="text-xs text-muted">Weekly Off</span>
                          ) : (
                            <span className="text-xs text-muted">No record</span>
                          )}
                          {d.record?.is_manual && (
                            <span className="ml-1.5 text-[10px] text-signal font-semibold" title={`Authorized by ${d.record.marked_by_username}: ${d.record.mark_reason}`}>
                              <i className="fa-solid fa-user-shield"></i> Authorized
                            </span>
                          )}
                        </td>
                        {isAdmin && (
                          <td className="px-1 py-2 whitespace-nowrap">
                            {d.dateStr <= todayStr() && (!d.isWeekend || d.record) && d.record?.status !== "PRESENT" && (
                              <button onClick={() => setMarkDate(d.dateStr)} className="text-xs font-semibold text-signal hover:underline">
                                Mark Attendance
                              </button>
                            )}
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="flex items-center justify-between mt-4 pt-3 border-t border-line">
                <p className="text-xs text-muted">
                  Showing {(page - 1) * PAGE_SIZE + 1} to {Math.min(page * PAGE_SIZE, dailyRows.length)} of {dailyRows.length} days
                </p>
                <div className="flex items-center gap-1.5">
                  {Array.from({ length: totalPages }, (_, i) => i + 1).map((p) => (
                    <button
                      key={p}
                      onClick={() => setPage(p)}
                      className={`w-7 h-7 rounded-lg text-xs font-semibold transition ${
                        p === page ? "bg-signal text-white" : "bg-panel2 text-muted hover:bg-line"
                      }`}
                    >
                      {p}
                    </button>
                  ))}
                </div>
              </div>
            </Card>

            <MiniCalendar year={viewYear} month={viewMonth} recordsByDate={recordsByDate} onPrev={() => shiftMonth(-1)} onNext={() => shiftMonth(1)} />
          </div>
        </>
      )}
    </div>
  );
}

/* ============================== Manager: employee roster ============================== */

function SelfStatusBar() {
  const { user } = useAuth();
  const [todayRow, setTodayRow] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function load() {
    try {
      const list = await fetchAllPages("/api/attendance/attendance/", { page_size: 50 });
      const today = todayStr();
      setTodayRow(list.find((r) => r && r.employee_id === user?.id && r.date === today) || null);
    } catch {
      // best-effort
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id]);

  const isCheckedIn = Boolean(todayRow?.check_in);
  const isCheckedOut = Boolean(todayRow?.check_out);

  async function checkIn() {
    setBusy(true);
    setError("");
    try {
      await api.post("/api/attendance/attendance/check_in/");
      load();
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't check in.");
    } finally {
      setBusy(false);
    }
  }

  async function checkOut() {
    setBusy(true);
    setError("");
    try {
      await api.post("/api/attendance/attendance/check_out/");
      load();
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't check out.");
    } finally {
      setBusy(false);
    }
  }

  if (loading) return null;

  return (
    <div className="flex items-center gap-2.5 flex-wrap">
      <span
        className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-bold border ${
          isCheckedIn ? "bg-mint/10 border-mint/30 text-mint" : "bg-panel2 border-line text-muted"
        }`}
      >
        <span className={`w-2 h-2 rounded-full ${isCheckedIn ? "bg-mint" : "bg-muted"}`}></span>
        {isCheckedOut ? "You're checked out" : isCheckedIn ? "You're checked in" : "You're not checked in"}
      </span>
      {!isCheckedOut && (
        <Button variant={isCheckedIn ? "primary" : "ghost"} onClick={isCheckedIn ? checkOut : checkIn} disabled={busy}>
          <i className={`fa-solid ${isCheckedIn ? "fa-right-from-bracket" : "fa-right-to-bracket"}`}></i>
          {isCheckedIn ? "Check out" : "Check in"}
        </Button>
      )}
      {error && <span className="text-xs text-rose">{error}</span>}
    </div>
  );
}

const RANGES = [
  { key: "1", label: "Today" },
  { key: "2", label: "2 days" },
  { key: "3", label: "3 days" },
  { key: "7", label: "1 week" },
  { key: "15", label: "15 days" },
  { key: "month", label: "Month" },
  { key: "custom", label: "Custom" },
];

function dateStrOf(date) {
  return isoDate(date.getFullYear(), date.getMonth() + 1, date.getDate());
}

function longDate(dateStr) {
  return new Date(`${dateStr}T00:00:00`).toLocaleDateString("en-GB", {
    weekday: "short", day: "numeric", month: "short", year: "numeric",
  });
}

function EmployeeFilters({ departments, department, onDepartment, search, onSearch }) {
  return (
    <div className="flex items-center gap-2 flex-wrap">
      {departments.length > 0 && (
        <select
          aria-label="Department"
          value={department}
          onChange={(e) => onDepartment(e.target.value)}
          className="bg-panel2 border border-line rounded-lg px-2.5 py-1.5 text-sm text-ink outline-none focus:border-signal"
        >
          <option value="ALL">All departments</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>{d.name}</option>
          ))}
        </select>
      )}
      <div className="relative">
        <i className="fa-solid fa-magnifying-glass absolute left-3 top-1/2 -translate-y-1/2 text-muted text-xs"></i>
        <input
          placeholder="Search employee…"
          value={search}
          onChange={(e) => onSearch(e.target.value)}
          className="bg-panel2 border border-line rounded-lg pl-8 pr-3 py-1.5 text-sm text-ink outline-none focus:border-signal w-56"
        />
      </div>
    </div>
  );
}

// Everyone's attendance for the chosen days; the CSV holds exactly the same records.
function AttendanceRecords({ departments }) {
  const today = todayStr();
  const [range, setRange] = useState("1");
  const [month, setMonth] = useState(() => ({ year: new Date().getFullYear(), month: new Date().getMonth() + 1 }));
  const [custom, setCustom] = useState({ from: today, to: today });
  const [department, setDepartment] = useState("ALL");
  const [search, setSearch] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [missingOnly, setMissingOnly] = useState(false);
  const [csvBusy, setCsvBusy] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => setAppliedSearch(search.trim()), 300);
    return () => clearTimeout(timer);
  }, [search]);

  let from;
  let to = today;
  if (range === "month") {
    from = isoDate(month.year, month.month, 1);
    to = dateStrOf(new Date(month.year, month.month, 0));
  } else if (range === "custom") {
    [from, to] = [custom.from || today, custom.to || today].sort();
  } else {
    const start = new Date();
    start.setDate(start.getDate() - (Number(range) - 1));
    from = dateStrOf(start);
  }

  const query = new URLSearchParams({ date_from: from, date_to: to, missing: missingOnly ? "only" : "include" });
  if (department !== "ALL") query.set("department", department);
  if (appliedSearch) query.set("search", appliedSearch);
  const {
    items, page, count, hasNext, hasPrevious, loading, error, setError, goToPage,
  } = usePaginatedList(`/api/attendance/attendance/?${query}`, "Couldn't load the attendance.");

  async function downloadCsv() {
    setCsvBusy(true);
    setError("");
    try {
      const { data } = await api.get(`/api/attendance/attendance/export_csv/?${query}`, { responseType: "blob" });
      const url = window.URL.createObjectURL(new Blob([data], { type: "text/csv" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = from === to ? `attendance_${from}.csv` : `attendance_${from}_to_${to}.csv`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch {
      setError("Couldn't download the attendance CSV.");
    } finally {
      setCsvBusy(false);
    }
  }

  return (
    <Card className="p-5">
      <div className="flex items-start justify-between gap-3 flex-wrap">
        <div>
          <h3 className="font-display text-base font-bold text-ink">Attendance records</h3>
          <p className="text-xs text-muted mt-1">
            {from === to ? longDate(from) : `${longDate(from)} to ${longDate(to)}`}
            {!loading && ` · ${count} ${count === 1 ? "record" : "records"}`}
          </p>
        </div>
        <Button onClick={downloadCsv} disabled={csvBusy || loading || count === 0}>
          <i className="fa-solid fa-file-arrow-down"></i> {csvBusy ? "Preparing…" : "Export sheet"}
        </Button>
      </div>

      <div className="flex items-center justify-between gap-3 flex-wrap my-4">
        <div className="flex items-center gap-2 flex-wrap">
          {RANGES.map((r) => (
            <button
              key={r.key}
              onClick={() => setRange(r.key)}
              className={`attendance-filter ${range === r.key ? "active" : ""}`}
            >
              {r.label}
            </button>
          ))}
          {range === "month" && (
            <MonthYearPicker year={month.year} month={month.month} onChange={(y, m) => setMonth({ year: y, month: m })} />
          )}
          {range === "custom" && ["from", "to"].map((key) => (
            <label key={key} className="flex items-center gap-1.5 text-xs text-muted">
              {key === "from" ? "From" : "To"}
              <input
                type="date" max={today} value={custom[key]}
                onChange={(e) => setCustom({ ...custom, [key]: e.target.value })}
                className="bg-panel2 border border-line rounded-lg px-2.5 py-1.5 text-sm text-ink outline-none focus:border-signal"
              />
            </label>
          ))}
        </div>
        <label className="flex items-center gap-2 text-xs text-ink cursor-pointer">
          <input type="checkbox" className="accent-signal" checked={missingOnly} onChange={(e) => setMissingOnly(e.target.checked)} />
          Only people who did not mark attendance
        </label>
        <EmployeeFilters
          departments={departments}
          department={department} onDepartment={setDepartment}
          search={search} onSearch={setSearch}
        />
      </div>

      <ErrorBanner message={error} />

      {loading ? (
        <Loading />
      ) : items.length === 0 ? (
        <EmptyState icon="fa-solid fa-calendar" title="No attendance for these days" hint="Choose other days, or change the filters." />
      ) : (
        <>
          <div className="overflow-x-auto -mx-1">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line text-left text-[11px] uppercase tracking-wide text-muted">
                  {["Date", "Employee", "Department", "Check in", "Check out", "Hours", "Status"].map((title) => (
                    <th key={title} className="px-1 py-2 font-medium">{title}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr key={`${r.employee_id}-${r.date}`} className="border-b border-line last:border-0">
                    <td className="px-1 py-2.5 text-muted whitespace-nowrap">{longDate(r.date)}</td>
                    <td className="px-1 py-2.5 text-ink font-medium whitespace-nowrap">{r.employee_display_name}</td>
                    <td className="px-1 py-2.5 text-muted whitespace-nowrap">{r.department_name || "—"}</td>
                    <td className="px-1 py-2.5 text-muted font-mono whitespace-nowrap">{formatTime(r.check_in)}</td>
                    <td className="px-1 py-2.5 text-muted font-mono whitespace-nowrap">{formatTime(r.check_out)}</td>
                    <td className="px-1 py-2.5 text-muted font-mono whitespace-nowrap">{r.hours_worked || "—"}</td>
                    <td className="px-1 py-2.5 whitespace-nowrap"><StatusPill status={r.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} count={count} hasNext={hasNext} hasPrevious={hasPrevious} onPageChange={goToPage} />
        </>
      )}
    </Card>
  );
}

function ManagerAttendanceRoster({ onSelectEmployee }) {
  const { canSeeAllEmployees, isBusinessHead } = useAuth();
  const canFilterDepartments = canSeeAllEmployees || isBusinessHead;
  const [employees, setEmployees] = useState([]);
  const [designations, setDesignations] = useState({});
  const [departments, setDepartments] = useState([]);
  const [attendance, setAttendance] = useState([]);
  const [missingToday, setMissingToday] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [deptFilter, setDeptFilter] = useState("ALL");

  async function load() {
    setLoading(true);
    setError("");
    try {
      const now = todayStr();
      const [emps, profiles, atts, missing] = await Promise.all([
        fetchAllPages("/api/auth/employees/"),
        fetchAllPages("/api/employees/profiles/"),
        fetchAllPages("/api/attendance/attendance/"),
        api.get("/api/attendance/attendance/", { params: { date_from: now, date_to: now, missing: "only", page_size: 1 } }),
      ]);
      setMissingToday(missing.data.count);
      setEmployees(emps);
      const map = {};
      profiles.forEach((p) => { if (p.designation) map[p.user_id] = p.designation; });
      setDesignations(map);
      setAttendance(atts);
      if (canFilterDepartments) {
        const depts = await fetchAllPages("/api/auth/departments/");
        // A business head only needs the departments they can actually see.
        setDepartments(canSeeAllEmployees ? depts : depts.filter((d) => emps.some((e) => e.department === d.id)));
      }
    } catch {
      setError("Couldn't load the employee roster.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const today = todayStr();
  const monthPrefix = today.slice(0, 7);
  const todayAttendance = useMemo(() => attendance.filter((a) => a.date === today), [attendance, today]);
  const monthAttendance = useMemo(() => attendance.filter((a) => a.date?.startsWith(monthPrefix)), [attendance, monthPrefix]);

  const statusCounts = useMemo(() => {
    const counts = { PRESENT: 0, LATE: 0, HALF_DAY: 0, SHORT_LEAVE: 0, LEAVE: 0 };
    todayAttendance.forEach((a) => { if (counts[a.status] !== undefined) counts[a.status] += 1; });
    return counts;
  }, [todayAttendance]);

  const avgHoursLabel = useMemo(() => {
    const withHours = monthAttendance.filter((a) => a.check_in && a.check_out);
    if (!withHours.length) return "—";
    const avgMinutes = Math.round(
      withHours.reduce((sum, a) => sum + (new Date(a.check_out) - new Date(a.check_in)) / 60000, 0) / withHours.length
    );
    return `${Math.floor(avgMinutes / 60)}h ${pad2(avgMinutes % 60)}m`;
  }, [monthAttendance]);

  const totalEmployees = employees.length;
  const pct = (n) => (totalEmployees > 0 ? Math.round((n / totalEmployees) * 100) : 0);

  const filteredEmployees = useMemo(() => {
    const q = search.trim().toLowerCase();
    return employees.filter((e) => {
      if (deptFilter !== "ALL" && String(e.department) !== String(deptFilter)) return false;
      if (q && !employeeName(e).toLowerCase().includes(q) && !e.username.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [employees, search, deptFilter]);

  if (loading) return <Loading />;

  return (
    <div className="space-y-6">
      <SelfStatusBar />

      <ErrorBanner message={error} />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatTile icon="fa-solid fa-users" label="Total employees" value={totalEmployees} hint="All active employees" />
        <StatTile icon="fa-solid fa-circle-check" label="Present today" value={statusCounts.PRESENT} hint={`${pct(statusCounts.PRESENT)}% of total`} />
        <StatTile icon="fa-solid fa-clock" label="Late today" value={statusCounts.LATE} hint={`${pct(statusCounts.LATE)}% of total`} />
        <StatTile icon="fa-solid fa-mug-hot" label="Half day" value={statusCounts.HALF_DAY} hint={`${pct(statusCounts.HALF_DAY)}% of total`} />
        <StatTile icon="fa-solid fa-person-walking-arrow-right" label="Short today" value={statusCounts.SHORT_LEAVE} hint={`${pct(statusCounts.SHORT_LEAVE)}% of total`} />
        <StatTile icon="fa-solid fa-umbrella-beach" label="On leave today" value={statusCounts.LEAVE} hint={`${pct(statusCounts.LEAVE)}% of total`} />
        <StatTile icon="fa-solid fa-calendar-xmark" label="Not checked in today" value={missingToday} hint={`${pct(missingToday)}% of total`} />
        <StatTile icon="fa-solid fa-hourglass-half" label="Avg. work hours" value={avgHoursLabel} hint="This month average" />
      </div>

      <AttendanceRecords departments={canFilterDepartments ? departments : []} />

      <Card className="p-5">
        <div className="flex items-center justify-between mb-4 gap-3 flex-wrap">
          <h3 className="font-display text-base font-bold text-ink">Employees</h3>
          <EmployeeFilters
            departments={canFilterDepartments ? departments : []}
            department={deptFilter} onDepartment={setDeptFilter}
            search={search} onSearch={setSearch}
          />
        </div>

        {filteredEmployees.length === 0 ? (
          <EmptyState icon="fa-solid fa-users" title="No employees found" hint="Try a different search term." />
        ) : (
          <div className="overflow-x-auto -mx-1">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line text-left text-[11px] uppercase tracking-wide text-muted">
                  <th className="px-1 py-2 font-medium w-10">#</th>
                  <th className="px-1 py-2 font-medium">Employee Name</th>
                  <th className="px-1 py-2 font-medium">Position</th>
                </tr>
              </thead>
              <tbody>
                {filteredEmployees.map((emp, i) => (
                  <tr
                    key={emp.id}
                    onClick={() => onSelectEmployee(emp)}
                    className="border-b border-line last:border-0 hover:bg-panel2/60 transition-colors cursor-pointer"
                  >
                    <td className="px-1 py-3 text-muted">{i + 1}</td>
                    <td className="px-1 py-3 text-ink">
                      <div className="flex items-center gap-2.5">
                        <Avatar name={employeeName(emp)} />
                        {employeeName(emp)}
                      </div>
                    </td>
                    <td className="px-1 py-3 text-muted">{designations[emp.id] || ROLE_LABELS[emp.role] || emp.role}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

/* ============================== Page ============================== */

export default function Attendance() {
  const { user, canSeeOtherEmployees } = useAuth();
  const [selectedEmployee, setSelectedEmployee] = useState(null);
  const [showMine, setShowMine] = useState(false);

  return (
    <div>
      <style>{ATTENDANCE_STYLES}</style>
      <PageHeader eyebrow="Presence" title="Attendance" icon="fa-solid fa-user-clock" />
      {canSeeOtherEmployees && !selectedEmployee && (
        <div className="flex gap-2 mb-5">
          <button onClick={() => setShowMine(false)} className={`attendance-filter ${showMine ? "" : "active"}`}>Everyone</button>
          <button onClick={() => setShowMine(true)} className={`attendance-filter ${showMine ? "active" : ""}`}>My attendance</button>
        </div>
      )}
      {!canSeeOtherEmployees || showMine ? (
        <MyAttendancePanel user={user} />
      ) : selectedEmployee ? (
        <EmployeeAttendanceDetail employee={selectedEmployee} onBack={() => setSelectedEmployee(null)} />
      ) : (
        <ManagerAttendanceRoster onSelectEmployee={setSelectedEmployee} />
      )}
    </div>
  );
}
