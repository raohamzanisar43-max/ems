# Novu Lab — Employee Management System (Backend)

Single Django REST Framework project (`novulab/`) — one process, one port
(`8080`), one database. Originally built as 9 separate microservices; those
have been consolidated into one project for simplicity and are kept (unused)
under `_archived_microservices/` in case anything needs to be recovered.

## Folder structure

```
novulab/
├── manage.py
├── config/              # project-wide settings, root urls.py, wsgi/asgi — nothing else goes here
│   ├── settings.py
│   └── urls.py
└── apps/                # every domain app lives here, one folder per feature
    ├── users/           # login/JWT, accounts, roles, departments
    ├── employees/
    ├── attendance/
    ├── leaves/
    ├── payroll/
    ├── notifications/
    ├── tasks/
    ├── reports/
    ├── chat/
    └── common/          # shared permission/queryset mixins used by more than one app
```

Each app under `apps/` follows the standard Django layout:
`models.py`, `serializers.py`, `views.py`, `urls.py`, `admin.py`, and — where
the app needs one — `permissions.py`. If you're looking for where a feature
lives, it's always `apps/<feature>/`.

## Apps

| App              | Responsibility |
|------------------|-----------------|
| users            | Login (JWT), employee account creation + email credentials, roles, departments |
| employees        | Extended employee profile (designation, skills, joining date) |
| attendance       | Check-in/out, daily attendance, department-scoped |
| leaves           | Leave requests/approvals |
| payroll          | Payslips — **Finance/HR only** see all; everyone else sees only their own |
| notifications    | In-app notifications |
| tasks            | Tasks: pending/started/completed, assigned per employee, department-scoped |
| reports          | Daily report submission + Team Lead/CEO review |
| chat             | Task-linked conversations between employee and team lead/CEO |

## Roles (`users.models.User.Role`)

- **CEO** — sees all departments' work/attendance/reports (read access everywhere)
- **CTO** — sees + manages only the Development department (code `DEV`): employees, tasks, attendance, leaves, reports; own chats only. Employee accounts are read-only
- **HR** — same visibility as CEO + creates employee accounts (emails username/password), can delete employees
- **COO** — full access to everything, like Admin, including payroll, employee accounts, settings and manual attendance; only cannot delete Admin and CEO accounts. Operation managers report to the COO
- **OPERATION_MANAGER** — sees every department's employees, tasks, attendance, leaves, reports, and chats, and assigns and manages everyone's tasks. Everything else is view-only: can change only their own records, and has no payroll access. Reports to the COO. As the line manager of Information Security and Project Manager, approves their leaves and reviews their daily reports
- **BUSINESS_HEAD** — sees + manages only the Sales and Marketing departments (codes `SALES`, `MARKETING`): employees, tasks, attendance, leaves, reports; own chats only. Employee accounts are read-only, and there is no payroll access
- **TEAM_LEAD** — sees + manages only their own department's employees, tasks, attendance, reports
- **INFORMATION_SECURITY**, **PROJECT_MANAGER** — Development staff with the same access as EMPLOYEE. Their department is always Development and their reporting manager always an Operation Manager
- **FINANCE** — payroll access alongside HR
- Anyone can be given more by HR, Admin or COO — see "Giving extra access" below
- **EMPLOYEE** — sees only their own attendance, tasks, reports, and payslip; submits daily reports; chats with their team lead/CEO about a task

## How permission scoping works

Every viewset filters its queryset the same way:
```python
if user.can_see_all_departments:      # CEO, COO, HR, or Operation Manager
    qs = Model.objects.all()
else:
    # own records + visible departments (team lead: own, CTO: Development,
    # business head: Sales + Marketing)
    qs = own_or_department(Model.objects.all(), user, "employee_id")
```
Tasks are stricter: only Admin, COO and Operation Manager see everyone's
(`can_see_all_work` in `apps/common/permissions.py`).

### Giving extra access

HR, Admin and COO can give one person any of five permissions on the
Permissions page (`User.extra_permissions`), or the same set to several people
through a custom role. Each covers the whole company and is checked with
`User.has_grant`:

- `can_see_all_departments` — everyone's details, attendance, leaves, reports and tasks, view only; not chats or payslips
- `can_manage_employees` — see everyone and their attendance, edit details, add plain employees; not delete accounts or change roles, permissions or login emails
- `can_manage_payroll` — everyone's payslips
- `can_review_leaves_reports` — everyone's leaves (except their own) and reports
- `can_manage_tasks_all` — everyone's tasks

