// Task report generation (PDF via print dialog, CSV via download).

export const REPORT_PERIODS = {
  daily: { label: "Daily (Today)", file: "daily" },
  weekly: { label: "Weekly (last 7 days)", file: "weekly" },
  monthly: { label: "Monthly (last month)", file: "monthly" },
};

const STATUS_LABELS = { PENDING: "Pending", IN_PROGRESS: "In Progress", COMPLETED: "Completed" };
const PRIORITY_LABELS = { HIGH: "High", MEDIUM: "Medium", LOW: "Low" };

function pad(n) {
  return String(n).padStart(2, "0");
}

function localDate(d) {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function isoToLocalDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? "" : localDate(d);
}

function fmtDateTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  });
}

function duration(startIso, endIso) {
  if (!startIso) return "N/A";
  const start = new Date(startIso).getTime();
  const end = endIso ? new Date(endIso).getTime() : Date.now();
  if (isNaN(start) || isNaN(end) || end < start) return "< 1m";
  const mins = Math.floor((end - start) / 60000);
  const d = Math.floor(mins / 1440);
  const h = Math.floor((mins % 1440) / 60);
  const m = mins % 60;
  if (d > 0) return `${d}d ${h}h ${m}m`;
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

function taskDuration(t) {
  if (t.status === "COMPLETED") return duration(t.started_at || t.created_at, t.completed_at);
  if (t.status === "IN_PROGRESS") return `${duration(t.started_at || t.created_at, null)} (active)`;
  return "—";
}

function escapeHtml(v) {
  return String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function csvCell(v) {
  const s = String(v ?? "");
  // Neutralise spreadsheet formula injection, then quote.
  const safe = /^[=+\-@\t\r]/.test(s) ? `'${s}` : s;
  return `"${safe.replace(/"/g, '""')}"`;
}

export function getPeriodRange(period) {
  const end = new Date();
  const start = new Date(end);
  if (period === "weekly") start.setDate(end.getDate() - 6);
  else if (period === "monthly") start.setDate(end.getDate() - 29);
  return { startStr: localDate(start), endStr: localDate(end) };
}

// A task belongs to a period if it was created, due, started or completed inside it.
export function selectReportTasks(tasks, period) {
  const { startStr, endStr } = getPeriodRange(period);
  const inRange = (s) => Boolean(s) && s >= startStr && s <= endStr;
  return tasks
    .filter(
      (t) =>
        inRange(isoToLocalDate(t.created_at)) ||
        inRange(t.due_date) ||
        inRange(isoToLocalDate(t.started_at)) ||
        inRange(isoToLocalDate(t.completed_at))
    )
    .sort(
      (a, b) =>
        (a.assigned_to_username || "").localeCompare(b.assigned_to_username || "") ||
        (a.created_at || "").localeCompare(b.created_at || "")
    );
}

function summarize(tasks) {
  const today = localDate(new Date());
  const completed = tasks.filter((t) => t.status === "COMPLETED").length;
  const inProgress = tasks.filter((t) => t.status === "IN_PROGRESS").length;
  const pending = tasks.filter((t) => t.status === "PENDING").length;
  const overdue = tasks.filter((t) => t.status !== "COMPLETED" && t.due_date && t.due_date < today).length;
  const rate = tasks.length ? Math.round((completed / tasks.length) * 100) : 0;
  return { total: tasks.length, completed, inProgress, pending, overdue, rate };
}

export function downloadTaskCsv({ tasks, period, scopeLabel }) {
  const { startStr, endStr } = getPeriodRange(period);
  const rows = selectReportTasks(tasks, period);
  const header = [
    "Task ID",
    "Employee",
    "Title",
    "Description",
    "Priority",
    "Status",
    "Progress %",
    "Assigned By",
    "Created At",
    "Due Date",
    "Started At",
    "Completed At",
    "Duration",
  ];
  const lines = [header.map(csvCell).join(",")];
  rows.forEach((t) => {
    lines.push(
      [
        t.id,
        t.assigned_to_username,
        t.title,
        t.description || "",
        PRIORITY_LABELS[t.priority] || t.priority,
        STATUS_LABELS[t.status] || t.status,
        t.progress_percent ?? "",
        t.created_by_username || "",
        t.created_at ? fmtDateTime(t.created_at) : "",
        t.due_date || "",
        t.started_at ? fmtDateTime(t.started_at) : "",
        t.completed_at ? fmtDateTime(t.completed_at) : "",
        taskDuration(t) === "—" ? "" : taskDuration(t),
      ]
        .map(csvCell)
        .join(",")
    );
  });

  // BOM so Excel reads UTF-8 correctly.
  const blob = new Blob(["﻿" + lines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `task-report-${REPORT_PERIODS[period].file}-${scopeLabel}-${startStr}_to_${endStr}.csv`
    .replace(/[^\w.\-]+/g, "_");
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
  return rows.length;
}

function taskRow(t, showEmployee) {
  const status = STATUS_LABELS[t.status] || t.status;
  return `
    <tr>
      <td class="title">
        <strong>${escapeHtml(t.title)}</strong>
        ${t.description ? `<div class="desc">${escapeHtml(t.description)}</div>` : ""}
      </td>
      ${showEmployee ? `<td>${escapeHtml(t.assigned_to_username)}</td>` : ""}
      <td><span class="pill p-${escapeHtml(t.priority)}">${escapeHtml(PRIORITY_LABELS[t.priority] || t.priority)}</span></td>
      <td><span class="pill s-${escapeHtml(t.status)}">${escapeHtml(status)}</span></td>
      <td>${escapeHtml(fmtDateTime(t.created_at))}</td>
      <td>${escapeHtml(t.due_date || "—")}</td>
      <td>${escapeHtml(t.completed_at ? fmtDateTime(t.completed_at) : "—")}</td>
      <td>${escapeHtml(taskDuration(t))}</td>
    </tr>`;
}

function summaryBlock(s) {
  return `
    <div class="summary">
      <div><strong>${s.total}</strong>Total</div>
      <div><strong>${s.completed}</strong>Completed</div>
      <div><strong>${s.inProgress}</strong>In progress</div>
      <div><strong>${s.pending}</strong>Pending</div>
      <div><strong>${s.overdue}</strong>Overdue</div>
      <div><strong>${s.rate}%</strong>Completion</div>
    </div>`;
}

export function printTaskReport({ tasks, period, scopeLabel, allEmployees }) {
  const win = window.open("", "_blank", "width=900,height=900");
  if (!win) return false;

  const { startStr, endStr } = getPeriodRange(period);
  const rows = selectReportTasks(tasks, period);
  const periodTitle = { daily: "Daily", weekly: "Weekly", monthly: "Monthly" }[period];
  const periodText = startStr === endStr ? startStr : `${startStr} to ${endStr}`;

  const head = (showEmployee) =>
    `<thead><tr><th>Task</th>${showEmployee ? "<th>Employee</th>" : ""}<th>Priority</th><th>Status</th><th>Created</th><th>Due</th><th>Completed</th><th>Duration</th></tr></thead>`;
  const empty = (cols) =>
    `<tr><td colspan="${cols}" class="empty">No tasks in this period.</td></tr>`;

  let body;
  if (allEmployees) {
    const groups = new Map();
    rows.forEach((t) => {
      const k = t.assigned_to_username || "Unassigned";
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(t);
    });
    body = groups.size
      ? [...groups.entries()]
          .map(
            ([name, list]) => `
        <section class="emp">
          <h2>${escapeHtml(name)} <span>${list.length} task${list.length === 1 ? "" : "s"}</span></h2>
          ${summaryBlock(summarize(list))}
          <table>${head(false)}<tbody>${list.map((t) => taskRow(t, false)).join("")}</tbody></table>
        </section>`
          )
          .join("")
      : `<table>${head(true)}<tbody>${empty(8)}</tbody></table>`;
  } else {
    body = `<table>${head(false)}<tbody>${rows.length ? rows.map((t) => taskRow(t, false)).join("") : empty(7)}</tbody></table>`;
  }

  win.document.write(`<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<title>${periodTitle} Task Report — ${escapeHtml(scopeLabel)}</title>
<style>
  @page { size: A4 landscape; margin: 14mm; }
  * { box-sizing: border-box; }
  body { font-family: 'Inter', Arial, sans-serif; color: #1F2430; margin: 0; padding: 24px; }
  .brand { display: flex; align-items: center; justify-content: space-between; border-bottom: 3px solid #1C73C9; padding-bottom: 12px; margin-bottom: 16px; }
  h1 { font-size: 22px; margin: 0; color: #071B2E; }
  .tag { font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: #1C73C9; font-weight: 700; }
  .meta { display: flex; gap: 40px; margin-bottom: 4px; }
  .meta .k { color: #8A93A6; font-size: 11px; text-transform: uppercase; letter-spacing: .05em; }
  .meta .v { font-size: 14px; font-weight: 600; margin-top: 2px; }
  .summary { display: flex; gap: 12px; margin: 14px 0 6px; }
  .summary div { flex: 1; background: #F5F7FB; border: 1px solid #E7EAF1; border-radius: 8px; padding: 8px 12px; font-size: 11px; color: #8A93A6; }
  .summary strong { display: block; font-size: 18px; color: #071B2E; }
  .emp { margin-top: 22px; break-inside: avoid-page; }
  .emp h2 { font-size: 15px; color: #071B2E; margin: 0; padding-top: 6px; }
  .emp h2 span { font-size: 11px; font-weight: 500; color: #8A93A6; margin-left: 8px; }
  table { width: 100%; border-collapse: collapse; margin-top: 10px; }
  th { text-align: left; font-size: 10px; text-transform: uppercase; letter-spacing: .05em; color: #5B6577; background: #F5F7FB; padding: 8px 6px; border-bottom: 2px solid #E7EAF1; }
  td { padding: 8px 6px; border-bottom: 1px solid #E7EAF1; font-size: 11px; vertical-align: top; }
  tr { break-inside: avoid; }
  td.title { width: 34%; }
  .desc { color: #5B6577; font-size: 10.5px; margin-top: 3px; line-height: 1.4; white-space: pre-wrap; }
  .pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 10px; font-weight: 700; }
  .p-HIGH { background: #FDE8E8; color: #C81E1E; } .p-MEDIUM { background: #FEF3C7; color: #92600A; } .p-LOW { background: #DCFCE7; color: #166534; }
  .s-PENDING { background: #EEF0F5; color: #5B6577; } .s-IN_PROGRESS { background: #DBEAFE; color: #1C5FB0; } .s-COMPLETED { background: #DCFCE7; color: #166534; }
  .empty { text-align: center; color: #8A93A6; padding: 24px 0; }
  .footer { margin-top: 28px; font-size: 10px; color: #8A93A6; text-align: center; border-top: 1px solid #E7EAF1; padding-top: 10px; }
  * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
</style>
</head>
<body>
  <div class="brand"><h1>Novu Labs</h1><span class="tag">${periodTitle} Task Report</span></div>
  <div class="meta">
    <div><div class="k">${allEmployees ? "Scope" : "Employee"}</div><div class="v">${escapeHtml(scopeLabel)}</div></div>
    <div><div class="k">Period</div><div class="v">${escapeHtml(periodText)}</div></div>
    <div><div class="k">Generated</div><div class="v">${escapeHtml(new Date().toLocaleString())}</div></div>
  </div>
  ${summaryBlock(summarize(rows))}
  ${body}
  <div class="footer">Generated by Novu Labs EMS · Confidential</div>
</body>
</html>`);
  win.document.close();
  win.focus();
  win.onload = () => win.print();
  return true;
}
