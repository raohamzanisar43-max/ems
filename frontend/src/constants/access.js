// Every role HR/Admin can give; ADMIN accounts are not created from the app.
export const ROLES = [
  "EMPLOYEE", "TEAM_LEAD", "FINANCE", "HR", "OPERATION_MANAGER", "BUSINESS_HEAD",
  "INFORMATION_SECURITY", "PROJECT_MANAGER", "CEO", "COO", "CTO",
];

export const roleLabel = (role) => (role || "").replaceAll("_", " ");

export const personName = (p) => `${p.first_name || ""} ${p.last_name || ""}`.trim() || p.username;

// Same keys as GRANTABLE_PERMISSIONS in apps/users/models.py.
export const PERMISSIONS = [
  { key: "can_see_all_departments", label: "See all departments", hint: "Everyone's details, attendance, leaves, reports and tasks. View only." },
  { key: "can_manage_employees", label: "Manage employees", hint: "Add employees and edit anyone's details. See everyone's attendance." },
  { key: "can_manage_payroll", label: "Manage payroll", hint: "See everyone's payslips and create new ones." },
  { key: "can_review_leaves_reports", label: "Review leaves & reports", hint: "Approve or reject anyone's leave except their own, and review all reports." },
  { key: "can_manage_tasks_all", label: "Manage all tasks", hint: "See everyone's tasks, and assign or change them." },
];

// What a role already does for the whole company, so there is nothing to add.
const ALL = PERMISSIONS.map((p) => p.key);
const COVERED_BY_ROLE = {
  ADMIN: ALL,
  COO: ALL,
  HR: ALL.filter((key) => key !== "can_manage_tasks_all"),
  CEO: ["can_see_all_departments", "can_manage_employees"],
  OPERATION_MANAGER: ["can_see_all_departments", "can_manage_tasks_all"],
  FINANCE: ["can_manage_payroll"],
};

export const coveredByRole = (role) => COVERED_BY_ROLE[role] || [];