`can_manage_employees` and the other properties on `User` are also true for
people who manage only certain departments; use `user.manages_all(...)` where
company-wide access is meant.

Leaves go to the employee's line manager (their reporting manager, or the
department's team leads if none is set) and to HR, and both have to
approve (`LeaveAccess` and `waiting_for` in `apps/leaves/views.py`); one rejection
rejects it. An employee without a line manager only needs HR. Until both have
approved, the leave stays Pending, does not count as taken and does not show in
attendance; everyone sees who has approved and who has not (`approvals`). Everyone gets one paid day of
casual leave per calendar month and 10 annual, 12 sick and 10 study days per calendar
year, with no carry-over; further days and all other leave types are unpaid.
Casual leave is one day at a time, once a month. Saturdays and Sundays never
count, and one annual leave request can cover at most 10 working days. Short leave is separate: 3 a month, at least 30 minutes
each, applied for before it starts, never counted as a leave day
(`apps/leaves/paid.py`).

Office hours are Monday to Friday, 9:30 to 17:30, and arrivals after 10:30 are Late,
or Present once they check out after a full 8 hours
(`apps/attendance/shift.py`). An approved leave shows in attendance as Leave, an
approved short leave as Short instead of Late or Absent
(`apps/attendance/leave_days.py`). People without a record are not stored:
`?missing=include` or `only` on the attendance list and CSV adds them as Absent, or
Not checked in for today (`apps/attendance/missing.py`). A past day on which
nobody checked in counts as a holiday.

Payroll is another exception: **even CEO/Team Lead cannot see others' pay** —
only Finance, HR, Admin/COO, and the employee themself.

## Employee onboarding flow

1. HR/Admin (only — CEO/CTO/Team Lead cannot create accounts) calls
   `POST /api/auth/employees/` with username, email, department, role, and a
   password they set themselves.
2. The account is created and `send_credentials_email()` emails the employee
   their username + password.
3. Employee logs in via `POST /api/auth/token/` → gets a JWT with `role` and
   `department_id` baked in → uses that JWT against every endpoint.

## Getting started

```bash
cd novulab
pip install -r requirements.txt
cp .env.example .env      # then set a real SECRET_KEY
python manage.py migrate
python manage.py runserver 8080
```

Or from `backend/`, just run `run-all.ps1` (see `stop-all.ps1` to stop).

## Important before running

- Fill real SMTP credentials in `novulab/.env` (`EMAIL_HOST_USER`,
  `EMAIL_HOST_PASSWORD`) so onboarding/reset emails actually send — until then,
  emails print to the console/log instead (see `EMAIL_BACKEND` logic in `settings.py`).

## Office network

Only check-in and check-out can be limited to the office internet; the rest of
EMS works from anywhere. HR/Admin turn it on under Settings, "Office network",
with the office's public IP (`apps/attendance/office_network.py`). The server must
sit behind exactly one proxy that appends to `X-Forwarded-For`, as
`deploy/nginx-ems.conf` does.

## Monthly report

HR, Admin and COO have a Monthly Report page: per employee, the month's present, late,
absent, leave, short and half days, on which dates they were late or absent, and every
leave request, with search by name and a CSV. It reads
`/api/attendance/attendance/monthly_report/?month=YYYY-MM`
(`apps/attendance/monthly_report.py`).

## Attendance alerts

`python manage.py send_attendance_alerts` runs every minute (the `scheduler`
service in `docker-compose.prod.yml`) and is safe to repeat:

- **11:00** — everyone who has not checked in. Skips Saturdays, Sundays, approved leave,
  and Admin/CEO/COO/CTO.
- **17:45 to 20:00, every 15 minutes** — everyone still checked in.
- **8 hours after check-in, but not before 17:30** — one EMS notification to that
  employee only: their hours are complete, please check out.
- **From 17:30, every 15 minutes until they check out or the day ends** — an email
  and a WhatsApp message to each employee still checked in, at the address and
  phone number in their account.

HR gets the names each time by EMS notification, email (every active HR account
with an address) and WhatsApp. The employee and their reporting
manager (or the department's team leads, if none is set) get one EMS
notification a day for each kind. Email needs the `EMAIL_*` variables; WhatsApp needs a
Meta WhatsApp Business account, whose details HR/Admin enter on the Settings
page (the `WHATSAPP_*` and `HR_WHATSAPP_NUMBERS` variables from `.env.example`
fill in whatever is left blank there).
