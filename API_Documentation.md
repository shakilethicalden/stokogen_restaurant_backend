# API Documentation

## Staff API

`/api/staff/` supports GET (paginated list) and POST. `/api/staff/<uuid>/`
supports GET, PUT, PATCH, and DELETE. Authenticate using the existing JWT bearer token.

Business admins manage staff within their owned business. Users with the MANAGER
role manage staff only in branches whose `branch_manager` points to their user.
Super admins have read-only access. Other users have no access.

Example POST body:

```json
{
  "full_name": "Jane Doe",
  "branch_id": "<branch UUID>",
  "email": "jane@example.com",
  "phone": "01700000000",
  "join_date": "2026-10-11",
  "role": "WAITER",
  "status": "active"
}
```

`full_name`, `email`, and `join_date` are required for creation. Business admins
may omit or clear `branch_id`; managers must supply an assigned branch. The server
derives the business and prevents transfers between businesses. Email must be
unique within the business, ignoring case. Creation respects the plan's
`employees` limit. Roles and statuses use the StaffModel choices.

`id`, `business_id`, `user_id`, and timestamps are read-only. Staff records do not
create login accounts or change authentication roles.

List filters: `business_id`, `branch_id`, `role`, `status`, `search`, and `ordering`.
Search matches name, email, phone, or branch name. Ordering supports full_name,
join_date, role, status, created_at, and updated_at (prefix `-` for descending).

This repository ignores migrations. Before deployment, generate and apply them:

```sh
python manage.py makemigrations users_auth branches employee_management
python manage.py migrate
```
