# API Documentation

## Staff API

`/api/staff/` supports GET (paginated list) and POST. `/api/staff/<uuid>/`
supports GET, PUT, PATCH, and DELETE. Authenticate using the existing JWT bearer token.

Business admins manage staff within their owned business. Users with the MANAGER
role manage staff only in branches whose `branch_manager` points to their linked,
active staff record with the MANAGER role.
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

## Branch manager assignment

`branch_manager` now references `StaffModel`, not `User`. On POST `/api/branches/`
or PUT/PATCH `/api/branches/<uuid>/`, supply a **staff UUID** as `branch_manager_id`:

```json
{
  "branch_manager_id": "<staff UUID>"
}
```

Only business admins can assign managers. The selected staff member must belong
to their business, have role `MANAGER`, and be active. Send `null` to remove an
assignment. Responses contain the nested staff record in `branch_manager`;
`branch_manager_id` is write-only. Deleting that staff record clears the assignment.
A manager needs a linked login user with role `MANAGER` to use the staff API.

## Warehouse API

Authenticate with `Authorization: Bearer <access token>`.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/warehouses/` | List warehouses with pagination |
| POST | `/api/warehouses/` | Create a warehouse |
| GET | `/api/warehouses/<uuid>/` | Retrieve a warehouse |
| PUT | `/api/warehouses/<uuid>/` | Update a warehouse (name and branch required) |
| PATCH | `/api/warehouses/<uuid>/` | Update selected fields |
| DELETE | `/api/warehouses/<uuid>/` | Delete a warehouse |

Business admins can read and manage warehouses in their own business. Super
admins can read all warehouses but cannot create, update, or delete them.
Other authenticated roles receive an empty list and cannot write.

Example POST body:

```json
{
  "name": "Main Storage",
  "branch_id": "<branch UUID>",
  "address": "12 Market Road",
  "phone_number": "01700000000",
  "warehouse_incharge_id": "<staff UUID>",
  "map_url": "https://maps.example.com/storage",
  "is_default_sale_warehouse": true,
  "status": "active"
}
```

| Field | Rules |
| --- | --- |
| `name` | Required, nonblank, at most 255 characters |
| `branch_id` | Required branch UUID belonging to the admin's business; write-only |
| `warehouse_incharge_id` | Optional staff UUID or null; write-only |
| `address` | Optional text or null |
| `phone_number` | Optional text or null, at most 20 characters |
| `map_url` | Optional valid URL or null |
| `is_default_sale_warehouse` | Boolean, defaults to false |
| `status` | `active` (default) or `inactive` |
| `id`, `business_id`, `created_at`, `updated_at` | Read-only |
| `branch`, `warehouse_incharge` | Read-only nested branch and staff records |

The incharge must be active, have role `WAREHOUSE_INCHARGE`, and belong to the
selected branch and business. When moving a warehouse, clear or replace an
incharge who does not belong to the destination branch.

Only one warehouse per branch can have `is_default_sale_warehouse=true`.
A conflicting create or update returns 400; it does not automatically replace
the current default. Clear the existing default before selecting another.

List query parameters: `branch_id`, `business_id`, `status`,
`is_default_sale_warehouse` (`true`/`false`), `search`, `ordering`, `page`, and
`page_size` (default 10, maximum 100). Search matches warehouse name, address,
phone, branch name, or incharge name. Ordering supports `name`, `status`,
`is_default_sale_warehouse`, `created_at`, and `updated_at`; use `-` for descending.
Filters never expand access beyond the caller's business.

Create returns 201. Retrieve, update, list, and delete return 200. Success
responses use `{"success": true, "message": "...", "data": ...}`. Lists also
include `count`, `total_pages`, `current_page`, `next`, and `previous`.
Delete returns an empty `data` array.

Validation errors return 400 with field errors, for example:

```json
{
  "is_default_sale_warehouse": ["This branch already has a default sale warehouse."]
}
```

Missing/invalid authentication returns 401; unauthorized writes return 403;
missing or inaccessible records return 404.

## Database migration

The users_auth, branches, and employee_management migration history is included
with this change. Apply migrations before using these APIs:

```sh
python manage.py migrate
```

Migration `branches.0004_branch_manager_staff` converts existing user-based
manager assignments using `StaffModel.user` within the same business. Before
upgrading an existing database, ensure each assigned manager has that linked
staff record. The migration stops if one is missing instead of discarding the
assignment. Do not replace this data migration with an automatically generated
foreign-key alteration: user UUIDs and staff UUIDs are different.
