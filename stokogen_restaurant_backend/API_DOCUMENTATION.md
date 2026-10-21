# Stokogen Restaurant API

REST API for the Stokogen restaurant management frontend.

```
Base URL: https://stokogenrestuapi.mrshakil.com
```

Every request and response example below was recorded from the real API, so field names and shapes match what the server returns. IDs and timestamps differ on every server.

Interactive docs generated from the code: Swagger UI at `/api/docs/`, ReDoc at `/api/redoc/` (see [OpenAPI and Swagger](#openapi-and-swagger)).

## Contents

- [Conventions](#conventions)
- [Common Objects](#common-objects)
- [Authentication](#authentication)
- [Reference Data](#reference-data)
- [Plans](#plans)
- [Coupons](#coupons)
- [Businesses](#businesses)
- [Subscriptions](#subscriptions)
- [Branches](#branches)
- [Tables](#tables)
- [Warehouses](#warehouses)
- [Staff](#staff)
- [Shifts](#shifts)
- [Attendance](#attendance)
- [Menu](#menu)
- [Inventory](#inventory)
- [Customers and Loyalty](#customers-and-loyalty)
- [Reservations](#reservations)
- [Orders](#orders)
- [Payments](#payments)
- [Kitchen](#kitchen)
- [Reports](#reports)
- [Real-Time Updates (WebSocket)](#real-time-updates-websocket)
- [OpenAPI and Swagger](#openapi-and-swagger)

## Conventions

### Authentication

Send the access token from [Login](#login) on every request except the public ones:

```http
Authorization: Bearer <access_token>
Content-Type: application/json
```

Access tokens last 4 hours, refresh tokens 7 days. Get a new pair with [Refresh Token](#refresh-token); refresh tokens rotate, so always store the new one.

### Response format

Most endpoints wrap the result:

```json
{"success": true, "message": "Created successfully", "data": {}}
```

List endpoints are paginated:

```json
{"success": true, "message": "Data retrieved successfully", "count": 25, "total_pages": 3, "current_page": 1,
 "next": "https://…/api/orders/?page=2", "previous": null, "data": []}
```

Pagination query parameters: `page` (default 1) and `page_size` (default 10, max 100). Most lists also accept `search` and `ordering` (a field name, `-` prefix for descending).

The authentication endpoints (`/api/auth/…`) return plain objects without the wrapper, as shown in their examples.

### How examples are shortened

- Lists show one item.
- Objects that appear inside many responses (branch, business, staff, plan, coupon, menu category, menu item, ingredient, warehouse) are shown once in [Common Objects](#common-objects). Inside other responses they are shortened to `{"id": "…", "name": "…", "…": "Branch object"}`; the real response contains the full object.
- Long tokens are cut with `…`.

### Errors

| Status | When | Body |
| --- | --- | --- |
| `400` | Validation failed | Field errors: `{"email": ["A user with this email already exists."]}`, or `{"detail": "…"}` |
| `401` | Missing, invalid or expired token | `{"detail": "Authentication credentials were not provided."}` |
| `402` | The business subscription has expired or the business is suspended; only `GET` works | `{"detail": "Your subscription has expired. Data is read-only until the subscription is renewed."}` |
| `403` | Not allowed for this role, or the user must still change their temporary password | `{"detail": "You must change your temporary password before using the API."}` |
| `404` | Not found, or belongs to another business or branch | `{"detail": "No BranchModel matches the given query."}` |
| `405` | Method not allowed for this endpoint | `{"detail": "…"}` |
| `429` | Too many OTP requests | `{"detail": "Request was throttled. Expected available in 3599 seconds."}` |

### Roles

| Role | Value | Access in short |
| --- | --- | --- |
| Super admin | `SUPER_ADMIN` | Platform owner: plans, plan limits, coupons, businesses, subscriptions, trials. Read-only for restaurant data. |
| Business admin | `BUSINESS_ADMIN` | Owns one business and manages everything in all its branches. |
| Manager | `MANAGER` | Branch staff; also manages staff, shifts and attendance of the branches they manage. |
| Cashier, Waiter, Kitchen | `CASHIER`, `WAITER`, `KITCHEN` | Branch staff: orders, payments, customers, reservations, kitchen of their own branch. |
| Inventory manager, Warehouse incharge | `INVENTORY_MANAGER`, `WAREHOUSE_INCHARGE` | Branch staff with inventory roles. |

"Branch staff" below means an active staff member assigned to a branch; they only see their own branch. Staff accounts are created with [Create Staff](#create-staff).

### Dates, times, money

- Each business has a `time_zone` (IANA name, e.g. `Asia/Dhaka`); a branch can override it. Dates and times that a person picks (reservation date/time, shift times, opening hours, report dates, order and ticket numbers) are in the branch's local time. Timestamps such as `created_at` are UTC (`…Z`).
- Each business has a `currency` (ISO 4217, e.g. `BDT`). Amounts are strings with 2 decimals (`"350.00"`), quantities with 3 (`"0.150"`). Amounts are never converted between currencies.
- IDs are UUIDs.

## Common Objects

These objects appear inside many responses. Elsewhere in this document they are shortened to `{"id", "name", "…"}`.

### Business (short) object

Embedded in branches as `business`. The full business is in [Get Business](#get-business).

```json
{
  "id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
  "user_details": {
    "id": "fdc8db59-fe24-46b6-bfef-859481106696",
    "username": "owner@example.com",
    "email": "owner@example.com",
    "role": "BUSINESS_ADMIN"
  },
  "name": "Demo Restaurant",
  "contact_person": "Rahim Uddin",
  "email": "restaurant@example.com",
  "phone_number": "01700000001",
  "time_zone": "Asia/Dhaka",
  "currency": "BDT",
  "is_active": true
}
```

### Branch object

`effective_time_zone` is the branch's own `time_zone`, or the business time zone when that is empty.

```json
{
  "id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "name": "Gulshan Branch",
  "business": {"id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443", "name": "Demo Restaurant", "…": "Business object"},
  "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
  "address": "42 Food Street, Dhaka",
  "phone_number": "01700000010",
  "branch_manager": null,
  "opening_time": "00:00:00",
  "closing_time": "23:59:00",
  "vat_tax_percentage": "5.00",
  "time_zone": "",
  "effective_time_zone": "Asia/Dhaka",
  "map_url": "https://maps.example.com/gulshan",
  "status": "active",
  "created_at": "2026-10-21T22:19:45.802815Z",
  "updated_at": "2026-10-21T22:19:45.802825Z"
}
```

### Staff object

Embedded as `branch_manager`, `warehouse_incharge` and `waiter`.

```json
{
  "id": "92b1b3a2-b869-490b-8c2b-50c93555a203",
  "user_id": "8f4f4243-99f3-4e14-b723-a92c6935f7a1",
  "full_name": "Wasim Waiter",
  "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "email": "waiter@example.com",
  "phone": "01711111111",
  "join_date": "2026-10-22",
  "role": "WAITER",
  "status": "active",
  "created_at": "2026-10-21T22:19:47.087599Z",
  "updated_at": "2026-10-21T22:19:47.087609Z"
}
```

### Plan object

`limit_value: null` (and `is_unlimited: true`) means no limit.

```json
{
  "id": "3c9a9acb-4657-4468-b95d-af84849b3804",
  "name": "Business",
  "billing_cycle": "monthly",
  "description": "Business monthly plan",
  "price": "79.99",
  "plan_order_id": 2,
  "limits": [
    {
      "id": "89575110-5e17-471d-8ca1-c371ba30f034",
      "plan_name": "Business",
      "code": "branches",
      "label": "Branches",
      "limit_value": 5,
      "is_unlimited": false
    }
  ],
  "created_at": "2026-10-21T22:19:40.624732Z",
  "updated_at": "2026-10-21T22:19:40.624743Z"
}
```

### Coupon object

`applies_to_all_plans` is `true` when `plans` is empty.

```json
{
  "id": "75ecfc38-b2ab-43d8-bf5e-ee820dfd21ff",
  "code": "SAVE10",
  "description": "Ten percent off",
  "discount_type": "percentage",
  "discount_value": "10.00",
  "plans": [{"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "name": "Business", "…": "Plan object"}],
  "applies_to_all_plans": false,
  "valid_from": "2026-10-20T22:19:38.001178Z",
  "valid_until": "2026-12-20T22:19:38.001178Z",
  "usage_limit": 100,
  "used_count": 0,
  "is_active": true,
  "created_by": "f490b172-9645-4f9b-84e4-c674f951f07b",
  "created_at": "2026-10-21T22:19:40.671879Z",
  "updated_at": "2026-10-21T22:19:40.671886Z"
}
```

### Menu Category object

```json
{
  "id": "8637e0ff-0019-4d2b-89b9-ebc586de3be0",
  "branch": {"id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c", "name": "Gulshan Branch", "…": "Branch object"},
  "name": "Burgers",
  "slug": "burgers",
  "image": null,
  "description": "Beef and chicken burgers",
  "sort_order": 1,
  "is_active": true,
  "available_from": null,
  "available_to": null,
  "created_at": "2026-10-21T22:20:00.887775Z",
  "updated_at": "2026-10-21T22:20:00.887788Z"
}
```

### Menu Item object

`variants`, `addons` and `modifier_groups` only include records that are not deleted.

```json
{
  "id": "8ea57832-f55c-49bd-8037-0f04478fa085",
  "category": {"id": "8637e0ff-0019-4d2b-89b9-ebc586de3be0", "name": "Burgers", "…": "Menu Category object"},
  "name": "Classic Beef Burger",
  "slug": "classic-beef-burger",
  "description": "Beef patty, cheese, lettuce",
  "image": null,
  "preparation_time": 15,
  "sku": "BRG-CLASSIC",
  "sort_order": 1,
  "is_available": true,
  "is_active": true,
  "is_featured": true,
  "available_from": null,
  "available_to": null,
  "variants": [
    {
      "id": "f935d909-6701-4fe9-9f17-3fd7b1472a5b",
      "name": "Regular",
      "sku": "BRG-CLASSIC-R",
      "base_price": "350.00",
      "discount_price": null,
      "final_price": "350.00",
      "is_available": true,
      "is_default": true,
      "sort_order": 1,
      "created_at": "2026-10-21T22:20:00.935451Z",
      "updated_at": "2026-10-21T22:20:00.935481Z"
    }
  ],
  "addons": [
    {
      "id": "0c71bf99-efdc-4fca-95e1-9ed2e1b14ba4",
      "name": "Extra Cheese",
      "price": "40.00",
      "max_quantity": 2,
      "is_available": true,
      "sort_order": 1,
      "created_at": "2026-10-21T22:20:00.945813Z",
      "updated_at": "2026-10-21T22:20:00.945826Z"
    }
  ],
  "modifier_groups": [
    {
      "id": "45bedc85-d8b9-4760-90ff-d9bfafc52d5e",
      "name": "Spice level",
      "is_required": true,
      "min_select": 1,
      "max_select": 1,
      "sort_order": 1,
      "options": [
        {
          "id": "10c1031d-0cd2-44cd-87f1-fac90e0f225d",
          "name": "Medium",
          "extra_price": "0.00",
          "is_default": true,
          "is_available": true,
          "sort_order": 1,
          "created_at": "2026-10-21T22:20:00.957543Z",
          "updated_at": "2026-10-21T22:20:00.957573Z"
        }
      ],
      "created_at": "2026-10-21T22:20:00.950687Z",
      "updated_at": "2026-10-21T22:20:00.950700Z"
    }
  ],
  "created_at": "2026-10-21T22:20:00.924836Z",
  "updated_at": "2026-10-21T22:20:00.924849Z"
}
```

### Ingredient object

```json
{
  "id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
  "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
  "category_id": "559b048d-903f-4b22-b370-c09d2a9e3cf7",
  "unit": {
    "id": "0b2b182e-5510-460f-882a-2c0964940f19",
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "name": "Kilogram",
    "short_name": "kg",
    "status": "active",
    "created_at": "2026-10-21T22:20:01.558295Z",
    "updated_at": "2026-10-21T22:20:01.558307Z"
  },
  "unit_id": "0b2b182e-5510-460f-882a-2c0964940f19",
  "name": "Beef mince",
  "sku": "ING-BEEF",
  "cost_per_unit": "800.00",
  "reorder_level": "2.000",
  "is_perishable": true,
  "status": "active",
  "created_at": "2026-10-21T22:20:01.645994Z",
  "updated_at": "2026-10-21T22:20:01.646007Z"
}
```

### Warehouse object

```json
{
  "id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
  "name": "Gulshan Main Store",
  "branch": {"id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c", "name": "Gulshan Branch", "…": "Branch object"},
  "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
  "address": "42 Food Street, Dhaka",
  "phone_number": "01700000012",
  "warehouse_incharge": {"id": "8359f7df-2815-460a-a554-463925ab35b8", "full_name": "Shila Store", "…": "Staff object"},
  "map_url": "https://maps.example.com/store",
  "is_default_sale_warehouse": true,
  "status": "active",
  "created_at": "2026-10-21T22:20:00.677621Z",
  "updated_at": "2026-10-21T22:20:00.677635Z"
}
```

## Authentication

Login, tokens, the current user, and the password flows. New business admins and staff get a temporary password by email and must change it before using the API.

### Login

`POST /api/auth/login/` · **Who:** Public

Returns the user and a token pair. `user.must_change_password: true` means the user must run [Change Password](#change-password) first; until then every other endpoint returns `403`.

Logging in with the old shared password `12345678` also sets `must_change_password: true`.

Error `400`: `{"non_field_errors": ["Invalid email or password."]}` or `["This account is inactive."]`.

**Request:**

```json
{"email": "admin@stokogen.com", "password": "Str0ng-Pass!2026"}
```

| Field | Required | Notes |
| --- | --- | --- |
| `email` | Yes | Login email. |
| `password` | Yes |  |

**Response** `200`:

```json
{
  "message": "Login successful.",
  "user": {
    "id": "f490b172-9645-4f9b-84e4-c674f951f07b",
    "username": "admin@stokogen.com",
    "email": "admin@stokogen.com",
    "role": "SUPER_ADMIN",
    "business_id": null,
    "staff_id": null,
    "branch_id": null,
    "staff_role": null,
    "must_change_password": false,
    "subscription": null
  },
  "tokens": {"refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ…", "access": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ…"}
}
```

### Refresh Token

`POST /api/auth/token/refresh/` · **Who:** Public

Returns a new access token and a new refresh token. The old refresh token stops working.

**Request:**

```json
{"refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ…"}
```

**Response** `200`:

```json
{"access": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ…", "refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ…"}
```

### Current User

`GET /api/auth/me/` · **Who:** Any signed-in user

`subscription` is `null` for super admins. For everyone else it describes the business subscription:

| `status` | Meaning | Access |
| --- | --- | --- |
| `active` | Before `end_date` (or no end date). `days_left` counts whole days left. | Full |
| `grace` | Up to 3 days after `end_date` (paid plans only). Show a renew warning. | Full |
| `expired` | Grace over, a free trial ended, or the subscription was deactivated. | Read-only (`402` on writes) |
| `suspended` | A super admin suspended the business. | Read-only |
| `none` | No subscription yet. | Full |

`read_only: true` means `POST`, `PUT`, `PATCH` and `DELETE` return `402`, except the `/api/auth/` endpoints.

**Response** `200`:

```json
{
  "user": {
    "id": "f490b172-9645-4f9b-84e4-c674f951f07b",
    "username": "admin@stokogen.com",
    "email": "admin@stokogen.com",
    "role": "SUPER_ADMIN",
    "business_id": null,
    "staff_id": null,
    "branch_id": null,
    "staff_role": null,
    "must_change_password": false,
    "subscription": null
  }
}
```

### Logout

`POST /api/auth/logout/` · **Who:** Any signed-in user

Blacklists the refresh token. The client should also discard the access token, which stays valid until it expires. Error `400`: invalid or expired token, or a token of another user.

**Request:**

```json
{"refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ…"}
```

**Response** `200`:

```json
{"message": "Logged out successfully."}
```

### Register Super Admin

`POST /api/auth/register/super-admin/` · **Who:** Super admin

Adds another super admin. The first super admin is created on the server (`python create_superuser.py` or `python manage.py createsuperuser`). Without a super admin token the request returns `401`/`403`.

Password rules: at least 8 characters, not too common, not only digits, not similar to the email.

**Request:**

```json
{"email": "support@stokogen.com", "password": "Str0ng-Pass!2026", "password_confirm": "Str0ng-Pass!2026"}
```

**Response** `201`:

```json
{
  "message": "Super admin registered successfully.",
  "user": {
    "id": "c0a3906a-d1e8-4df5-b39d-f74bbc6ed531",
    "username": "support@stokogen.com",
    "email": "support@stokogen.com",
    "role": "SUPER_ADMIN",
    "business_id": null,
    "staff_id": null,
    "branch_id": null,
    "staff_role": null,
    "must_change_password": false,
    "subscription": null
  }
}
```

### Register Business Admin

`POST /api/auth/register/business-admin/` · **Who:** Public

Creates the business admin user, the business, and (with `plan_id`) its first subscription. A random temporary password is emailed to `email`; it is never returned. The user must change it after the first login.

Errors `400`: duplicate email, business name, business email or phone; unknown plan; invalid coupon; `coupon_code` without `plan_id`; invalid `time_zone` or `currency`.

**Request:**

```json
{
  "email": "owner@example.com",
  "business_name": "Demo Restaurant",
  "contact_person": "Rahim Uddin",
  "business_address": "42 Food Street, Dhaka",
  "business_phone_number": "01700000001",
  "business_email": "restaurant@example.com",
  "business_website": "https://restaurant.example.com",
  "time_zone": "Asia/Dhaka",
  "currency": "BDT",
  "plan_id": "3c9a9acb-4657-4468-b95d-af84849b3804",
  "coupon_code": "SAVE10"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `email` | Yes | Login email of the business admin. Unique. |
| `business_name` | Yes | Unique (case-insensitive). |
| `contact_person` | Yes |  |
| `business_address` | Yes |  |
| `business_phone_number` | Yes | Unique. |
| `business_email` | Yes | Business contact email. Unique. |
| `business_website` | No | URL or `null`. |
| `time_zone` | No | IANA name from [List Time Zones](#list-time-zones). Default `UTC`. |
| `currency` | No | ISO code from [List Currencies](#list-currencies), case-insensitive. Default `USD`. |
| `plan_id` | No | Starts a subscription to this plan. |
| `coupon_code` | No | Needs `plan_id`. Must be active and valid for the plan. |

**Response** `201`:

```json
{
  "message": "Business admin registered successfully.",
  "user": {
    "id": "fdc8db59-fe24-46b6-bfef-859481106696",
    "username": "owner@example.com",
    "email": "owner@example.com",
    "role": "BUSINESS_ADMIN",
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "staff_id": null,
    "branch_id": null,
    "staff_role": null,
    "must_change_password": true,
    "subscription": {
      "status": "active",
      "plan_name": "Business",
      "is_trial": false,
      "end_date": "2026-11-20T22:19:41.333444Z",
      "grace_ends_at": "2026-11-23T22:19:41.333444Z",
      "days_left": 29,
      "read_only": false
    }
  },
  "business": {
    "id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "name": "Demo Restaurant",
    "contact_person": "Rahim Uddin",
    "address": "42 Food Street, Dhaka",
    "phone_number": "01700000001",
    "email": "restaurant@example.com",
    "website": "https://restaurant.example.com",
    "logo": null,
    "time_zone": "Asia/Dhaka",
    "currency": "BDT",
    "currency_symbol": "৳",
    "subscription": {
      "id": "29e3a2dc-9c7f-4dc4-9fdb-c14bfc4f11ab",
      "user": {
        "id": "fdc8db59-fe24-46b6-bfef-859481106696",
        "username": "owner@example.com",
        "email": "owner@example.com",
        "role": "BUSINESS_ADMIN"
      },
      "plan": {"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "name": "Business", "…": "Plan object"},
      "coupon": {"id": "75ecfc38-b2ab-43d8-bf5e-ee820dfd21ff", "code": "SAVE10", "…": "Coupon object"},
      "original_price": "79.99",
      "discount_amount": "8.00",
      "final_price": "71.99",
      "start_date": "2026-10-21T22:19:41.333756Z",
      "end_date": "2026-11-20T22:19:41.333444Z",
      "is_active": true,
      "is_trial": false,
      "granted_by": null
    },
    "subscription_status": "active",
    "joined_date": "2026-10-21T22:19:41.334664Z",
    "is_active": true,
    "created_by": {
      "id": "fdc8db59-fe24-46b6-bfef-859481106696",
      "username": "owner@example.com",
      "email": "owner@example.com",
      "role": "BUSINESS_ADMIN"
    },
    "created_at": "2026-10-21T22:19:41.334676Z",
    "updated_at": "2026-10-21T22:19:41.334683Z"
  }
}
```

### Temporary Password Block

`GET /api/branches/` · **Who:** User with `must_change_password: true`

Example: any endpoint other than `/api/auth/me/`, `/api/auth/logout/` and the change-password endpoints returns this `403` until the password is changed. If the email with the temporary password does not arrive, staff can get a new one with [Resend Staff Login Details](#resend-staff-login-details); anyone can use [Forgot Password](#forgot-password-request-otp).

**Response** `403`:

```json
{"detail": "You must change your temporary password before using the API."}
```

### Password OTP rules

Change password and forgot password both work in three steps: request a 6-digit OTP by email → verify it to get a `verification_token` → set the new password with the token.

| Rule | Behaviour |
| --- | --- |
| OTP lifetime | 10 minutes. Requesting a new OTP cancels the previous one. |
| Wrong codes | After 5 wrong codes the OTP stops working; request a new one. |
| Verification token | Valid 10 minutes, single use, only for the flow that issued it. |
| Rate limits | 5 OTP requests and 20 verifications per hour (`429` after that). |
| After success | All sessions are signed out (old tokens return `401`) and `must_change_password` becomes `false`. |

### Change Password: Request OTP

`POST /api/auth/change-password/request-otp/` · **Who:** Any signed-in user (also with a temporary password)

No request body.

**Response** `200`:

```json
{"message": "An OTP has been sent to your email."}
```

### Change Password: Verify OTP

`POST /api/auth/change-password/verify-otp/` · **Who:** Any signed-in user

Error `400`: `{"otp": ["Invalid or expired OTP."]}`.

**Request:**

```json
{"otp": "555771"}
```

**Response** `200`:

```json
{
  "message": "OTP verified. Use the verification token to set a new password.",
  "verification_token": "gQHd26NmTyzv4lT8iqhSBO5r1-Gb_ZLo006JQ4phM5Y"
}
```

### Change Password

`POST /api/auth/change-password/` · **Who:** Any signed-in user

Returns new tokens; store them, the old ones no longer work. Errors `400`: invalid or expired `verification_token`, passwords that do not match, a weak password, or the same as the current one. A password error does not use up the token.

**Request:**

```json
{
  "verification_token": "gQHd26NmTyzv4lT8iqhSBO5r1-Gb_ZLo006JQ4phM5Y",
  "new_password": "Str0ng-Pass!2026",
  "new_password_confirm": "Str0ng-Pass!2026"
}
```

**Response** `200`:

```json
{
  "message": "Password changed successfully. Other sessions have been signed out.",
  "user": {
    "id": "fdc8db59-fe24-46b6-bfef-859481106696",
    "username": "owner@example.com",
    "email": "owner@example.com",
    "role": "BUSINESS_ADMIN",
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "staff_id": null,
    "branch_id": null,
    "staff_role": null,
    "must_change_password": false,
    "subscription": {
      "status": "active",
      "plan_name": "Business",
      "is_trial": false,
      "end_date": "2026-11-20T22:19:41.333444Z",
      "grace_ends_at": "2026-11-23T22:19:41.333444Z",
      "days_left": 29,
      "read_only": false
    }
  },
  "tokens": {"refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ…", "access": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ…"}
}
```

### Forgot Password: Request OTP

`POST /api/auth/password-reset/` · **Who:** Public

Always returns the same message, whether or not the email has an account.

**Request:**

```json
{"email": "owner@example.com"}
```

**Response** `200`:

```json
{"message": "If an account exists for this email, an OTP has been sent."}
```

### Forgot Password: Verify OTP

`POST /api/auth/password-reset/verify-otp/` · **Who:** Public

A wrong code and an unknown email both return `400` `{"otp": ["Invalid or expired OTP."]}`.

**Request:**

```json
{"email": "owner@example.com", "otp": "411736"}
```

**Response** `200`:

```json
{
  "message": "OTP verified. Use the verification token to set a new password.",
  "verification_token": "xDjGlCH7bcrZilz6p0H5rXYArDHC7Jgmy27yS5mS5CA"
}
```

### Forgot Password: Set New Password

`POST /api/auth/password-reset/confirm/` · **Who:** Public

Then log in with the new password. Errors `400`: invalid token, or password errors (checked only after a valid token).

**Request:**

```json
{
  "email": "owner@example.com",
  "verification_token": "xDjGlCH7bcrZilz6p0H5rXYArDHC7Jgmy27yS5mS5CA",
  "new_password": "Br4nd-New!2026",
  "new_password_confirm": "Br4nd-New!2026"
}
```

**Response** `200`:

```json
{"message": "Password has been reset. Please log in with your new password."}
```

## Reference Data

Lists for registration and settings forms.

### List Time Zones

`GET /api/time-zones/` · **Who:** Public

IANA time zone names (the example is shortened). Use them for business and branch `time_zone`.

**Response** `200`:

```json
{
  "success": true,
  "message": "Time zones retrieved successfully",
  "data": ["Africa/Abidjan", "Africa/Accra", "Africa/Addis_Ababa", "…"]
}
```

### List Currencies

`GET /api/currencies/` · **Who:** Public

ISO 4217 currencies with name and symbol (the example is shortened).

**Response** `200`:

```json
{
  "success": true,
  "message": "Currencies retrieved successfully",
  "data": [{"code": "AED", "name": "UAE Dirham", "symbol": "د.إ"}]
}
```

## Plans

Subscription plans, managed by super admins. Everyone signed in can read them.

Plan limit codes and what they count:

| Code | Counts | Checked on |
| --- | --- | --- |
| `products` | Menu items not deleted | `POST /api/menu-items/` |
| `branches` | Branches | `POST /api/branches/` |
| `tables` | Tables in all branches | `POST /api/tables/` |
| `staffs` | Staff members | `POST /api/staff/` |
| `customers` | Customers in all branches | `POST /api/customers/` |
| `suppliers` | Suppliers | `POST /api/suppliers/` |
| `purchase_orders` | Purchase orders created this calendar month | `POST /api/purchase-orders/` |
| `sales` | Orders created this calendar month | `POST /api/orders/` |

A missing limit, `limit_value: null`, or a business without a plan means unlimited. At the limit the create request returns `400`, e.g. `{"sales": ["Monthly sales limit reached for the current plan."]}`. Monthly limits reset on the 1st in the business time zone.

### Plan Types

`GET /api/plans/types/` · **Who:** Any signed-in user

Allowed plan `name` values. Returned without the wrapper.

**Response** `200`:

```json
[{"code": "Trail", "label": "Trail"}]
```

### Create Plan

`POST /api/plans/` · **Who:** Super admin

**Request:**

```json
{
  "name": "Business",
  "billing_cycle": "monthly",
  "description": "Business monthly plan",
  "price": "79.99",
  "plan_order_id": 2,
  "limits": [{"code": "staffs", "limit_value": 25}, {"code": "branches", "limit_value": 5}]
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `name` | Yes | One of `Trail`, `Starter`, `Business`, `Enterprise`. Unique together with `billing_cycle`. |
| `billing_cycle` | No | `monthly` (30 days, default) or `yearly` (365 days). |
| `description` | Yes |  |
| `price` | Yes |  |
| `plan_order_id` | Yes | Display order; unique. |
| `limits` | No | List of `{code, limit_value}`; `label` is set automatically. On update, sending `limits` replaces them. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "3c9a9acb-4657-4468-b95d-af84849b3804",
    "name": "Business",
    "billing_cycle": "monthly",
    "description": "Business monthly plan",
    "price": "79.99",
    "plan_order_id": 2,
    "limits": [
      {
        "id": "89575110-5e17-471d-8ca1-c371ba30f034",
        "plan_name": "Business",
        "code": "branches",
        "label": "Branches",
        "limit_value": 5,
        "is_unlimited": false
      }
    ],
    "created_at": "2026-10-21T22:19:40.624732Z",
    "updated_at": "2026-10-21T22:19:40.624743Z"
  }
}
```

### List Plans

`GET /api/plans/` · **Who:** Any signed-in user

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "3edd3a7c-b48d-461b-9d27-3638e80746a4", "…": "same fields as the Create Plan response"}]
}
```

### Get Plan

`GET /api/plans/{id}/` · **Who:** Any signed-in user

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "…": "same fields as the Create Plan response"}
}
```

### Update Plan (PATCH)

`PATCH /api/plans/{id}/` · **Who:** Super admin

**Request:**

```json
{"price": "89.99"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "price": "89.99", "…": "same fields as the Create Plan response"}
}
```

### Update Plan (PUT)

`PUT /api/plans/{id}/` · **Who:** Super admin

**Request:**

```json
{
  "name": "Business",
  "billing_cycle": "monthly",
  "description": "Business monthly plan",
  "price": "79.99",
  "plan_order_id": 2,
  "limits": [{"code": "staffs", "limit_value": 25}, {"code": "branches", "limit_value": 5}]
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "3c9a9acb-4657-4468-b95d-af84849b3804",
    "name": "Business",
    "billing_cycle": "monthly",
    "description": "Business monthly plan",
    "price": "79.99",
    "plan_order_id": 2,
    "limits": [
      {
        "id": "89575110-5e17-471d-8ca1-c371ba30f034",
        "plan_name": "Business",
        "code": "branches",
        "label": "Branches",
        "limit_value": 5,
        "is_unlimited": false
      }
    ],
    "…": "same fields as the Create Plan response"
  }
}
```

### Delete Plan

`DELETE /api/plans/{id}/` · **Who:** Super admin

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Plan Limit Types

`GET /api/plan-limits/types/` · **Who:** Super admin

Allowed limit `code` values. Returned without the wrapper.

**Response** `200`:

```json
[{"code": "products", "label": "Products"}]
```

### Create Plan Limit

`POST /api/plan-limits/` · **Who:** Super admin

`label` is set from the code. One limit per code per plan.

**Request:**

```json
{"plan_id": "3c9a9acb-4657-4468-b95d-af84849b3804", "code": "products", "limit_value": 200}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "ac2daedb-29ac-4659-9d69-0d960ffa10d8",
    "plan_name": "Business",
    "code": "products",
    "label": "",
    "limit_value": 200,
    "is_unlimited": false
  }
}
```

### List Plan Limits

`GET /api/plan-limits/?plan_id=3c9a9acb-4657-4468-b95d-af84849b3804` · **Who:** Super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `plan_id` | Filter by plan. |
| `search` | Code, label, plan name. |
| `ordering` | `code`, `label`, `limit_value`, `created_at`, `updated_at`. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 3,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "89575110-5e17-471d-8ca1-c371ba30f034", "…": "same fields as the Create Plan Limit response"}]
}
```

### Get Plan Limit

`GET /api/plan-limits/{id}/` · **Who:** Super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "ac2daedb-29ac-4659-9d69-0d960ffa10d8", "…": "same fields as the Create Plan Limit response"}
}
```

### Update Plan Limit (PATCH)

`PATCH /api/plan-limits/{id}/` · **Who:** Super admin

**Request:**

```json
{"limit_value": 300}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "ac2daedb-29ac-4659-9d69-0d960ffa10d8",
    "limit_value": 300,
    "…": "same fields as the Create Plan Limit response"
  }
}
```

### Update Plan Limit (PUT)

`PUT /api/plan-limits/{id}/` · **Who:** Super admin

**Request:**

```json
{"plan_id": "3c9a9acb-4657-4468-b95d-af84849b3804", "code": "products", "limit_value": 250}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "ac2daedb-29ac-4659-9d69-0d960ffa10d8",
    "code": "products",
    "limit_value": 250,
    "…": "same fields as the Create Plan Limit response"
  }
}
```

### Delete Plan Limit

`DELETE /api/plan-limits/{id}/` · **Who:** Super admin

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Coupons

Discount coupons for subscriptions. Super admins only.

### Create Coupon

`POST /api/coupons/` · **Who:** Super admin

**Request:**

```json
{
  "code": "SAVE10",
  "description": "Ten percent off",
  "discount_type": "percentage",
  "discount_value": "10.00",
  "plan_ids": ["3c9a9acb-4657-4468-b95d-af84849b3804"],
  "valid_from": "2026-10-20T22:19:38.001178+00:00",
  "valid_until": "2026-12-20T22:19:38.001178+00:00",
  "usage_limit": 100,
  "is_active": true
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `code` | Yes | Unique. |
| `description` | No |  |
| `discount_type` | Yes | `percentage` (max 100) or `fixed`. |
| `discount_value` | Yes | Greater than 0. |
| `plan_ids` | No | Plans it applies to. Empty means all plans. |
| `valid_from`, `valid_until` | No | `valid_from` cannot be after `valid_until`. |
| `usage_limit` | No | `null` means unlimited. `used_count` counts uses. |
| `is_active` | No | Default `true`. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "75ecfc38-b2ab-43d8-bf5e-ee820dfd21ff",
    "code": "SAVE10",
    "description": "Ten percent off",
    "discount_type": "percentage",
    "discount_value": "10.00",
    "plans": [{"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "name": "Business", "…": "Plan object"}],
    "applies_to_all_plans": false,
    "valid_from": "2026-10-20T22:19:38.001178Z",
    "valid_until": "2026-12-20T22:19:38.001178Z",
    "usage_limit": 100,
    "used_count": 0,
    "is_active": true,
    "created_by": "f490b172-9645-4f9b-84e4-c674f951f07b",
    "created_at": "2026-10-21T22:19:40.671879Z",
    "updated_at": "2026-10-21T22:19:40.671886Z"
  }
}
```

### List Coupons

`GET /api/coupons/` · **Who:** Super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `search` | Code, description, plan name. |
| `ordering` | `code`, `discount_type`, `discount_value`, `used_count`, `created_at`, `updated_at`. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "75ecfc38-b2ab-43d8-bf5e-ee820dfd21ff", "…": "same fields as the Create Coupon response"}]
}
```

### Get Coupon

`GET /api/coupons/{id}/` · **Who:** Super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "75ecfc38-b2ab-43d8-bf5e-ee820dfd21ff", "…": "same fields as the Create Coupon response"}
}
```

### Update Coupon (PATCH)

`PATCH /api/coupons/{id}/` · **Who:** Super admin

**Request:**

```json
{"description": "10% off the Business plan"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "75ecfc38-b2ab-43d8-bf5e-ee820dfd21ff",
    "description": "10% off the Business plan",
    "…": "same fields as the Create Coupon response"
  }
}
```

### Update Coupon (PUT)

`PUT /api/coupons/{id}/` · **Who:** Super admin

**Request:**

```json
{
  "code": "SAVE10",
  "description": "Ten percent off",
  "discount_type": "percentage",
  "discount_value": "10.00",
  "plan_ids": ["3c9a9acb-4657-4468-b95d-af84849b3804"],
  "usage_limit": 100,
  "is_active": true
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "75ecfc38-b2ab-43d8-bf5e-ee820dfd21ff",
    "code": "SAVE10",
    "description": "Ten percent off",
    "discount_type": "percentage",
    "discount_value": "10.00",
    "usage_limit": 100,
    "is_active": true,
    "…": "same fields as the Create Coupon response"
  }
}
```

### Validate Coupon

`POST /api/coupons/validate/` · **Who:** Super admin

Checks a code against a plan and returns the price after the discount. Error `400` when the coupon is unknown, inactive, expired, used up or not for this plan.

**Request:**

```json
{"code": "SAVE10", "plan_id": "3c9a9acb-4657-4468-b95d-af84849b3804"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Coupon validated successfully",
  "data": {
    "coupon": {"id": "75ecfc38-b2ab-43d8-bf5e-ee820dfd21ff", "code": "SAVE10", "…": "Coupon object"},
    "plan": {"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "name": "Business", "…": "Plan object"},
    "discount_amount": "7.9990",
    "final_price": "71.9910"
  }
}
```

### Delete Coupon

`DELETE /api/coupons/{id}/` · **Who:** Super admin

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Businesses

A business admin owns one business. Super admins see and manage all of them.

### Get Business

`GET /api/businesses/{id}/` · **Who:** Super admin, business admin (own)

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {
    "id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "name": "Demo Restaurant",
    "contact_person": "Rahim Uddin",
    "address": "42 Food Street, Dhaka",
    "phone_number": "01700000001",
    "email": "restaurant@example.com",
    "website": "https://restaurant.example.com",
    "logo": null,
    "time_zone": "Asia/Dhaka",
    "currency": "BDT",
    "currency_symbol": "৳",
    "subscription": {
      "id": "29e3a2dc-9c7f-4dc4-9fdb-c14bfc4f11ab",
      "user": {
        "id": "fdc8db59-fe24-46b6-bfef-859481106696",
        "username": "owner@example.com",
        "email": "owner@example.com",
        "role": "BUSINESS_ADMIN"
      },
      "plan": {"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "name": "Business", "…": "Plan object"},
      "coupon": {"id": "75ecfc38-b2ab-43d8-bf5e-ee820dfd21ff", "code": "SAVE10", "…": "Coupon object"},
      "original_price": "79.99",
      "discount_amount": "8.00",
      "final_price": "71.99",
      "start_date": "2026-10-21T22:19:41.333756Z",
      "end_date": "2026-11-20T22:19:41.333444Z",
      "is_active": true,
      "is_trial": false,
      "granted_by": null
    },
    "subscription_status": "active",
    "joined_date": "2026-10-21T22:19:41.334664Z",
    "is_active": true,
    "created_by": {
      "id": "fdc8db59-fe24-46b6-bfef-859481106696",
      "username": "owner@example.com",
      "email": "owner@example.com",
      "role": "BUSINESS_ADMIN"
    },
    "created_at": "2026-10-21T22:19:41.334676Z",
    "updated_at": "2026-10-21T22:19:41.334683Z"
  }
}
```

### List Businesses

`GET /api/businesses/` · **Who:** Super admin (all), business admin (own)

Query parameters:

| Name | Notes |
| --- | --- |
| `subscription_status` | Super admins: `active`, `grace`, `expired`, `suspended` or `none`. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "f8d15473-3baa-435a-9c38-3428dabb5afc", "…": "same fields as the Get Business response"}]
}
```

### List Businesses by Subscription Status

`GET /api/businesses/?subscription_status=none` · **Who:** Super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "f8d15473-3baa-435a-9c38-3428dabb5afc", "…": "same fields as the Get Business response"}]
}
```

### My Business

`GET /api/businesses/me/` · **Who:** Business admin and staff

The signed-in user's business. Super admins get `404`.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443", "…": "same fields as the Get Business response"}
}
```

### Update My Business (PATCH)

`PATCH /api/businesses/me/` · **Who:** Business admin

Staff get `403`. Plan and subscription are changed only by super admins ([Change Business Subscription](#change-business-subscription)).

**Request:**

```json
{"contact_person": "Rahim Uddin", "website": "https://demo-restaurant.example.com"}
```

| Field | Required | Notes |
| --- | --- | --- |
| `name` | On PUT | Unique (case-insensitive). |
| `contact_person` | On PUT |  |
| `address` | On PUT | Max 200 characters. |
| `phone_number` | On PUT | Unique. |
| `email` | On PUT | Business contact email, unique. Not the login email. |
| `website` | No | URL or `null`. |
| `time_zone` | On PUT | IANA name. Branches without their own zone follow it. |
| `currency` | No | ISO code. Changing it does not convert existing amounts. |
| `logo` | No | Image, max 2 MB, sent as `multipart/form-data`. Send `null` (JSON) to remove it. |
| `is_active` | No | Super admins only: `false` suspends the business (read-only), `true` reactivates it. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Business updated successfully",
  "data": {
    "id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "contact_person": "Rahim Uddin",
    "website": "https://demo-restaurant.example.com",
    "…": "same fields as the Get Business response"
  }
}
```

### Upload Business Logo

`PATCH /api/businesses/me/` · **Who:** Business admin

Errors `400`: not an image, or larger than 2 MB. The old logo file is deleted.

**Request** (`multipart/form-data`):

```
logo=<image file>
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Business updated successfully",
  "data": {"id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443", "…": "same fields as the Get Business response"}
}
```

### Update My Business (PUT)

`PUT /api/businesses/me/` · **Who:** Business admin

All fields marked PUT in the table above are required.

**Request:**

```json
{
  "name": "Demo Restaurant",
  "contact_person": "Rahim Uddin",
  "address": "42 Food Street, Dhaka",
  "phone_number": "01700000001",
  "email": "restaurant@example.com",
  "website": "https://restaurant.example.com",
  "time_zone": "Asia/Dhaka",
  "currency": "BDT"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Business updated successfully",
  "data": {
    "id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "name": "Demo Restaurant",
    "contact_person": "Rahim Uddin",
    "address": "42 Food Street, Dhaka",
    "phone_number": "01700000001",
    "email": "restaurant@example.com",
    "website": "https://restaurant.example.com",
    "time_zone": "Asia/Dhaka",
    "currency": "BDT",
    "…": "same fields as the Get Business response"
  }
}
```

### Update Business by ID (PATCH)

`PATCH /api/businesses/{id}/` · **Who:** Super admin, business admin (own)

Same fields as [Update My Business](#update-my-business-patch). Super admins use `is_active` to suspend or reactivate.

**Request:**

```json
{"is_active": true}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Business updated successfully",
  "data": {"id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443", "is_active": true, "…": "same fields as the Get Business response"}
}
```

### Update Business by ID (PUT)

`PUT /api/businesses/{id}/` · **Who:** Super admin, business admin (own)

**Request:**

```json
{
  "name": "Demo Restaurant",
  "contact_person": "Rahim Uddin",
  "address": "42 Food Street, Dhaka",
  "phone_number": "01700000001",
  "email": "restaurant@example.com",
  "website": "https://restaurant.example.com",
  "time_zone": "Asia/Dhaka",
  "currency": "BDT"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Business updated successfully",
  "data": {
    "id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "name": "Demo Restaurant",
    "contact_person": "Rahim Uddin",
    "address": "42 Food Street, Dhaka",
    "phone_number": "01700000001",
    "email": "restaurant@example.com",
    "website": "https://restaurant.example.com",
    "time_zone": "Asia/Dhaka",
    "currency": "BDT",
    "…": "same fields as the Get Business response"
  }
}
```

### Change Business Subscription

`POST /api/businesses/{id}/change-subscription/` · **Who:** Super admin

Starts a new subscription for the business and ends the previous one.

- Same plan, not ended yet: the new period starts at the current `end_date` (renewal keeps the remaining days).
- Another plan, or an expired subscription: the new period starts now and the old one ends now.
- A renewal removes the read-only restriction immediately. `coupon_code` is optional.

**Request:**

```json
{"plan_id": "3c9a9acb-4657-4468-b95d-af84849b3804"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Business subscription changed successfully",
  "data": {
    "business": {
      "id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
      "name": "Demo Restaurant",
      "contact_person": "Rahim Uddin",
      "address": "42 Food Street, Dhaka",
      "phone_number": "01700000001",
      "email": "restaurant@example.com",
      "website": "https://restaurant.example.com",
      "logo": "http://testserver/media/business/logos/logo.png",
      "time_zone": "Asia/Dhaka",
      "currency": "BDT",
      "currency_symbol": "৳",
      "subscription": {
        "id": "bf6545d6-8efc-423a-8700-c823d465c568",
        "user": {
          "id": "fdc8db59-fe24-46b6-bfef-859481106696",
          "username": "owner@example.com",
          "email": "owner@example.com",
          "role": "BUSINESS_ADMIN"
        },
        "plan": {"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "name": "Business", "…": "Plan object"},
        "coupon": null,
        "original_price": "79.99",
        "discount_amount": "0.00",
        "final_price": "79.99",
        "start_date": "2026-10-21T22:19:45.745438Z",
        "end_date": "2026-12-20T22:19:41.333444Z",
        "is_active": true,
        "is_trial": false,
        "granted_by": null
      },
      "subscription_status": "active",
      "joined_date": "2026-10-21T22:19:41.334664Z",
      "is_active": true,
      "created_by": {
        "id": "fdc8db59-fe24-46b6-bfef-859481106696",
        "username": "owner@example.com",
        "email": "owner@example.com",
        "role": "BUSINESS_ADMIN"
      },
      "created_at": "2026-10-21T22:19:41.334676Z",
      "updated_at": "2026-10-21T22:19:45.745686Z"
    },
    "previous_subscription": {
      "id": "29e3a2dc-9c7f-4dc4-9fdb-c14bfc4f11ab",
      "user": {
        "id": "fdc8db59-fe24-46b6-bfef-859481106696",
        "username": "owner@example.com",
        "email": "owner@example.com",
        "role": "BUSINESS_ADMIN"
      },
      "plan": {"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "name": "Business", "…": "Plan object"},
      "coupon": {"id": "75ecfc38-b2ab-43d8-bf5e-ee820dfd21ff", "code": "SAVE10", "…": "Coupon object"},
      "original_price": "79.99",
      "discount_amount": "8.00",
      "final_price": "71.99",
      "start_date": "2026-10-21T22:19:41.333756Z",
      "end_date": "2026-11-20T22:19:41.333444Z",
      "is_active": false,
      "is_trial": false,
      "granted_by": null
    },
    "new_subscription": {
      "id": "bf6545d6-8efc-423a-8700-c823d465c568",
      "user": {
        "id": "fdc8db59-fe24-46b6-bfef-859481106696",
        "username": "owner@example.com",
        "email": "owner@example.com",
        "role": "BUSINESS_ADMIN"
      },
      "plan": {"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "name": "Business", "…": "Plan object"},
      "coupon": null,
      "original_price": "79.99",
      "discount_amount": "0.00",
      "final_price": "79.99",
      "start_date": "2026-10-21T22:19:45.745438Z",
      "end_date": "2026-12-20T22:19:41.333444Z",
      "is_active": true,
      "is_trial": false,
      "granted_by": null
    },
    "over_limit_usages": []
  }
}
```

### Grant Free Trial

`POST /api/businesses/{id}/grant-trial/` · **Who:** Super admin

Gives the business a plan for free (`is_trial: true`, price `0.00`). Businesses cannot start a trial themselves. The owner is emailed.

- `days`: 1–90, default 14.
- Not allowed while the business has an active paid subscription (`400`).
- Granting again replaces the running trial (use it to extend or shorten).
- A trial has no grace period: when it ends the business is `expired` (read-only) at once.
- Convert to paid with [Change Business Subscription](#change-business-subscription); the same plan adds the paid period after the trial.

**Request:**

```json
{"plan_id": "3edd3a7c-b48d-461b-9d27-3638e80746a4", "days": 14}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Free trial granted until 2026-11-04",
  "data": {
    "business": {
      "id": "f8d15473-3baa-435a-9c38-3428dabb5afc",
      "name": "Second Cafe",
      "contact_person": "Karim",
      "address": "7 Lake Road",
      "phone_number": "01800000002",
      "email": "cafe@example.com",
      "website": null,
      "logo": null,
      "time_zone": "Europe/London",
      "currency": "GBP",
      "currency_symbol": "£",
      "subscription": {
        "id": "47f79d6f-75b7-4eef-8666-f5feddb8fa7c",
        "user": {
          "id": "05a35709-0e1c-4578-834e-a47c541bfc38",
          "username": "owner2@example.com",
          "email": "owner2@example.com",
          "role": "BUSINESS_ADMIN"
        },
        "plan": {"id": "3edd3a7c-b48d-461b-9d27-3638e80746a4", "name": "Trail", "…": "Plan object"},
        "coupon": null,
        "original_price": "0.00",
        "discount_amount": "0.00",
        "final_price": "0.00",
        "start_date": "2026-10-21T22:19:45.757506Z",
        "end_date": "2026-11-04T22:19:45.756808Z",
        "is_active": true,
        "is_trial": true,
        "granted_by": {
          "id": "f490b172-9645-4f9b-84e4-c674f951f07b",
          "username": "admin@stokogen.com",
          "email": "admin@stokogen.com",
          "role": "SUPER_ADMIN"
        }
      },
      "subscription_status": "active",
      "joined_date": "2026-10-21T22:19:45.598891Z",
      "is_active": true,
      "created_by": {
        "id": "05a35709-0e1c-4578-834e-a47c541bfc38",
        "username": "owner2@example.com",
        "email": "owner2@example.com",
        "role": "BUSINESS_ADMIN"
      },
      "created_at": "2026-10-21T22:19:45.598903Z",
      "updated_at": "2026-10-21T22:19:45.757739Z"
    },
    "previous_subscription": null,
    "trial": {
      "id": "47f79d6f-75b7-4eef-8666-f5feddb8fa7c",
      "user": {
        "id": "05a35709-0e1c-4578-834e-a47c541bfc38",
        "username": "owner2@example.com",
        "email": "owner2@example.com",
        "role": "BUSINESS_ADMIN"
      },
      "plan": {"id": "3edd3a7c-b48d-461b-9d27-3638e80746a4", "name": "Trail", "…": "Plan object"},
      "coupon": null,
      "original_price": "0.00",
      "discount_amount": "0.00",
      "final_price": "0.00",
      "start_date": "2026-10-21T22:19:45.757506Z",
      "end_date": "2026-11-04T22:19:45.756808Z",
      "is_active": true,
      "is_trial": true,
      "granted_by": {
        "id": "f490b172-9645-4f9b-84e4-c674f951f07b",
        "username": "admin@stokogen.com",
        "email": "admin@stokogen.com",
        "role": "SUPER_ADMIN"
      }
    }
  }
}
```

## Subscriptions

### List Subscriptions

`GET /api/subscriptions/` · **Who:** Super admin (all), business admin (own)

All subscriptions of the user, newest first, including ended ones and trials.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [
    {
      "id": "bf6545d6-8efc-423a-8700-c823d465c568",
      "user": {
        "id": "fdc8db59-fe24-46b6-bfef-859481106696",
        "username": "owner@example.com",
        "email": "owner@example.com",
        "role": "BUSINESS_ADMIN"
      },
      "plan": {"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "name": "Business", "…": "Plan object"},
      "coupon": null,
      "original_price": "79.99",
      "discount_amount": "0.00",
      "final_price": "79.99",
      "start_date": "2026-10-21T22:19:45.745438Z",
      "end_date": "2026-12-20T22:19:41.333444Z",
      "is_active": true,
      "is_trial": false,
      "granted_by": null
    }
  ]
}
```

### Get Subscription

`GET /api/subscriptions/{id}/` · **Who:** Super admin, business admin (own)

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "bf6545d6-8efc-423a-8700-c823d465c568", "…": "same fields as the List Subscriptions response"}
}
```

### Current Subscription

`GET /api/subscriptions/current/` · **Who:** Super admin, business admin

The newest active subscription. `404` when there is none.

**Response** `200`:

```json
{
  "id": "bf6545d6-8efc-423a-8700-c823d465c568",
  "user": {
    "id": "fdc8db59-fe24-46b6-bfef-859481106696",
    "username": "owner@example.com",
    "email": "owner@example.com",
    "role": "BUSINESS_ADMIN"
  },
  "plan": {"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "name": "Business", "…": "Plan object"},
  "coupon": null,
  "original_price": "79.99",
  "discount_amount": "0.00",
  "final_price": "79.99",
  "start_date": "2026-10-21T22:19:45.745438Z",
  "end_date": "2026-12-20T22:19:41.333444Z",
  "is_active": true,
  "is_trial": false,
  "granted_by": null
}
```

### Plan Usage

`GET /api/subscriptions/usage/` · **Who:** Business admin (own); super admin with `?business_id=`

Every limit code with what is used. `limit` and `remaining` are `null` when unlimited. `period` is `month` for `sales` and `purchase_orders`, otherwise `total`.

**Response** `200`:

```json
{
  "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
  "plan": {"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "name": "Business"},
  "limits": [
    {
      "code": "products",
      "label": "Products",
      "period": "total",
      "used": 0,
      "limit": 250,
      "remaining": 250,
      "reached": false
    }
  ]
}
```

### Billing History

`GET /api/subscriptions/billing-history/` · **Who:** Super admin (all, or `?business_id=`), business admin (own)

**Response** `200`:

```json
{
  "success": true,
  "message": "Subscription billing history retrieved successfully",
  "data": [
    {
      "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
      "business_name": "Demo Restaurant",
      "billing_history": [
        {
          "id": "bf6545d6-8efc-423a-8700-c823d465c568",
          "user": {
            "id": "fdc8db59-fe24-46b6-bfef-859481106696",
            "username": "owner@example.com",
            "email": "owner@example.com",
            "role": "BUSINESS_ADMIN"
          },
          "plan": {"id": "3c9a9acb-4657-4468-b95d-af84849b3804", "name": "Business", "…": "Plan object"},
          "coupon": null,
          "original_price": "79.99",
          "discount_amount": "0.00",
          "final_price": "79.99",
          "start_date": "2026-10-21T22:19:45.745438Z",
          "end_date": "2026-12-20T22:19:41.333444Z",
          "is_active": true,
          "is_trial": false,
          "granted_by": null
        }
      ]
    }
  ]
}
```

## Branches

Business admins manage branches. Branch staff can read their own branch. Super admins can read all.

### Create Branch

`POST /api/branches/` · **Who:** Business admin

Blocked by the plan `branches` limit.

**Request:**

```json
{
  "name": "Gulshan Branch",
  "address": "42 Food Street, Dhaka",
  "phone_number": "01700000010",
  "opening_time": "00:00:00",
  "closing_time": "23:59:00",
  "vat_tax_percentage": "5.00",
  "time_zone": "",
  "map_url": "https://maps.example.com/gulshan",
  "status": "active"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `name` | Yes |  |
| `address`, `phone_number`, `map_url` | No |  |
| `opening_time`, `closing_time` | No | Branch local time. Reservations must fit inside (a branch open past midnight, e.g. 18:00–02:00, only checks the start). |
| `vat_tax_percentage` | No | When set, order VAT is calculated by the server. |
| `time_zone` | No | IANA name; `""` uses the business zone. |
| `branch_manager` | No | Staff ID of an active `MANAGER` of the same business (`branch_manager_id` also works). `null` removes it. |
| `status` | No | `active` (default) or `inactive`. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "name": "Gulshan Branch",
    "business": {"id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443", "name": "Demo Restaurant", "…": "Business object"},
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "address": "42 Food Street, Dhaka",
    "phone_number": "01700000010",
    "branch_manager": null,
    "opening_time": "00:00:00",
    "closing_time": "23:59:00",
    "vat_tax_percentage": "5.00",
    "time_zone": "",
    "effective_time_zone": "Asia/Dhaka",
    "map_url": "https://maps.example.com/gulshan",
    "status": "active",
    "created_at": "2026-10-21T22:19:45.802815Z",
    "updated_at": "2026-10-21T22:19:45.802825Z"
  }
}
```

### List Branches

`GET /api/branches/` · **Who:** Business admin, branch staff (own branch), super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `search` | Name, address, phone, business name. |
| `ordering` | `name`, `status`, `created_at`, `updated_at`. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "4d22f47f-d9a3-4887-ad3a-9e47003e67ce", "…": "same fields as the Create Branch response"}]
}
```

### Get Branch

`GET /api/branches/{id}/` · **Who:** Business admin, branch staff (own branch), super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c", "…": "same fields as the Create Branch response"}
}
```

### Update Branch (PATCH)

`PATCH /api/branches/{id}/` · **Who:** Business admin

Example: set the branch manager.

**Request:**

```json
{"branch_manager": "43e87233-fc9d-437b-8922-2ca139a8092c"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "branch_manager": {
      "id": "43e87233-fc9d-437b-8922-2ca139a8092c",
      "user_id": "bc48dac9-95e2-4699-bb3c-93ad41808672",
      "full_name": "Mina Manager",
      "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
      "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
      "email": "manager@example.com",
      "phone": "01711111111",
      "join_date": "2026-10-22",
      "role": "MANAGER",
      "status": "active",
      "created_at": "2026-10-21T22:19:46.446591Z",
      "updated_at": "2026-10-21T22:19:46.446600Z"
    },
    "…": "same fields as the Create Branch response"
  }
}
```

### Update Branch (PUT)

`PUT /api/branches/{id}/` · **Who:** Business admin

**Request:**

```json
{"name": "Airport Branch", "address": "Airport Road, Dhaka", "phone_number": "01700000011", "status": "active"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "4d22f47f-d9a3-4887-ad3a-9e47003e67ce",
    "name": "Airport Branch",
    "address": "Airport Road, Dhaka",
    "phone_number": "01700000011",
    "status": "active",
    "…": "same fields as the Create Branch response"
  }
}
```

### Delete Branch

`DELETE /api/branches/{id}/` · **Who:** Business admin

Deletes the branch and everything in it.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Tables

Business admins manage tables. Branch staff can read their own branch's tables (for example to pick one for a dine-in order).

Table `status` in responses: `AVAILABLE`, `OCCUPIED` (an open dine-in order uses it) or `RESERVED` (a reservation holds it from 30 minutes before its start until its end). `RESERVED` is calculated, so it cannot be sent.

### Create Table

`POST /api/tables/` · **Who:** Business admin

Blocked by the plan `tables` limit.

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "table_number": "T1",
  "capacity": 4,
  "status": "AVAILABLE",
  "table_location": "Indoor"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `branch_id` | Yes | A branch of your business. |
| `table_number` | Yes | Unique in the branch. |
| `capacity` | Yes |  |
| `status` | No | `AVAILABLE` (default) or `OCCUPIED`. |
| `table_location` | No | `Indoor` (default), `outdoor` or `VIP`. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "26fb5354-144d-4ca1-900b-596dc4def389",
    "branch": {"id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c", "name": "Gulshan Branch", "…": "Branch object"},
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "table_number": "T1",
    "capacity": 4,
    "status": "AVAILABLE",
    "table_location": "Indoor",
    "created_at": "2026-10-21T22:20:00.603140Z",
    "updated_at": "2026-10-21T22:20:00.603152Z"
  }
}
```

### List Tables

`GET /api/tables/?branch_id=06cc46af-bd32-44d0-8abb-f1a3d0a0353c` · **Who:** Business admin, branch staff (own branch), super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id` | Filter by branch. |
| `search` | Table number, branch, business. |
| `ordering` | `table_number`, `capacity`, `status`, `created_at`, `updated_at`. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 3,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "b81131d8-ed51-4718-ba58-1d6b9d9ed7ee", "…": "same fields as the Create Table response"}]
}
```

### Get Table

`GET /api/tables/{id}/` · **Who:** Business admin, branch staff (own branch), super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "26fb5354-144d-4ca1-900b-596dc4def389", "…": "same fields as the Create Table response"}
}
```

### Update Table (PATCH)

`PATCH /api/tables/{id}/` · **Who:** Business admin

**Request:**

```json
{"capacity": 4}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {"id": "a140403c-95a2-4c4a-8dcc-d280aff36161", "capacity": 4, "…": "same fields as the Create Table response"}
}
```

### Update Table (PUT)

`PUT /api/tables/{id}/` · **Who:** Business admin

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "table_number": "T2",
  "capacity": 4,
  "status": "AVAILABLE",
  "table_location": "outdoor"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "a140403c-95a2-4c4a-8dcc-d280aff36161",
    "table_number": "T2",
    "capacity": 4,
    "status": "AVAILABLE",
    "table_location": "outdoor",
    "…": "same fields as the Create Table response"
  }
}
```

### Delete Table

`DELETE /api/tables/{id}/` · **Who:** Business admin

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Warehouses

Stores of a branch. Recipe stock for orders is taken from the branch's default sale warehouse (`is_default_sale_warehouse: true`; one per branch).

### Create Warehouse

`POST /api/warehouses/` · **Who:** Business admin

**Request:**

```json
{
  "name": "Gulshan Main Store",
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "address": "42 Food Street, Dhaka",
  "phone_number": "01700000012",
  "warehouse_incharge_id": "8359f7df-2815-460a-a554-463925ab35b8",
  "map_url": "https://maps.example.com/store",
  "is_default_sale_warehouse": true,
  "status": "active"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `name` | Yes |  |
| `branch_id` | Yes | A branch of your business. |
| `warehouse_incharge_id` | No | An active `WAREHOUSE_INCHARGE` staff member of the same branch, or `null`. |
| `is_default_sale_warehouse` | No | Only one per branch. |
| `address`, `phone_number`, `map_url` | No |  |
| `status` | No | `active` (default) or `inactive`. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
    "name": "Gulshan Main Store",
    "branch": {"id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c", "name": "Gulshan Branch", "…": "Branch object"},
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "address": "42 Food Street, Dhaka",
    "phone_number": "01700000012",
    "warehouse_incharge": {"id": "8359f7df-2815-460a-a554-463925ab35b8", "full_name": "Shila Store", "…": "Staff object"},
    "map_url": "https://maps.example.com/store",
    "is_default_sale_warehouse": true,
    "status": "active",
    "created_at": "2026-10-21T22:20:00.677621Z",
    "updated_at": "2026-10-21T22:20:00.677635Z"
  }
}
```

### List Warehouses

`GET /api/warehouses/` · **Who:** Business admin, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id`, `business_id` | Filters. |
| `status` | `active` or `inactive`. |
| `is_default_sale_warehouse` | `true` or `false`. |
| `search` | Name, address, phone, branch, incharge. |
| `ordering` | `name`, `status`, `is_default_sale_warehouse`, `created_at`, `updated_at`. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "afcd5c6b-d3db-470d-94f5-a3e5206a5295", "…": "same fields as the Create Warehouse response"}]
}
```

### Get Warehouse

`GET /api/warehouses/{id}/` · **Who:** Business admin, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc", "…": "same fields as the Create Warehouse response"}
}
```

### Update Warehouse (PATCH)

`PATCH /api/warehouses/{id}/` · **Who:** Business admin

**Request:**

```json
{"phone_number": "01700000013"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "afcd5c6b-d3db-470d-94f5-a3e5206a5295",
    "phone_number": "01700000013",
    "…": "same fields as the Create Warehouse response"
  }
}
```

### Update Warehouse (PUT)

`PUT /api/warehouses/{id}/` · **Who:** Business admin

**Request:**

```json
{
  "name": "Airport Store",
  "branch_id": "4d22f47f-d9a3-4887-ad3a-9e47003e67ce",
  "address": "Airport Road",
  "phone_number": "01700000013",
  "warehouse_incharge_id": "dada6774-80fa-4ba8-9828-0f2681c54dcb",
  "is_default_sale_warehouse": true,
  "status": "active"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "afcd5c6b-d3db-470d-94f5-a3e5206a5295",
    "name": "Airport Store",
    "address": "Airport Road",
    "phone_number": "01700000013",
    "is_default_sale_warehouse": true,
    "status": "active",
    "…": "same fields as the Create Warehouse response"
  }
}
```

### Delete Warehouse

`DELETE /api/warehouses/{id}/` · **Who:** Business admin

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Staff

Creating a staff member also creates their login (username = email, role = staff role) and emails them a temporary password.

Business admins manage all staff of the business; managers manage staff of the branches they manage. Super admins can read.

### Create Staff

`POST /api/staff/` · **Who:** Business admin, manager (own branches)

Blocked by the plan `staffs` limit.

**Request:**

```json
{
  "full_name": "Mina Manager",
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "email": "manager@example.com",
  "phone": "01711111111",
  "join_date": "2026-10-22",
  "role": "MANAGER",
  "status": "active"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `full_name` | Yes |  |
| `email` | Yes | Unique; becomes the login. |
| `branch_id` | Managers: yes | Must be a branch you manage. |
| `phone` | No |  |
| `join_date` | Yes | `YYYY-MM-DD`. |
| `role` | No | `MANAGER`, `CASHIER`, `WAITER` (default), `KITCHEN`, `INVENTORY_MANAGER`, `WAREHOUSE_INCHARGE`, `BUSINESS_ADMIN`. |
| `status` | No | `active` (default) or `inactive`. Inactive staff cannot log in. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "43e87233-fc9d-437b-8922-2ca139a8092c",
    "user_id": "bc48dac9-95e2-4699-bb3c-93ad41808672",
    "full_name": "Mina Manager",
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "email": "manager@example.com",
    "phone": "01711111111",
    "join_date": "2026-10-22",
    "role": "MANAGER",
    "status": "active",
    "created_at": "2026-10-21T22:19:46.446591Z",
    "updated_at": "2026-10-21T22:19:46.446600Z"
  }
}
```

### List Staff

`GET /api/staff/` · **Who:** Business admin, manager (own branches), super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id`, `business_id` | Filters. |
| `role`, `status` | Filters. |
| `search` | Name, email, phone, branch. |
| `ordering` | `full_name`, `join_date`, `role`, `status`, `created_at`, `updated_at`. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 7,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "2c1755f6-53f5-4119-98f8-576450ee588b", "…": "same fields as the Create Staff response"}]
}
```

### Get Staff

`GET /api/staff/{id}/` · **Who:** Business admin, manager (own branches), super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "92b1b3a2-b869-490b-8c2b-50c93555a203", "…": "same fields as the Create Staff response"}
}
```

### Update Staff (PATCH)

`PATCH /api/staff/{id}/` · **Who:** Business admin, manager (own branches)

Changing `email`, `role` or `status` also updates the login.

**Request:**

```json
{"phone": "01722222222"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "2c1755f6-53f5-4119-98f8-576450ee588b",
    "phone": "01722222222",
    "…": "same fields as the Create Staff response"
  }
}
```

### Update Staff (PUT)

`PUT /api/staff/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "full_name": "Chumki Cashier",
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "email": "cashier@example.com",
  "phone": "01722222222",
  "join_date": "2026-10-22",
  "role": "CASHIER",
  "status": "active"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "2c1755f6-53f5-4119-98f8-576450ee588b",
    "full_name": "Chumki Cashier",
    "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "email": "cashier@example.com",
    "phone": "01722222222",
    "join_date": "2026-10-22",
    "role": "CASHIER",
    "status": "active",
    "…": "same fields as the Create Staff response"
  }
}
```

### Resend Staff Login Details

`POST /api/staff/{id}/resend-login-details/` · **Who:** Business admin, manager (own branches)

Emails a new temporary password and invalidates the old one. Only for staff who have not set their own password yet; otherwise `400` (they can use [Forgot Password](#forgot-password-request-otp)).

No request body.

**Response** `200`:

```json
{"success": true, "message": "Login details sent to cashier@example.com", "data": {"email": "cashier@example.com"}}
```

### Delete Staff

`DELETE /api/staff/{id}/` · **Who:** Business admin, manager (own branches)

Deletes the staff member and their login. Prefer `status: inactive` to keep history.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Shifts

The work schedule. Business admins and managers (their branches) manage shifts; every staff member can read their own. `date`, `start_time` and `end_time` are branch local time; an `end_time` before `start_time` ends the next day. `starts_at`/`ends_at` show the exact times with the UTC offset.

### Create Shift

`POST /api/shifts/` · **Who:** Business admin, manager (own branches)

A staff member's shifts cannot overlap: `400` `{"start_time": ["Wasim Waiter already has a shift on … from 09:00 to 17:00."]}`.

**Request:**

```json
{
  "staff_id": "92b1b3a2-b869-490b-8c2b-50c93555a203",
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "date": "2026-10-22",
  "start_time": "04:09",
  "end_time": "12:09",
  "break_minutes": 30,
  "note": "Lunch shift"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `staff_id` | Yes | An active staff member you manage. |
| `branch_id` | No | Defaults to the staff member's branch. |
| `date` | Yes | Local date. |
| `start_time`, `end_time` | Yes | `HH:MM`. |
| `break_minutes` | No | Shorter than the shift. |
| `note` | No |  |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "01345c15-5ba0-4f2a-a37c-7a728abffeb3",
    "staff": {"id": "92b1b3a2-b869-490b-8c2b-50c93555a203", "full_name": "Wasim Waiter", "role": "WAITER"},
    "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "date": "2026-10-22",
    "start_time": "04:09:00",
    "end_time": "12:09:00",
    "break_minutes": 30,
    "note": "Lunch shift",
    "starts_at": "2026-10-22T04:09:00+06:00",
    "ends_at": "2026-10-22T12:09:00+06:00",
    "scheduled_minutes": 450,
    "created_at": "2026-10-21T22:20:00.742144Z",
    "updated_at": "2026-10-21T22:20:00.742155Z"
  }
}
```

### Create Shifts in Bulk

`POST /api/shifts/bulk/` · **Who:** Business admin, manager (own branches)

The same shift for each staff member on each date (up to 100 staff and 31 dates). All or nothing: if one fails, nothing is created and `400` lists each failure: `{"shifts": [{"staff_id": "…", "date": "…", "errors": {…}}]}`.

**Request:**

```json
{
  "staff_ids": ["92b1b3a2-b869-490b-8c2b-50c93555a203", "21a5edf7-2179-4110-8eb9-ed96263f9d04"],
  "dates": ["2026-10-25", "2026-10-26"],
  "start_time": "09:00",
  "end_time": "17:00",
  "break_minutes": 60,
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c"
}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "4 shifts created",
  "data": [
    {
      "id": "c4e0388c-f138-45b2-b49d-e4d6ca8e9acd",
      "staff": {"id": "92b1b3a2-b869-490b-8c2b-50c93555a203", "full_name": "Wasim Waiter", "role": "WAITER"},
      "date": "2026-10-25",
      "start_time": "09:00:00",
      "end_time": "17:00:00",
      "…": "same fields as the Create Shift response"
    }
  ]
}
```

### List Shifts

`GET /api/shifts/?date_from=2026-10-22&date_to=2026-10-29` · **Who:** Business admin, manager, staff (own shifts), super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `date_from`, `date_to` | Local dates. |
| `branch_id`, `staff_id` | Filters. |
| `mine=true` | Only my shifts. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 5,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "01345c15-5ba0-4f2a-a37c-7a728abffeb3", "…": "same fields as the Create Shift response"}]
}
```

### Get Shift

`GET /api/shifts/{id}/` · **Who:** Business admin, manager, staff (own), super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "01345c15-5ba0-4f2a-a37c-7a728abffeb3", "…": "same fields as the Create Shift response"}
}
```

### Update Shift (PATCH)

`PATCH /api/shifts/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{"note": "Lunch shift, cover the terrace"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "01345c15-5ba0-4f2a-a37c-7a728abffeb3",
    "note": "Lunch shift, cover the terrace",
    "…": "same fields as the Create Shift response"
  }
}
```

### Update Shift (PUT)

`PUT /api/shifts/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "staff_id": "21a5edf7-2179-4110-8eb9-ed96263f9d04",
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "date": "2026-11-01",
  "start_time": "22:00",
  "end_time": "06:00",
  "break_minutes": 30,
  "note": "Night shift"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "7acb9180-c393-428f-ab29-447ea855af3b",
    "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "date": "2026-11-01",
    "start_time": "22:00:00",
    "end_time": "06:00:00",
    "break_minutes": 30,
    "note": "Night shift",
    "…": "same fields as the Create Shift response"
  }
}
```

### Delete Shift

`DELETE /api/shifts/{id}/` · **Who:** Business admin, manager (own branches)

Attendance records of the shift are kept.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Attendance

When staff actually worked. Staff clock themselves in and out; admins and managers can enter or correct records (with a note). `clock_in`/`clock_out` are UTC. `late_minutes` and `left_early_minutes` compare with the linked shift.

### Clock In

`POST /api/attendance/clock-in/` · **Who:** Any active staff member with a branch (for themselves)

Links to the staff member's shift that is running or starts within 2 hours. Business admins have no staff profile (`403`). Clocking in twice: `400` `"You are already clocked in. Clock out first."`.

**Request:**

```json
{"note": "Bus was late"}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Clocked in",
  "data": {
    "id": "23d620f0-9113-474f-a7f5-a2b646af3833",
    "staff": {"id": "92b1b3a2-b869-490b-8c2b-50c93555a203", "full_name": "Wasim Waiter", "role": "WAITER"},
    "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "shift_id": "01345c15-5ba0-4f2a-a37c-7a728abffeb3",
    "clock_in": "2026-10-21T22:20:00.808727Z",
    "clock_out": null,
    "source": "SELF",
    "note": "Bus was late",
    "worked_minutes": 0,
    "late_minutes": 11,
    "left_early_minutes": 0,
    "is_open": true,
    "created_by": "waiter@example.com",
    "updated_by": "waiter@example.com",
    "created_at": "2026-10-21T22:20:00.811262Z",
    "updated_at": "2026-10-21T22:20:00.811269Z"
  }
}
```

### Current Attendance

`GET /api/attendance/current/` · **Who:** Staff (themselves)

`on_duty`, the open record, and the current or next shift.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {
    "on_duty": true,
    "attendance": {
      "id": "23d620f0-9113-474f-a7f5-a2b646af3833",
      "staff": {"id": "92b1b3a2-b869-490b-8c2b-50c93555a203", "full_name": "Wasim Waiter", "role": "WAITER"},
      "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
      "shift_id": "01345c15-5ba0-4f2a-a37c-7a728abffeb3",
      "clock_in": "2026-10-21T22:20:00.808727Z",
      "clock_out": null,
      "source": "SELF",
      "note": "Bus was late",
      "worked_minutes": 0,
      "late_minutes": 11,
      "left_early_minutes": 0,
      "is_open": true,
      "created_by": "waiter@example.com",
      "updated_by": "waiter@example.com",
      "created_at": "2026-10-21T22:20:00.811262Z",
      "updated_at": "2026-10-21T22:20:00.811269Z"
    },
    "shift": {
      "id": "01345c15-5ba0-4f2a-a37c-7a728abffeb3",
      "staff": {"id": "92b1b3a2-b869-490b-8c2b-50c93555a203", "full_name": "Wasim Waiter", "role": "WAITER"},
      "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
      "date": "2026-10-22",
      "start_time": "04:09:00",
      "end_time": "12:09:00",
      "break_minutes": 30,
      "note": "Lunch shift, cover the terrace",
      "starts_at": "2026-10-22T04:09:00+06:00",
      "ends_at": "2026-10-22T12:09:00+06:00",
      "scheduled_minutes": 450,
      "created_at": "2026-10-21T22:20:00.742144Z",
      "updated_at": "2026-10-21T22:20:00.781294Z"
    }
  }
}
```

### Clock Out

`POST /api/attendance/clock-out/` · **Who:** Staff (themselves)

Without an open record: `400` `"You are not clocked in."`. The note is added to the record.

**Request:**

```json
{"note": "Left on time"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Clocked out",
  "data": {
    "id": "23d620f0-9113-474f-a7f5-a2b646af3833",
    "clock_out": "2026-10-21T22:20:00.822372Z",
    "worked_minutes": 0,
    "left_early_minutes": 468,
    "is_open": false,
    "note": "Bus was late\nLeft on time",
    "…": "same fields as the Clock In response"
  }
}
```

### Create Attendance (Manual)

`POST /api/attendance/` · **Who:** Business admin, manager (own branches)

Records of one staff member cannot overlap. `source` is `MANUAL` (clock-in/out records are `SELF`).

**Request:**

```json
{
  "staff_id": "21a5edf7-2179-4110-8eb9-ed96263f9d04",
  "clock_in": "2026-10-20T22:19:38+00:00",
  "clock_out": "2026-10-21T06:19:38+00:00",
  "note": "Forgot to clock in"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `staff_id` | Yes | A staff member you manage. |
| `clock_in` | Yes | Not in the future. |
| `clock_out` | No | After `clock_in`. Empty = still on duty. |
| `shift_id` | No | A shift of the same staff member. |
| `branch_id` | No | Defaults to the shift's or staff member's branch. |
| `note` | Yes | Reason for the manual entry. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "62021704-f4a3-497e-aeb2-71b80f13d40f",
    "source": "MANUAL",
    "clock_in": "2026-10-20T22:19:38Z",
    "clock_out": "2026-10-21T06:19:38Z",
    "worked_minutes": 480,
    "note": "Forgot to clock in",
    "created_by": "manager@example.com",
    "…": "same fields as the Clock In response"
  }
}
```

### List Attendance

`GET /api/attendance/` · **Who:** Business admin, manager, staff (own records), super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `date_from` + `date_to` | Local clock-in dates, both together. |
| `branch_id`, `staff_id` | Filters. |
| `open=true` | Only records still on duty. |
| `mine=true` | Only my records. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "23d620f0-9113-474f-a7f5-a2b646af3833", "…": "same fields as the Clock In response"}]
}
```

### Get Attendance

`GET /api/attendance/{id}/` · **Who:** Business admin, manager, staff (own), super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "62021704-f4a3-497e-aeb2-71b80f13d40f", "…": "same fields as the Clock In response"}
}
```

### Update Attendance (PATCH)

`PATCH /api/attendance/{id}/` · **Who:** Business admin, manager (own branches)

`note` is required on every change. `updated_by` shows who changed it.

**Request:**

```json
{"clock_out": "2026-10-21T07:19:38+00:00", "note": "Stayed late"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "62021704-f4a3-497e-aeb2-71b80f13d40f",
    "clock_out": "2026-10-21T07:19:38Z",
    "note": "Stayed late",
    "…": "same fields as the Clock In response"
  }
}
```

### Update Attendance (PUT)

`PUT /api/attendance/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "staff_id": "21a5edf7-2179-4110-8eb9-ed96263f9d04",
  "clock_in": "2026-10-20T22:19:38+00:00",
  "clock_out": "2026-10-21T07:19:38+00:00",
  "note": "Stayed late"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "62021704-f4a3-497e-aeb2-71b80f13d40f",
    "clock_in": "2026-10-20T22:19:38Z",
    "clock_out": "2026-10-21T07:19:38Z",
    "note": "Stayed late",
    "…": "same fields as the Clock In response"
  }
}
```

### Delete Attendance

`DELETE /api/attendance/{id}/` · **Who:** Business admin, manager (own branches)

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Attendance Summary

`GET /api/attendance/summary/?date_from=2026-10-15&date_to=2026-10-22` · **Who:** Business admin, manager (own branches), super admin (with `branch_id`)

Per staff member for a date range (both dates required, max 93 days). `absent_shifts` are ended shifts without attendance. Optional `branch_id` and `staff_id`.

**Response** `200`:

```json
{
  "success": true,
  "message": "Attendance summary retrieved successfully",
  "data": {
    "date_from": "2026-10-15",
    "date_to": "2026-10-22",
    "staff": [
      {
        "staff": {"id": "21a5edf7-2179-4110-8eb9-ed96263f9d04", "full_name": "Kamal Cook", "role": "KITCHEN"},
        "scheduled_shifts": 0,
        "scheduled_minutes": 0,
        "attended_shifts": 0,
        "absent_shifts": 0,
        "late_count": 0,
        "late_minutes": 0,
        "left_early_count": 0,
        "attendance_records": 1,
        "worked_minutes": 540,
        "on_duty": false
      }
    ]
  }
}
```

## Menu

Business admins manage the menu of their branches. Branch staff can read their branch's menu. Super admins can read all.

- Deletes are soft: deleted records disappear from lists and nested lists, and names/SKUs can be reused at once. Orders keep their own copy of names and prices.
- Unique (case-insensitive, only among records that are not deleted): menu item and variant `sku` per business; variant, addon and modifier group `name` per menu item; modifier option `name` per group; offer `code` per business.
- `slug` is generated from `name`; do not send it. `image` fields accept a file upload (`multipart/form-data`).
- `available_from`/`available_to` (category and item) limit when it can be ordered, in branch local time; a window like `22:00`–`02:00` crosses midnight.

### Create Menu Category

`POST /api/menu-categories/` · **Who:** Business admin

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "name": "Burgers",
  "description": "Beef and chicken burgers",
  "sort_order": 1,
  "is_active": true
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `branch_id` | Yes |  |
| `name` | Yes |  |
| `description`, `image` | No |  |
| `sort_order` | No |  |
| `is_active` | No | Inactive categories cannot be ordered from. |
| `available_from`, `available_to` | No | `HH:MM:SS`. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "8637e0ff-0019-4d2b-89b9-ebc586de3be0",
    "branch": {"id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c", "name": "Gulshan Branch", "…": "Branch object"},
    "name": "Burgers",
    "slug": "burgers",
    "image": null,
    "description": "Beef and chicken burgers",
    "sort_order": 1,
    "is_active": true,
    "available_from": null,
    "available_to": null,
    "created_at": "2026-10-21T22:20:00.887775Z",
    "updated_at": "2026-10-21T22:20:00.887788Z"
  }
}
```

### List Menu Categories

`GET /api/menu-categories/?branch_id=06cc46af-bd32-44d0-8abb-f1a3d0a0353c` · **Who:** Business admin, branch staff, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id` | Filter. |
| `deleted=true` | Business admins: deleted categories (trash). |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "8637e0ff-0019-4d2b-89b9-ebc586de3be0", "…": "same fields as the Create Menu Category response"}]
}
```

### Get Menu Category

`GET /api/menu-categories/{id}/` · **Who:** Business admin, branch staff, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "8637e0ff-0019-4d2b-89b9-ebc586de3be0", "…": "same fields as the Create Menu Category response"}
}
```

### Update Menu Category (PATCH)

`PATCH /api/menu-categories/{id}/` · **Who:** Business admin

**Request:**

```json
{"description": "Grilled burgers"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "8637e0ff-0019-4d2b-89b9-ebc586de3be0",
    "description": "Grilled burgers",
    "…": "same fields as the Create Menu Category response"
  }
}
```

### Update Menu Category (PUT)

`PUT /api/menu-categories/{id}/` · **Who:** Business admin

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "name": "Burgers",
  "description": "Grilled burgers",
  "sort_order": 1,
  "is_active": true
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "8637e0ff-0019-4d2b-89b9-ebc586de3be0",
    "name": "Burgers",
    "description": "Grilled burgers",
    "sort_order": 1,
    "is_active": true,
    "…": "same fields as the Create Menu Category response"
  }
}
```

### Delete Menu Category

`DELETE /api/menu-categories/{id}/` · **Who:** Business admin

Its items are hidden too and come back with it.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Restore Menu Category

`POST /api/menu-categories/{id}/restore/` · **Who:** Business admin

Fails with `400` if an item's SKU has been reused since.

No request body.

**Response** `200`:

```json
{
  "success": true,
  "message": "Restored successfully",
  "data": {"id": "0d60153b-f606-4c13-9d2f-eec6a1ac6f6f", "…": "same fields as the Create Menu Category response"}
}
```

### Create Menu Item

`POST /api/menu-items/` · **Who:** Business admin

Blocked by the plan `products` limit. Add prices with [variants](#create-variant).

**Request:**

```json
{
  "category_id": "8637e0ff-0019-4d2b-89b9-ebc586de3be0",
  "name": "Classic Beef Burger",
  "description": "Beef patty, cheese, lettuce",
  "preparation_time": 15,
  "sku": "BRG-CLASSIC",
  "sort_order": 1,
  "is_available": true,
  "is_active": true,
  "is_featured": true
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `category_id` | Yes |  |
| `name` | Yes |  |
| `sku` | Yes | Unique in the business. |
| `preparation_time` | No | Minutes. |
| `description`, `image`, `sort_order` | No |  |
| `is_available` | No | `false` = sold out today. |
| `is_active` | No | `false` = hidden from ordering. |
| `is_featured` | No |  |
| `available_from`, `available_to` | No | Ordering time window. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "8ea57832-f55c-49bd-8037-0f04478fa085",
    "category": {"id": "8637e0ff-0019-4d2b-89b9-ebc586de3be0", "name": "Burgers", "…": "Menu Category object"},
    "name": "Classic Beef Burger",
    "slug": "classic-beef-burger",
    "description": "Beef patty, cheese, lettuce",
    "image": null,
    "preparation_time": 15,
    "sku": "BRG-CLASSIC",
    "sort_order": 1,
    "is_available": true,
    "is_active": true,
    "is_featured": true,
    "available_from": null,
    "available_to": null,
    "variants": [],
    "addons": [],
    "modifier_groups": [],
    "created_at": "2026-10-21T22:20:00.924836Z",
    "updated_at": "2026-10-21T22:20:00.924849Z"
  }
}
```

### List Menu Items

`GET /api/menu-items/?branch_id=06cc46af-bd32-44d0-8abb-f1a3d0a0353c` · **Who:** Business admin, branch staff, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id`, `category_id` | Filters. |
| `search` | Name, SKU, description. |
| `deleted=true` | Business admins: trash. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "8ea57832-f55c-49bd-8037-0f04478fa085", "…": "same fields as the Create Menu Item response"}]
}
```

### Get Menu Item

`GET /api/menu-items/{id}/` · **Who:** Business admin, branch staff, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "8ea57832-f55c-49bd-8037-0f04478fa085", "…": "same fields as the Create Menu Item response"}
}
```

### Update Menu Item (PATCH)

`PATCH /api/menu-items/{id}/` · **Who:** Business admin

**Request:**

```json
{"preparation_time": 12}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "8ea57832-f55c-49bd-8037-0f04478fa085",
    "preparation_time": 12,
    "…": "same fields as the Create Menu Item response"
  }
}
```

### Update Menu Item (PUT)

`PUT /api/menu-items/{id}/` · **Who:** Business admin

**Request:**

```json
{
  "category_id": "8637e0ff-0019-4d2b-89b9-ebc586de3be0",
  "name": "Classic Beef Burger",
  "description": "Beef patty, cheese, lettuce",
  "preparation_time": 12,
  "sku": "BRG-CLASSIC",
  "sort_order": 1,
  "is_available": true,
  "is_active": true,
  "is_featured": true
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "8ea57832-f55c-49bd-8037-0f04478fa085",
    "name": "Classic Beef Burger",
    "description": "Beef patty, cheese, lettuce",
    "preparation_time": 12,
    "sku": "BRG-CLASSIC",
    "sort_order": 1,
    "is_available": true,
    "is_active": true,
    "is_featured": true,
    "…": "same fields as the Create Menu Item response"
  }
}
```

### Delete Menu Item

`DELETE /api/menu-items/{id}/` · **Who:** Business admin

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### List Deleted Menu Items (Trash)

`GET /api/menu-items/?deleted=true` · **Who:** Business admin

`?deleted=true` works the same on menu categories and combo meals.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "6093a2a2-5632-4bde-bb51-4a043c20a5f7", "…": "same fields as the Create Menu Item response"}]
}
```

### Restore Menu Item

`POST /api/menu-items/{id}/restore/` · **Who:** Business admin

Fails with `400` when its category is deleted (`Restore the category first.`), its SKU was reused, or the `products` limit is reached.

No request body.

**Response** `200`:

```json
{
  "success": true,
  "message": "Restored successfully",
  "data": {
    "id": "6093a2a2-5632-4bde-bb51-4a043c20a5f7",
    "name": "Mango Lassi",
    "sku": "DRK-LASSI",
    "…": "same fields as the Create Menu Item response"
  }
}
```

### Create Variant

`POST /api/menu-item-variants/` · **Who:** Business admin

A menu item is ordered as one of its variants (size, portion).

**Request:**

```json
{
  "food_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
  "name": "Regular",
  "sku": "BRG-CLASSIC-R",
  "base_price": "350.00",
  "is_available": true,
  "is_default": true,
  "sort_order": 1
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `food_item_id` | Yes | Menu item. |
| `name` | Yes |  |
| `sku` | Yes | Unique in the business. |
| `base_price` | Yes |  |
| `discount_price` | No | `final_price` is `discount_price` when set, else `base_price`. |
| `is_default` | No | Used when an order line has no `variant_id`. |
| `is_available`, `sort_order` | No |  |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "f935d909-6701-4fe9-9f17-3fd7b1472a5b",
    "name": "Regular",
    "sku": "BRG-CLASSIC-R",
    "base_price": "350.00",
    "discount_price": null,
    "final_price": "350.00",
    "is_available": true,
    "is_default": true,
    "sort_order": 1,
    "created_at": "2026-10-21T22:20:00.935451Z",
    "updated_at": "2026-10-21T22:20:00.935481Z"
  }
}
```

### List Variants

`GET /api/menu-item-variants/?food_item_id=8ea57832-f55c-49bd-8037-0f04478fa085` · **Who:** Business admin, branch staff, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `food_item_id` | Filter by menu item. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "f935d909-6701-4fe9-9f17-3fd7b1472a5b", "…": "same fields as the Create Variant response"}]
}
```

### Get Variant

`GET /api/menu-item-variants/{id}/` · **Who:** Business admin, branch staff, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "f935d909-6701-4fe9-9f17-3fd7b1472a5b", "…": "same fields as the Create Variant response"}
}
```

### Update Variant (PATCH)

`PATCH /api/menu-item-variants/{id}/` · **Who:** Business admin

**Request:**

```json
{"discount_price": "470.00"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "faac43c8-531f-4cf4-958c-fe29e72ba592",
    "discount_price": "470.00",
    "…": "same fields as the Create Variant response"
  }
}
```

### Update Variant (PUT)

`PUT /api/menu-item-variants/{id}/` · **Who:** Business admin

**Request:**

```json
{
  "food_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
  "name": "Double",
  "sku": "BRG-CLASSIC-D",
  "base_price": "520.00",
  "discount_price": "470.00",
  "is_available": true,
  "is_default": false,
  "sort_order": 2
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "faac43c8-531f-4cf4-958c-fe29e72ba592",
    "name": "Double",
    "sku": "BRG-CLASSIC-D",
    "base_price": "520.00",
    "discount_price": "470.00",
    "is_available": true,
    "is_default": false,
    "sort_order": 2,
    "…": "same fields as the Create Variant response"
  }
}
```

### Delete Variant

`DELETE /api/menu-item-variants/{id}/` · **Who:** Business admin

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Addon

`POST /api/menu-item-addons/` · **Who:** Business admin

**Request:**

```json
{
  "food_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
  "name": "Extra Cheese",
  "price": "40.00",
  "max_quantity": 2,
  "sort_order": 1
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `food_item_id` | Yes |  |
| `name` | Yes |  |
| `price` | Yes |  |
| `max_quantity`, `is_available`, `sort_order` | No |  |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "0c71bf99-efdc-4fca-95e1-9ed2e1b14ba4",
    "name": "Extra Cheese",
    "price": "40.00",
    "max_quantity": 2,
    "is_available": true,
    "sort_order": 1,
    "created_at": "2026-10-21T22:20:00.945813Z",
    "updated_at": "2026-10-21T22:20:00.945826Z"
  }
}
```

### List Addons

`GET /api/menu-item-addons/?food_item_id=8ea57832-f55c-49bd-8037-0f04478fa085` · **Who:** Business admin, branch staff, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `food_item_id` | Filter by menu item. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "0c71bf99-efdc-4fca-95e1-9ed2e1b14ba4", "…": "same fields as the Create Addon response"}]
}
```

### Get Addon

`GET /api/menu-item-addons/{id}/` · **Who:** Business admin, branch staff, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "0c71bf99-efdc-4fca-95e1-9ed2e1b14ba4", "…": "same fields as the Create Addon response"}
}
```

### Update Addon (PATCH)

`PATCH /api/menu-item-addons/{id}/` · **Who:** Business admin

**Request:**

```json
{"price": "45.00"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {"id": "0c71bf99-efdc-4fca-95e1-9ed2e1b14ba4", "price": "45.00", "…": "same fields as the Create Addon response"}
}
```

### Update Addon (PUT)

`PUT /api/menu-item-addons/{id}/` · **Who:** Business admin

**Request:**

```json
{
  "food_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
  "name": "Extra Cheese",
  "price": "40.00",
  "max_quantity": 2,
  "is_available": true,
  "sort_order": 1
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "0c71bf99-efdc-4fca-95e1-9ed2e1b14ba4",
    "name": "Extra Cheese",
    "price": "40.00",
    "max_quantity": 2,
    "is_available": true,
    "sort_order": 1,
    "…": "same fields as the Create Addon response"
  }
}
```

### Delete Addon

`DELETE /api/menu-item-addons/{id}/` · **Who:** Business admin

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Modifier Group

`POST /api/modifier-groups/` · **Who:** Business admin

Choices for an item, e.g. spice level.

**Request:**

```json
{
  "food_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
  "name": "Spice level",
  "is_required": true,
  "min_select": 1,
  "max_select": 1,
  "sort_order": 1
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `food_item_id` | Yes |  |
| `name` | Yes |  |
| `is_required` | No | At least one option must be chosen (defaults are used if none is sent). |
| `min_select`, `max_select` | No | `max_select: 0` = no limit. `min_select` ≤ `max_select`. |
| `sort_order` | No |  |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "45bedc85-d8b9-4760-90ff-d9bfafc52d5e",
    "name": "Spice level",
    "is_required": true,
    "min_select": 1,
    "max_select": 1,
    "sort_order": 1,
    "options": [],
    "created_at": "2026-10-21T22:20:00.950687Z",
    "updated_at": "2026-10-21T22:20:00.950700Z"
  }
}
```

### List Modifier Groups

`GET /api/modifier-groups/?food_item_id=8ea57832-f55c-49bd-8037-0f04478fa085` · **Who:** Business admin, branch staff, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `food_item_id` | Filter. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "45bedc85-d8b9-4760-90ff-d9bfafc52d5e", "…": "same fields as the Create Modifier Group response"}]
}
```

### Get Modifier Group

`GET /api/modifier-groups/{id}/` · **Who:** Business admin, branch staff, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "45bedc85-d8b9-4760-90ff-d9bfafc52d5e", "…": "same fields as the Create Modifier Group response"}
}
```

### Update Modifier Group (PATCH)

`PATCH /api/modifier-groups/{id}/` · **Who:** Business admin

**Request:**

```json
{"sort_order": 2}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "45bedc85-d8b9-4760-90ff-d9bfafc52d5e",
    "sort_order": 2,
    "…": "same fields as the Create Modifier Group response"
  }
}
```

### Update Modifier Group (PUT)

`PUT /api/modifier-groups/{id}/` · **Who:** Business admin

**Request:**

```json
{
  "food_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
  "name": "Spice level",
  "is_required": true,
  "min_select": 1,
  "max_select": 1,
  "sort_order": 1
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "45bedc85-d8b9-4760-90ff-d9bfafc52d5e",
    "name": "Spice level",
    "is_required": true,
    "min_select": 1,
    "max_select": 1,
    "sort_order": 1,
    "…": "same fields as the Create Modifier Group response"
  }
}
```

### Delete Modifier Group

`DELETE /api/modifier-groups/{id}/` · **Who:** Business admin

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Modifier Option

`POST /api/modifier-options/` · **Who:** Business admin

**Request:**

```json
{
  "group_id": "45bedc85-d8b9-4760-90ff-d9bfafc52d5e",
  "name": "Medium",
  "extra_price": "0.00",
  "is_default": true,
  "sort_order": 1
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `group_id` | Yes |  |
| `name` | Yes |  |
| `extra_price` | No | Added to the line price. |
| `is_default` | No | Chosen automatically when the group is required and nothing is sent. |
| `is_available`, `sort_order` | No |  |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "10c1031d-0cd2-44cd-87f1-fac90e0f225d",
    "name": "Medium",
    "extra_price": "0.00",
    "is_default": true,
    "is_available": true,
    "sort_order": 1,
    "created_at": "2026-10-21T22:20:00.957543Z",
    "updated_at": "2026-10-21T22:20:00.957573Z"
  }
}
```

### List Modifier Options

`GET /api/modifier-options/?group_id=45bedc85-d8b9-4760-90ff-d9bfafc52d5e` · **Who:** Business admin, branch staff, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `group_id` | Filter. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "10c1031d-0cd2-44cd-87f1-fac90e0f225d", "…": "same fields as the Create Modifier Option response"}]
}
```

### Get Modifier Option

`GET /api/modifier-options/{id}/` · **Who:** Business admin, branch staff, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "10c1031d-0cd2-44cd-87f1-fac90e0f225d", "…": "same fields as the Create Modifier Option response"}
}
```

### Update Modifier Option (PATCH)

`PATCH /api/modifier-options/{id}/` · **Who:** Business admin

**Request:**

```json
{"extra_price": "15.00"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "6bb96086-7205-4c44-8ffa-6fbf0daec867",
    "extra_price": "15.00",
    "…": "same fields as the Create Modifier Option response"
  }
}
```

### Update Modifier Option (PUT)

`PUT /api/modifier-options/{id}/` · **Who:** Business admin

**Request:**

```json
{
  "group_id": "45bedc85-d8b9-4760-90ff-d9bfafc52d5e",
  "name": "Hot",
  "extra_price": "10.00",
  "is_default": false,
  "is_available": true,
  "sort_order": 2
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "6bb96086-7205-4c44-8ffa-6fbf0daec867",
    "name": "Hot",
    "extra_price": "10.00",
    "is_default": false,
    "is_available": true,
    "sort_order": 2,
    "…": "same fields as the Create Modifier Option response"
  }
}
```

### Delete Modifier Option

`DELETE /api/modifier-options/{id}/` · **Who:** Business admin

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Combo Meal

`POST /api/combo-meals/` · **Who:** Business admin

A set of items sold for `combo_price`. Add the items with [Create Combo Item](#create-combo-item).

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "name": "Burger Meal",
  "description": "Classic burger with a cola",
  "combo_price": "380.00",
  "is_available": true,
  "is_active": true,
  "is_featured": false,
  "valid_from": "2026-10-20T22:19:38.001178+00:00",
  "valid_to": "2027-01-19T22:19:38.001178+00:00",
  "sort_order": 1
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `branch_id` | Yes |  |
| `name` | Yes |  |
| `combo_price` | Yes |  |
| `valid_from`, `valid_to` | No | Orderable only inside this window. |
| `is_available`, `is_active`, `is_featured`, `description`, `image`, `sort_order` | No |  |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "2f89c387-020c-43ca-aa36-fc54ce6f1027",
    "branch": {"id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c", "name": "Gulshan Branch", "…": "Branch object"},
    "name": "Burger Meal",
    "slug": "burger-meal",
    "description": "Classic burger with a cola",
    "image": null,
    "combo_price": "380.00",
    "is_available": true,
    "is_active": true,
    "is_featured": false,
    "valid_from": "2026-10-20T22:19:38.001178Z",
    "valid_to": "2027-01-19T22:19:38.001178Z",
    "sort_order": 1,
    "items": [],
    "created_at": "2026-10-21T22:20:01.125772Z",
    "updated_at": "2026-10-21T22:20:01.125784Z"
  }
}
```

### List Combo Meals

`GET /api/combo-meals/?branch_id=06cc46af-bd32-44d0-8abb-f1a3d0a0353c` · **Who:** Business admin, branch staff, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id` | Filter. |
| `deleted=true` | Business admins: trash. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "2f89c387-020c-43ca-aa36-fc54ce6f1027", "…": "same fields as the Create Combo Meal response"}]
}
```

### Get Combo Meal

`GET /api/combo-meals/{id}/` · **Who:** Business admin, branch staff, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "2f89c387-020c-43ca-aa36-fc54ce6f1027", "…": "same fields as the Create Combo Meal response"}
}
```

### Update Combo Meal (PATCH)

`PATCH /api/combo-meals/{id}/` · **Who:** Business admin

**Request:**

```json
{"combo_price": "370.00"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "2f89c387-020c-43ca-aa36-fc54ce6f1027",
    "combo_price": "370.00",
    "…": "same fields as the Create Combo Meal response"
  }
}
```

### Update Combo Meal (PUT)

`PUT /api/combo-meals/{id}/` · **Who:** Business admin

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "name": "Burger Meal",
  "description": "Classic burger with a cola",
  "combo_price": "380.00",
  "is_available": true,
  "is_active": true,
  "is_featured": false,
  "valid_from": "2026-10-20T22:19:38.001178+00:00",
  "valid_to": "2027-01-19T22:19:38.001178+00:00",
  "sort_order": 1
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "2f89c387-020c-43ca-aa36-fc54ce6f1027",
    "name": "Burger Meal",
    "description": "Classic burger with a cola",
    "combo_price": "380.00",
    "is_available": true,
    "is_active": true,
    "is_featured": false,
    "valid_from": "2026-10-20T22:19:38.001178Z",
    "valid_to": "2027-01-19T22:19:38.001178Z",
    "sort_order": 1,
    "…": "same fields as the Create Combo Meal response"
  }
}
```

### Delete Combo Meal

`DELETE /api/combo-meals/{id}/` · **Who:** Business admin

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Restore Combo Meal

`POST /api/combo-meals/{id}/restore/` · **Who:** Business admin

No request body.

**Response** `200`:

```json
{
  "success": true,
  "message": "Restored successfully",
  "data": {"id": "760b04d1-971a-4e49-841f-595d27a9fd9f", "…": "same fields as the Create Combo Meal response"}
}
```

### Create Combo Item

`POST /api/combo-items/` · **Who:** Business admin

**Request:**

```json
{
  "combo_id": "2f89c387-020c-43ca-aa36-fc54ce6f1027",
  "menu_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
  "variant_id": "f935d909-6701-4fe9-9f17-3fd7b1472a5b",
  "quantity": 1
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `combo_id` | Yes |  |
| `menu_item_id` | Yes | Same branch as the combo. |
| `variant_id` | No | A variant of that item. |
| `quantity` | No | Default 1. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "7d56aa64-02f2-41a1-8160-0810ad6ba137",
    "quantity": 1,
    "is_swappable": false,
    "sort_order": 0,
    "created_at": "2026-10-21T22:20:01.135592Z",
    "updated_at": "2026-10-21T22:20:01.135604Z"
  }
}
```

### List Combo Items

`GET /api/combo-items/?combo_id=2f89c387-020c-43ca-aa36-fc54ce6f1027` · **Who:** Business admin, branch staff, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `combo_id` | Filter. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [
    {
      "id": "7d56aa64-02f2-41a1-8160-0810ad6ba137",
      "menu_item": {"id": "8ea57832-f55c-49bd-8037-0f04478fa085", "name": "Classic Beef Burger", "…": "Menu Item object"},
      "variant": {
        "id": "f935d909-6701-4fe9-9f17-3fd7b1472a5b",
        "name": "Regular",
        "sku": "BRG-CLASSIC-R",
        "base_price": "350.00",
        "discount_price": null,
        "final_price": "350.00",
        "is_available": true,
        "is_default": true,
        "sort_order": 1,
        "created_at": "2026-10-21T22:20:00.935451Z",
        "updated_at": "2026-10-21T22:20:00.935481Z"
      },
      "quantity": 1,
      "is_swappable": false,
      "sort_order": 0,
      "created_at": "2026-10-21T22:20:01.135592Z",
      "updated_at": "2026-10-21T22:20:01.135604Z"
    }
  ]
}
```

### Get Combo Item

`GET /api/combo-items/{id}/` · **Who:** Business admin, branch staff, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "7d56aa64-02f2-41a1-8160-0810ad6ba137", "…": "same fields as the List Combo Items response"}
}
```

### Update Combo Item (PATCH)

`PATCH /api/combo-items/{id}/` · **Who:** Business admin

**Request:**

```json
{"quantity": 2}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {"id": "77c5c986-fe4f-47f9-a0c7-2e294f8a33f3", "quantity": 2, "…": "same fields as the Create Combo Item response"}
}
```

### Update Combo Item (PUT)

`PUT /api/combo-items/{id}/` · **Who:** Business admin

**Request:**

```json
{
  "combo_id": "2f89c387-020c-43ca-aa36-fc54ce6f1027",
  "menu_item_id": "0f353df3-3aa7-410b-bf7c-388e730d97dd",
  "variant_id": "ab1380ed-d463-4c57-9dc3-a39e1a37b36b",
  "quantity": 1
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {"id": "77c5c986-fe4f-47f9-a0c7-2e294f8a33f3", "quantity": 1, "…": "same fields as the Create Combo Item response"}
}
```

### Delete Combo Item

`DELETE /api/combo-items/{id}/` · **Who:** Business admin

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Offer

`POST /api/offers/` · **Who:** Business admin

Applied to an order with `offer_code` or `offer_id` (see [Create Order](#create-order)).

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "title": "Burger Week",
  "code": "BURGER10",
  "discount_type": "percent",
  "discount_value": "10.00",
  "min_order_amount": "300.00",
  "max_discount": "100.00",
  "applies_to_item_ids": [],
  "applies_to_category_ids": ["8637e0ff-0019-4d2b-89b9-ebc586de3be0"],
  "start_at": "2026-10-20T22:19:38.001178+00:00",
  "end_at": "2026-11-20T22:19:38.001178+00:00",
  "is_active": true
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `branch_id` | Yes |  |
| `title` | Yes |  |
| `code` | No | Unique in the business. |
| `discount_type` | Yes | `percent` or `flat`. |
| `discount_value` | Yes |  |
| `min_order_amount` | No | Checked against the order subtotal. |
| `max_discount` | No | Cap for `percent` offers. |
| `applies_to_item_ids`, `applies_to_category_ids` | No | Restrict to these items/categories. Empty = whole order. |
| `start_at`, `end_at` | Yes |  |
| `is_active` | No |  |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "53fbe9fc-8df3-477f-81c6-2fa70baa5350",
    "branch": {"id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c", "name": "Gulshan Branch", "…": "Branch object"},
    "title": "Burger Week",
    "code": "BURGER10",
    "discount_type": "percent",
    "discount_value": "10.00",
    "min_order_amount": "300.00",
    "max_discount": "100.00",
    "applies_to_items": [],
    "applies_to_categories": [{"id": "8637e0ff-0019-4d2b-89b9-ebc586de3be0", "name": "Burgers", "…": "Menu Category object"}],
    "start_at": "2026-10-20T22:19:38.001178Z",
    "end_at": "2026-11-20T22:19:38.001178Z",
    "is_active": true,
    "created_at": "2026-10-21T22:20:01.360991Z",
    "updated_at": "2026-10-21T22:20:01.361002Z"
  }
}
```

### List Offers

`GET /api/offers/?branch_id=06cc46af-bd32-44d0-8abb-f1a3d0a0353c` · **Who:** Business admin, branch staff, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id` | Filter. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "53fbe9fc-8df3-477f-81c6-2fa70baa5350", "…": "same fields as the Create Offer response"}]
}
```

### Get Offer

`GET /api/offers/{id}/` · **Who:** Business admin, branch staff, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "53fbe9fc-8df3-477f-81c6-2fa70baa5350", "…": "same fields as the Create Offer response"}
}
```

### Update Offer (PATCH)

`PATCH /api/offers/{id}/` · **Who:** Business admin

**Request:**

```json
{"max_discount": "120.00"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "53fbe9fc-8df3-477f-81c6-2fa70baa5350",
    "max_discount": "120.00",
    "…": "same fields as the Create Offer response"
  }
}
```

### Update Offer (PUT)

`PUT /api/offers/{id}/` · **Who:** Business admin

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "title": "Burger Week",
  "code": "BURGER10",
  "discount_type": "percent",
  "discount_value": "10.00",
  "min_order_amount": "300.00",
  "max_discount": "100.00",
  "applies_to_item_ids": [],
  "applies_to_category_ids": ["8637e0ff-0019-4d2b-89b9-ebc586de3be0"],
  "start_at": "2026-10-20T22:19:38.001178+00:00",
  "end_at": "2026-11-20T22:19:38.001178+00:00",
  "is_active": true
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "53fbe9fc-8df3-477f-81c6-2fa70baa5350",
    "title": "Burger Week",
    "code": "BURGER10",
    "discount_type": "percent",
    "discount_value": "10.00",
    "min_order_amount": "300.00",
    "max_discount": "100.00",
    "start_at": "2026-10-20T22:19:38.001178Z",
    "end_at": "2026-11-20T22:19:38.001178Z",
    "is_active": true,
    "…": "same fields as the Create Offer response"
  }
}
```

### Delete Offer

`DELETE /api/offers/{id}/` · **Who:** Business admin

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Inventory

Ingredients, purchasing and stock. Records belong to the business; branch staff only see their own branch's stock and documents. Super admins can read.

- Stock is per warehouse. Every change is recorded as a [stock movement](#list-stock-movements).
- Orders take recipe ingredients from the branch's default sale warehouse automatically (`SALE`), and give them back when items are cancelled, edited or the order is deleted (`SALE_RETURN`). If stock is short the order fails with `400` `{"items": ["Insufficient stock for: Beef mince (needs 0.300, available 0.100)."]}`.
- Goods received, consumption, wastage and stock adjustments cannot be edited or deleted; completed transfers cannot be changed. Correct mistakes with a [stock adjustment](#create-stock-adjustment).
- When stock drops to an ingredient's `reorder_level`, the owner, branch manager and warehouse incharge get one email.
- Numbers are generated per business and day: `PUR-…`, `GRN-…`, `TRF-…`, `SPY-…`.

### Create Ingredient Unit

`POST /api/ingredient-units/` · **Who:** Business admin, branch staff

**Request:**

```json
{"name": "Kilogram", "short_name": "kg", "status": "active"}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "0b2b182e-5510-460f-882a-2c0964940f19",
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "name": "Kilogram",
    "short_name": "kg",
    "status": "active",
    "created_at": "2026-10-21T22:20:01.558295Z",
    "updated_at": "2026-10-21T22:20:01.558307Z"
  }
}
```

### List Ingredient Units

`GET /api/ingredient-units/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "0b2b182e-5510-460f-882a-2c0964940f19", "…": "same fields as the Create Ingredient Unit response"}]
}
```

### Get Ingredient Unit

`GET /api/ingredient-units/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "0b2b182e-5510-460f-882a-2c0964940f19", "…": "same fields as the Create Ingredient Unit response"}
}
```

### Update Ingredient Unit (PATCH)

`PATCH /api/ingredient-units/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{"name": "Pieces"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "fb2bebaa-79ba-40dd-955a-d4dec5497831",
    "name": "Pieces",
    "…": "same fields as the Create Ingredient Unit response"
  }
}
```

### Update Ingredient Unit (PUT)

`PUT /api/ingredient-units/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{"name": "Piece", "short_name": "pc", "status": "active"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "fb2bebaa-79ba-40dd-955a-d4dec5497831",
    "name": "Piece",
    "short_name": "pc",
    "status": "active",
    "…": "same fields as the Create Ingredient Unit response"
  }
}
```

### Delete Ingredient Unit

`DELETE /api/ingredient-units/{id}/` · **Who:** Business admin, branch staff

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Supplier

`POST /api/suppliers/` · **Who:** Business admin, branch staff

Blocked by the plan `suppliers` limit. `current_balance` is calculated: `opening_balance` + confirmed purchase orders − completed payments. Negative means the supplier owes you.

**Request:**

```json
{
  "name": "Fresh Meat Co.",
  "contact_person": "Rahim",
  "email": "meat@example.com",
  "phone": "01900000001",
  "address": "Kawran Bazar, Dhaka",
  "tax_number": "BIN-123",
  "opening_balance": "0.00",
  "status": "active"
}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "2e3e6ac1-82d6-4b05-a559-776102374163",
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "name": "Fresh Meat Co.",
    "contact_person": "Rahim",
    "email": "meat@example.com",
    "phone": "01900000001",
    "address": "Kawran Bazar, Dhaka",
    "tax_number": "BIN-123",
    "opening_balance": "0.00",
    "current_balance": "0.00",
    "status": "active",
    "created_at": "2026-10-21T22:20:01.587853Z",
    "updated_at": "2026-10-21T22:20:01.587867Z"
  }
}
```

### List Suppliers

`GET /api/suppliers/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "2e3e6ac1-82d6-4b05-a559-776102374163", "…": "same fields as the Create Supplier response"}]
}
```

### Get Supplier

`GET /api/suppliers/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "2e3e6ac1-82d6-4b05-a559-776102374163", "…": "same fields as the Create Supplier response"}
}
```

### Update Supplier (PATCH)

`PATCH /api/suppliers/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{"phone": "01900000002"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "2e3e6ac1-82d6-4b05-a559-776102374163",
    "phone": "01900000002",
    "…": "same fields as the Create Supplier response"
  }
}
```

### Update Supplier (PUT)

`PUT /api/suppliers/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{
  "name": "Fresh Meat Co.",
  "contact_person": "Rahim",
  "email": "meat@example.com",
  "phone": "01900000002",
  "address": "Kawran Bazar, Dhaka",
  "tax_number": "BIN-123",
  "opening_balance": "0.00",
  "status": "active"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "2e3e6ac1-82d6-4b05-a559-776102374163",
    "name": "Fresh Meat Co.",
    "contact_person": "Rahim",
    "email": "meat@example.com",
    "phone": "01900000002",
    "address": "Kawran Bazar, Dhaka",
    "tax_number": "BIN-123",
    "opening_balance": "0.00",
    "status": "active",
    "…": "same fields as the Create Supplier response"
  }
}
```

### Delete Supplier

`DELETE /api/suppliers/{id}/` · **Who:** Business admin, branch staff

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Supplier Statement

`GET /api/suppliers/{id}/statement/?date_from=2026-09-22&date_to=2026-10-22` · **Who:** Business admin, manager, inventory manager

Purchases and payments with a running balance. Dates optional; `opening_balance` is the balance at the start of `date_from`. Void payments and draft/cancelled orders are not listed.

**Response** `200`:

```json
{
  "success": true,
  "message": "Supplier statement retrieved successfully",
  "data": {
    "supplier": {"id": "2e3e6ac1-82d6-4b05-a559-776102374163", "name": "Fresh Meat Co."},
    "date_from": "2026-09-22",
    "date_to": "2026-10-22",
    "opening_balance": "0.00",
    "total_purchases": "9600.00",
    "total_payments": "5000.00",
    "closing_balance": "4600.00",
    "entries": [
      {
        "date": "2026-10-22",
        "type": "PURCHASE",
        "reference": "PUR-20261022-0001",
        "purchase_order_id": "d8390aa1-0fdd-4e0b-8e4f-3179d61a5a69",
        "debit": "9600.00",
        "credit": "0.00",
        "balance": "9600.00"
      }
    ]
  }
}
```

### Create Ingredient Category

`POST /api/ingredient-categories/` · **Who:** Business admin, branch staff

**Request:**

```json
{"name": "Meat", "description": "Fresh and frozen meat", "status": "active"}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "559b048d-903f-4b22-b370-c09d2a9e3cf7",
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "name": "Meat",
    "description": "Fresh and frozen meat",
    "status": "active",
    "created_at": "2026-10-21T22:20:01.620106Z",
    "updated_at": "2026-10-21T22:20:01.620119Z"
  }
}
```

### List Ingredient Categories

`GET /api/ingredient-categories/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "559b048d-903f-4b22-b370-c09d2a9e3cf7", "…": "same fields as the Create Ingredient Category response"}]
}
```

### Get Ingredient Category

`GET /api/ingredient-categories/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "559b048d-903f-4b22-b370-c09d2a9e3cf7", "…": "same fields as the Create Ingredient Category response"}
}
```

### Update Ingredient Category (PATCH)

`PATCH /api/ingredient-categories/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{"description": "Beef and chicken"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "559b048d-903f-4b22-b370-c09d2a9e3cf7",
    "description": "Beef and chicken",
    "…": "same fields as the Create Ingredient Category response"
  }
}
```

### Update Ingredient Category (PUT)

`PUT /api/ingredient-categories/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{"name": "Meat", "description": "Beef and chicken", "status": "active"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "559b048d-903f-4b22-b370-c09d2a9e3cf7",
    "name": "Meat",
    "description": "Beef and chicken",
    "status": "active",
    "…": "same fields as the Create Ingredient Category response"
  }
}
```

### Delete Ingredient Category

`DELETE /api/ingredient-categories/{id}/` · **Who:** Business admin, branch staff

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Ingredient

`POST /api/ingredients/` · **Who:** Business admin, branch staff

**Request:**

```json
{
  "category_id": "559b048d-903f-4b22-b370-c09d2a9e3cf7",
  "unit_id": "0b2b182e-5510-460f-882a-2c0964940f19",
  "name": "Beef mince",
  "sku": "ING-BEEF",
  "cost_per_unit": "800.00",
  "reorder_level": "2.000",
  "is_perishable": true,
  "status": "active"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `category_id`, `unit_id` | Yes |  |
| `name` | Yes |  |
| `sku` | Yes | Unique in the business. |
| `cost_per_unit` | No | Used when stock is added without a price. |
| `reorder_level` | No | Low-stock threshold; `0` = never low. |
| `is_perishable`, `status` | No |  |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "category_id": "559b048d-903f-4b22-b370-c09d2a9e3cf7",
    "unit": {
      "id": "0b2b182e-5510-460f-882a-2c0964940f19",
      "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
      "name": "Kilogram",
      "short_name": "kg",
      "status": "active",
      "created_at": "2026-10-21T22:20:01.558295Z",
      "updated_at": "2026-10-21T22:20:01.558307Z"
    },
    "unit_id": "0b2b182e-5510-460f-882a-2c0964940f19",
    "name": "Beef mince",
    "sku": "ING-BEEF",
    "cost_per_unit": "800.00",
    "reorder_level": "2.000",
    "is_perishable": true,
    "status": "active",
    "created_at": "2026-10-21T22:20:01.645994Z",
    "updated_at": "2026-10-21T22:20:01.646007Z"
  }
}
```

### List Ingredients

`GET /api/ingredients/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "ac394742-8bfa-4041-bfed-39cf0ef692f6", "…": "same fields as the Create Ingredient response"}]
}
```

### Get Ingredient

`GET /api/ingredients/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "ac394742-8bfa-4041-bfed-39cf0ef692f6", "…": "same fields as the Create Ingredient response"}
}
```

### Update Ingredient (PATCH)

`PATCH /api/ingredients/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{"reorder_level": "30.000"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "2c2adc95-c7ad-4c7e-9921-f15aeb334d51",
    "reorder_level": "30.000",
    "…": "same fields as the Create Ingredient response"
  }
}
```

### Update Ingredient (PUT)

`PUT /api/ingredients/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{
  "category_id": "559b048d-903f-4b22-b370-c09d2a9e3cf7",
  "unit_id": "fb2bebaa-79ba-40dd-955a-d4dec5497831",
  "name": "Burger bun",
  "sku": "ING-BUN",
  "cost_per_unit": "15.00",
  "reorder_level": "30.000",
  "is_perishable": true,
  "status": "active"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "2c2adc95-c7ad-4c7e-9921-f15aeb334d51",
    "category_id": "559b048d-903f-4b22-b370-c09d2a9e3cf7",
    "unit_id": "fb2bebaa-79ba-40dd-955a-d4dec5497831",
    "name": "Burger bun",
    "sku": "ING-BUN",
    "cost_per_unit": "15.00",
    "reorder_level": "30.000",
    "is_perishable": true,
    "status": "active",
    "…": "same fields as the Create Ingredient response"
  }
}
```

### Delete Ingredient

`DELETE /api/ingredients/{id}/` · **Who:** Business admin, branch staff

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Recipe Ingredient

`POST /api/recipe-ingredients/` · **Who:** Business admin, branch staff

How much of an ingredient one unit of a menu item uses.

**Request:**

```json
{
  "menu_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
  "variant_id": null,
  "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
  "quantity": "0.150",
  "note": "150 g patty"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `menu_item_id` | Yes |  |
| `variant_id` | No | Empty = all variants; set = only that variant (added to the shared lines). |
| `ingredient_id` | Yes | Once per item/variant. |
| `quantity` | Yes | Greater than 0, in the ingredient's unit. |
| `note` | No |  |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "c6ba6872-779d-4cc6-a738-cd05ac7a64c9",
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "menu_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
    "menu_item_name": "Classic Beef Burger",
    "variant_id": null,
    "variant_name": null,
    "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
    "ingredient": {"id": "ac394742-8bfa-4041-bfed-39cf0ef692f6", "name": "Beef mince", "…": "Ingredient object"},
    "quantity": "0.150",
    "note": "150 g patty",
    "created_at": "2026-10-21T22:20:01.690403Z",
    "updated_at": "2026-10-21T22:20:01.690419Z"
  }
}
```

### List Recipe Ingredients

`GET /api/recipe-ingredients/?menu_item_id=8ea57832-f55c-49bd-8037-0f04478fa085` · **Who:** Business admin, branch staff

Query parameters:

| Name | Notes |
| --- | --- |
| `menu_item_id`, `variant_id`, `ingredient_id`, `branch_id` | Filters. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "c6ba6872-779d-4cc6-a738-cd05ac7a64c9", "…": "same fields as the Create Recipe Ingredient response"}]
}
```

### Get Recipe Ingredient

`GET /api/recipe-ingredients/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "c6ba6872-779d-4cc6-a738-cd05ac7a64c9", "…": "same fields as the Create Recipe Ingredient response"}
}
```

### Update Recipe Ingredient (PATCH)

`PATCH /api/recipe-ingredients/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{"note": "One 150 g patty"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "c6ba6872-779d-4cc6-a738-cd05ac7a64c9",
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "menu_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
    "menu_item_name": "Classic Beef Burger",
    "variant_id": null,
    "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
    "ingredient": {"id": "ac394742-8bfa-4041-bfed-39cf0ef692f6", "name": "Beef mince", "…": "Ingredient object"},
    "quantity": "0.150",
    "note": "One 150 g patty",
    "created_at": "2026-10-21T22:20:01.690403Z",
    "updated_at": "2026-10-21T22:20:01.716747Z"
  }
}
```

### Update Recipe Ingredient (PUT)

`PUT /api/recipe-ingredients/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{
  "menu_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
  "variant_id": null,
  "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
  "quantity": "0.150",
  "note": "One 150 g patty"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "c6ba6872-779d-4cc6-a738-cd05ac7a64c9",
    "menu_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
    "variant_id": null,
    "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
    "quantity": "0.150",
    "note": "One 150 g patty",
    "…": "same fields as the Create Recipe Ingredient response"
  }
}
```

### Delete Recipe Ingredient

`DELETE /api/recipe-ingredients/{id}/` · **Who:** Business admin, branch staff

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Purchase Order

`POST /api/purchase-orders/` · **Who:** Business admin, branch staff

Blocked by the monthly `purchase_orders` limit.

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
  "supplier_id": "2e3e6ac1-82d6-4b05-a559-776102374163",
  "purchase_date": "2026-10-22",
  "expected_delivery_date": "2026-10-23",
  "status": "ORDERED",
  "discount_amount": "0.00",
  "tax_amount": "0.00",
  "shipping_charge": "100.00",
  "notes": "Weekly meat order",
  "items": [
    {
      "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
      "quantity": "10.000",
      "unit_price": "800.00",
      "note": "Fresh"
    },
    {"ingredient_id": "2c2adc95-c7ad-4c7e-9921-f15aeb334d51", "quantity": "100.000", "unit_price": "15.00"}
  ]
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `branch_id`, `warehouse_id`, `supplier_id` | Yes | The warehouse must be in the branch. |
| `status` | No | `DRAFT`, `ORDERED`, `PARTIAL_RECEIVED`, `RECEIVED`, `CANCELLED`. Only `ORDERED`/`PARTIAL_RECEIVED`/`RECEIVED` count as owed. |
| `purchase_date`, `expected_delivery_date` | No | Default today (business time zone). |
| `discount_amount`, `tax_amount`, `shipping_charge` | No | `payable_amount` = subtotal − discount + tax + shipping. |
| `paid_amount` | No | Create only: recorded as an `OTHER` supplier payment. Later payments use [supplier payments](#create-supplier-payment). |
| `items[]` | Yes | `ingredient_id`, `quantity`, `unit_price`, `note`. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "d8390aa1-0fdd-4e0b-8e4f-3179d61a5a69",
    "business": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "purchase_number": "PUR-20261022-0001",
    "branch": {
      "id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
      "name": "Gulshan Branch",
      "address": "42 Food Street, Dhaka",
      "phone_number": "01700000010",
      "status": "active",
      "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
      "business_name": "Demo Restaurant"
    },
    "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "warehouse": {"id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc", "name": "Gulshan Main Store", "…": "Warehouse object"},
    "warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
    "supplier": {
      "id": "2e3e6ac1-82d6-4b05-a559-776102374163",
      "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
      "name": "Fresh Meat Co.",
      "contact_person": "Rahim",
      "email": "meat@example.com",
      "phone": "01900000002",
      "address": "Kawran Bazar, Dhaka",
      "tax_number": "BIN-123",
      "opening_balance": "0.00",
      "current_balance": "0.00",
      "status": "active",
      "created_at": "2026-10-21T22:20:01.587853Z",
      "updated_at": "2026-10-21T22:20:01.607343Z"
    },
    "supplier_id": "2e3e6ac1-82d6-4b05-a559-776102374163",
    "purchase_date": "2026-10-22",
    "expected_delivery_date": "2026-10-23",
    "status": "ORDERED",
    "subtotal": "9500.00",
    "discount_amount": "0.00",
    "tax_amount": "0.00",
    "shipping_charge": "100.00",
    "paid_amount": "0.00",
    "payable_amount": "9600.00",
    "payment_status": "UNPAID",
    "notes": "Weekly meat order",
    "items": [
      {
        "id": "6431f41a-a5f7-4faf-86cc-cce916f2dd45",
        "ingredient": {"id": "ac394742-8bfa-4041-bfed-39cf0ef692f6", "name": "Beef mince", "…": "Ingredient object"},
        "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
        "quantity": "10.000",
        "unit_price": "800.00",
        "total_price": "8000.00",
        "received_quantity": "0.000",
        "note": "Fresh",
        "created_at": "2026-10-21T22:20:01.748068Z",
        "updated_at": "2026-10-21T22:20:01.749193Z"
      }
    ],
    "created_by": {
      "id": "93e94a82-af46-4072-840a-d7b0b532a5f0",
      "username": "inventory@example.com",
      "email": "inventory@example.com",
      "role": "INVENTORY_MANAGER"
    },
    "created_at": "2026-10-21T22:20:01.747552Z",
    "updated_at": "2026-10-21T22:20:01.750435Z"
  }
}
```

### List Purchase Orders

`GET /api/purchase-orders/` · **Who:** Business admin, branch staff

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id`, `warehouse_id`, `supplier_id`, `status` | Filters. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "d8390aa1-0fdd-4e0b-8e4f-3179d61a5a69", "…": "same fields as the Create Purchase Order response"}]
}
```

### Get Purchase Order

`GET /api/purchase-orders/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "d8390aa1-0fdd-4e0b-8e4f-3179d61a5a69", "…": "same fields as the Create Purchase Order response"}
}
```

### Update Purchase Order (PATCH)

`PATCH /api/purchase-orders/{id}/` · **Who:** Business admin, branch staff

Sending `items` replaces them. With completed payments an order cannot change supplier, go back to `DRAFT`/`CANCELLED`, or drop below what is paid; `paid_amount` cannot be sent on update.

**Request:**

```json
{"notes": "Weekly meat order, deliver before 10 am"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "d8390aa1-0fdd-4e0b-8e4f-3179d61a5a69",
    "notes": "Weekly meat order, deliver before 10 am",
    "…": "same fields as the Create Purchase Order response"
  }
}
```

### Update Purchase Order (PUT)

`PUT /api/purchase-orders/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
  "supplier_id": "2e3e6ac1-82d6-4b05-a559-776102374163",
  "purchase_date": "2026-10-22",
  "status": "DRAFT",
  "discount_amount": "0.00",
  "tax_amount": "0.00",
  "shipping_charge": "0.00",
  "notes": "Draft for next week",
  "items": [{"ingredient_id": "2c2adc95-c7ad-4c7e-9921-f15aeb334d51", "quantity": "60.000", "unit_price": "15.00"}]
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "fbd812ed-149b-421d-88bb-8d204df8d465",
    "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
    "supplier_id": "2e3e6ac1-82d6-4b05-a559-776102374163",
    "purchase_date": "2026-10-22",
    "status": "DRAFT",
    "discount_amount": "0.00",
    "tax_amount": "0.00",
    "shipping_charge": "0.00",
    "notes": "Draft for next week",
    "items": [
      {
        "id": "47c0aa05-e12b-4636-a52f-43e51487ed57",
        "ingredient": {"id": "2c2adc95-c7ad-4c7e-9921-f15aeb334d51", "name": "Burger bun", "…": "Ingredient object"},
        "ingredient_id": "2c2adc95-c7ad-4c7e-9921-f15aeb334d51",
        "quantity": "60.000",
        "unit_price": "15.00",
        "total_price": "900.00",
        "received_quantity": "0.000",
        "note": null,
        "created_at": "2026-10-21T22:20:01.841574Z",
        "updated_at": "2026-10-21T22:20:01.842102Z"
      }
    ],
    "…": "same fields as the Create Purchase Order response"
  }
}
```

### Delete Purchase Order

`DELETE /api/purchase-orders/{id}/` · **Who:** Business admin, branch staff

Only without payments or received goods.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Receive Goods (GRN)

`POST /api/goods-received/` · **Who:** Business admin, branch staff

Adds the received quantity to the purchase order's warehouse stock and updates the order status. Items must belong to `purchase_ref_id`; `received_quantity` cannot exceed what is left; cancelled orders cannot be received.

**Request:**

```json
{
  "purchase_ref_id": "d8390aa1-0fdd-4e0b-8e4f-3179d61a5a69",
  "received_date": "2026-10-22",
  "notes": "Full delivery",
  "items": [
    {
      "purchase_item_id": "6431f41a-a5f7-4faf-86cc-cce916f2dd45",
      "received_quantity": "10.000",
      "purchase_price": "800.00"
    },
    {
      "purchase_item_id": "fd5314a7-c9a1-4932-aa72-3775d086badd",
      "received_quantity": "100.000",
      "purchase_price": "15.00"
    }
  ]
}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "09e33b6b-245a-4812-a4bb-50bdc04d5451",
    "business": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "grn_no": "GRN-20261022-0001",
    "purchase_ref": "d8390aa1-0fdd-4e0b-8e4f-3179d61a5a69",
    "purchase_ref_id": "d8390aa1-0fdd-4e0b-8e4f-3179d61a5a69",
    "branch": {
      "id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
      "name": "Gulshan Branch",
      "address": "42 Food Street, Dhaka",
      "phone_number": "01700000010",
      "status": "active",
      "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
      "business_name": "Demo Restaurant"
    },
    "warehouse": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
    "received_date": "2026-10-22",
    "notes": "Full delivery",
    "items": [
      {
        "id": "6ca200fb-6f32-4774-af71-8ea398ba6f27",
        "purchase_item_id": "6431f41a-a5f7-4faf-86cc-cce916f2dd45",
        "product": {"id": "ac394742-8bfa-4041-bfed-39cf0ef692f6", "name": "Beef mince", "…": "Ingredient object"},
        "received_quantity": "10.000",
        "purchase_price": "800.00",
        "created_at": "2026-10-21T22:20:01.871900Z",
        "updated_at": "2026-10-21T22:20:01.871910Z"
      }
    ],
    "created_by": {
      "id": "93e94a82-af46-4072-840a-d7b0b532a5f0",
      "username": "inventory@example.com",
      "email": "inventory@example.com",
      "role": "INVENTORY_MANAGER"
    },
    "created_at": "2026-10-21T22:20:01.870883Z",
    "updated_at": "2026-10-21T22:20:01.870895Z"
  }
}
```

### List Goods Received

`GET /api/goods-received/` · **Who:** Business admin, branch staff

Query parameters:

| Name | Notes |
| --- | --- |
| `purchase_ref_id`, `branch_id` | Filters. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "09e33b6b-245a-4812-a4bb-50bdc04d5451", "…": "same fields as the Receive Goods (GRN) response"}]
}
```

### Get Goods Received

`GET /api/goods-received/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "09e33b6b-245a-4812-a4bb-50bdc04d5451", "…": "same fields as the Receive Goods (GRN) response"}
}
```

### Create Supplier Payment

`POST /api/supplier-payments/` · **Who:** Business admin, manager, inventory manager

Pays a purchase order, or the supplier's balance on account (`supplier_id` without `purchase_order_id`, business admins only). Amount cannot exceed what is due. Payments are never edited or deleted; [void](#void-supplier-payment) a wrong one. `payment_method`: `CASH`, `BANK_TRANSFER`, `CHEQUE`, `MOBILE_BANKING`, `CARD`, `OTHER`. `payment_date` defaults to today.

**Request:**

```json
{
  "purchase_order_id": "d8390aa1-0fdd-4e0b-8e4f-3179d61a5a69",
  "amount": "5000.00",
  "payment_method": "BANK_TRANSFER",
  "payment_date": "2026-10-22",
  "transaction_reference": "TRX-1001",
  "note": "First installment"
}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "f79da192-62dd-4ee4-99d3-39c3bc39ebdd",
    "payment_number": "SPY-20261022-0001",
    "supplier": {"id": "2e3e6ac1-82d6-4b05-a559-776102374163", "name": "Fresh Meat Co."},
    "purchase_order": {"id": "d8390aa1-0fdd-4e0b-8e4f-3179d61a5a69", "purchase_number": "PUR-20261022-0001"},
    "amount": "5000.00",
    "payment_method": "BANK_TRANSFER",
    "payment_date": "2026-10-22",
    "status": "COMPLETED",
    "transaction_reference": "TRX-1001",
    "note": "First installment",
    "created_by_email": "owner@example.com",
    "voided_at": null,
    "voided_by_email": null,
    "void_reason": "",
    "created_at": "2026-10-21T22:20:01.908188Z"
  }
}
```

### List Supplier Payments

`GET /api/supplier-payments/` · **Who:** Business admin, branch staff

Query parameters:

| Name | Notes |
| --- | --- |
| `supplier_id`, `purchase_order_id`, `status`, `payment_method` | Filters. |
| `date_from`, `date_to` | On `payment_date`. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "b3f2deea-a077-4c32-b129-7bd2985d615a", "…": "same fields as the Create Supplier Payment response"}]
}
```

### Get Supplier Payment

`GET /api/supplier-payments/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "f79da192-62dd-4ee4-99d3-39c3bc39ebdd", "…": "same fields as the Create Supplier Payment response"}
}
```

### Void Supplier Payment

`POST /api/supplier-payments/{id}/void/` · **Who:** Business admin, manager, inventory manager

`reason` is required. Balances are recalculated. Voiding twice returns `400`; only business admins can void on-account payments.

**Request:**

```json
{"reason": "Entered twice"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Supplier payment voided",
  "data": {
    "id": "b3f2deea-a077-4c32-b129-7bd2985d615a",
    "status": "VOID",
    "voided_at": "2026-10-21T22:20:01.933457Z",
    "voided_by_email": "owner@example.com",
    "void_reason": "Entered twice",
    "…": "same fields as the Create Supplier Payment response"
  }
}
```

### List Ingredient Stock

`GET /api/ingredient-stocks/?branch_id=06cc46af-bd32-44d0-8abb-f1a3d0a0353c` · **Who:** Business admin, branch staff

Read-only; changed by purchases, sales, adjustments etc.

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id`, `warehouse_id`, `ingredient_id` | Filters. |
| `low_stock=true` | Only rows at or below the reorder level. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [
    {
      "id": "771a354e-2380-4438-adb3-b6433dc9e247",
      "branch": {
        "id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
        "name": "Gulshan Branch",
        "address": "42 Food Street, Dhaka",
        "phone_number": "01700000010",
        "status": "active",
        "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
        "business_name": "Demo Restaurant"
      },
      "warehouse": {"id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc", "name": "Gulshan Main Store", "…": "Warehouse object"},
      "ingredient": {"id": "ac394742-8bfa-4041-bfed-39cf0ef692f6", "name": "Beef mince", "…": "Ingredient object"},
      "quantity": "10.000",
      "avg_cost": "800.00",
      "last_purchase_price": "800.00",
      "is_low_stock": false,
      "created_at": "2026-10-21T22:20:01.873005Z",
      "updated_at": "2026-10-21T22:20:01.873254Z"
    }
  ]
}
```

### Get Ingredient Stock

`GET /api/ingredient-stocks/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "771a354e-2380-4438-adb3-b6433dc9e247", "…": "same fields as the List Ingredient Stock response"}
}
```

### List Low Stock

`GET /api/ingredient-stocks/low-stock/` · **Who:** Business admin, branch staff

Stock at or below `reorder_level`, lowest first. Same filters as the stock list.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [
    {
      "id": "ac27c6a3-b2ec-437f-a13a-fe3c4c09bbed",
      "ingredient": {
        "id": "2c2adc95-c7ad-4c7e-9921-f15aeb334d51",
        "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
        "category_id": "559b048d-903f-4b22-b370-c09d2a9e3cf7",
        "unit": {
          "id": "fb2bebaa-79ba-40dd-955a-d4dec5497831",
          "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
          "name": "Piece",
          "short_name": "pc",
          "status": "active",
          "created_at": "2026-10-21T22:20:01.562090Z",
          "updated_at": "2026-10-21T22:20:01.576026Z"
        },
        "unit_id": "fb2bebaa-79ba-40dd-955a-d4dec5497831",
        "name": "Burger bun",
        "sku": "ING-BUN",
        "cost_per_unit": "15.00",
        "reorder_level": "30.000",
        "is_perishable": true,
        "status": "active",
        "created_at": "2026-10-21T22:20:01.651097Z",
        "updated_at": "2026-10-21T22:20:01.670878Z"
      },
      "quantity": "25.000",
      "is_low_stock": true,
      "…": "same fields as the List Ingredient Stock response"
    }
  ]
}
```

### Create Stock Adjustment

`POST /api/stock-adjustments/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

Errors `400`: removing more than in stock; a `SET` equal to the current quantity.

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
  "ingredient_id": "2c2adc95-c7ad-4c7e-9921-f15aeb334d51",
  "adjustment_type": "REMOVE",
  "quantity": "75.000",
  "reason": "DAMAGED",
  "note": "Buns went stale"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `branch_id`, `warehouse_id`, `ingredient_id` | Yes |  |
| `adjustment_type` | Yes | `ADD`, `REMOVE`, or `SET` (the counted quantity). |
| `quantity` | Yes | > 0 for `ADD`/`REMOVE`; ≥ 0 for `SET`. |
| `reason` | Yes | `COUNT_CORRECTION`, `OPENING_STOCK`, `DAMAGED`, `EXPIRED`, `LOST`, `FOUND`, `OTHER`. |
| `unit_cost` | No | Only for added stock; defaults to the average cost. |
| `note` | No |  |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "59bebe6f-445c-4af2-80a4-7619ebbe8a46",
    "branch": {"id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c", "name": "Gulshan Branch"},
    "warehouse": {"id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc", "name": "Gulshan Main Store"},
    "ingredient": {"id": "2c2adc95-c7ad-4c7e-9921-f15aeb334d51", "name": "Burger bun", "sku": "ING-BUN", "unit": "pc"},
    "adjustment_type": "REMOVE",
    "reason": "DAMAGED",
    "quantity": "75.000",
    "unit_cost": "15.00",
    "previous_quantity": "100.000",
    "new_quantity": "25.000",
    "difference": "-75.000",
    "note": "Buns went stale",
    "created_by_email": "inventory@example.com",
    "created_at": "2026-10-21T22:20:01.967930Z"
  }
}
```

### List Stock Adjustments

`GET /api/stock-adjustments/` · **Who:** Business admin, branch staff

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id`, `warehouse_id`, `ingredient_id`, `adjustment_type`, `reason` | Filters. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "59bebe6f-445c-4af2-80a4-7619ebbe8a46", "…": "same fields as the Create Stock Adjustment response"}]
}
```

### Get Stock Adjustment

`GET /api/stock-adjustments/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "59bebe6f-445c-4af2-80a4-7619ebbe8a46", "…": "same fields as the Create Stock Adjustment response"}
}
```

### Create Consumption

`POST /api/inventory-consumptions/` · **Who:** Business admin, branch staff

Stock used outside orders (staff meals, prep). `400` if stock is short.

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
  "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
  "quantity": "1.000",
  "note": "Staff meal"
}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "822473af-5f66-4c03-8f06-c9e38bba4133",
    "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
    "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
    "quantity": "1.000",
    "unit_cost": "800.00",
    "note": "Staff meal",
    "created_by": "93e94a82-af46-4072-840a-d7b0b532a5f0",
    "created_at": "2026-10-21T22:20:01.998241Z",
    "updated_at": "2026-10-21T22:20:01.998253Z"
  }
}
```

### List Consumptions

`GET /api/inventory-consumptions/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "822473af-5f66-4c03-8f06-c9e38bba4133", "…": "same fields as the Create Consumption response"}]
}
```

### Get Consumption

`GET /api/inventory-consumptions/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "822473af-5f66-4c03-8f06-c9e38bba4133", "…": "same fields as the Create Consumption response"}
}
```

### Create Wastage

`POST /api/kitchen-wastages/` · **Who:** Business admin, branch staff

Spoiled or thrown-away stock. `400` if stock is short.

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
  "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
  "quantity": "0.500",
  "reason": "Spoiled",
  "note": "Left out overnight"
}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "f700ced6-9a35-4e37-83c8-8d9f9c016a1b",
    "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
    "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
    "quantity": "0.500",
    "unit_cost": "800.00",
    "reason": "Spoiled",
    "note": "Left out overnight",
    "created_by": "93e94a82-af46-4072-840a-d7b0b532a5f0",
    "created_at": "2026-10-21T22:20:02.015790Z",
    "updated_at": "2026-10-21T22:20:02.015803Z"
  }
}
```

### List Wastages

`GET /api/kitchen-wastages/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "f700ced6-9a35-4e37-83c8-8d9f9c016a1b", "…": "same fields as the Create Wastage response"}]
}
```

### Get Wastage

`GET /api/kitchen-wastages/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "f700ced6-9a35-4e37-83c8-8d9f9c016a1b", "…": "same fields as the Create Wastage response"}
}
```

### Create Branch Transfer

`POST /api/branch-transfers/` · **Who:** Business admin, branch staff

Moves stock between warehouses of the business. `DRAFT` changes nothing; `COMPLETED` moves the stock at once (`400` if the source is short). Each warehouse must belong to its branch.

**Request:**

```json
{
  "from_branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "from_warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
  "to_branch_id": "4d22f47f-d9a3-4887-ad3a-9e47003e67ce",
  "to_warehouse_id": "afcd5c6b-d3db-470d-94f5-a3e5206a5295",
  "transfer_date": "2026-10-22",
  "status": "DRAFT",
  "notes": "Send beef to the airport branch",
  "items": [{"ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6", "quantity": "1.000"}]
}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "a92563e9-dd02-4365-a8ad-4783c42cdc60",
    "business": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "transfer_no": "TRF-20261022-0001",
    "from_branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "from_warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
    "to_branch_id": "4d22f47f-d9a3-4887-ad3a-9e47003e67ce",
    "to_warehouse_id": "afcd5c6b-d3db-470d-94f5-a3e5206a5295",
    "transfer_date": "2026-10-22",
    "status": "DRAFT",
    "notes": "Send beef to the airport branch",
    "items": [
      {
        "id": "c49de3e0-9d15-4571-8e1f-675ace42306f",
        "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
        "quantity": "1.000",
        "unit_cost": "800.00",
        "created_at": "2026-10-21T22:20:02.034236Z",
        "updated_at": "2026-10-21T22:20:02.034247Z"
      }
    ],
    "created_by": {
      "id": "fdc8db59-fe24-46b6-bfef-859481106696",
      "username": "owner@example.com",
      "email": "owner@example.com",
      "role": "BUSINESS_ADMIN"
    },
    "created_at": "2026-10-21T22:20:02.033397Z",
    "updated_at": "2026-10-21T22:20:02.033408Z"
  }
}
```

### List Branch Transfers

`GET /api/branch-transfers/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "a92563e9-dd02-4365-a8ad-4783c42cdc60", "…": "same fields as the Create Branch Transfer response"}]
}
```

### Get Branch Transfer

`GET /api/branch-transfers/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "a92563e9-dd02-4365-a8ad-4783c42cdc60", "…": "same fields as the Create Branch Transfer response"}
}
```

### Update Branch Transfer (PUT)

`PUT /api/branch-transfers/{id}/` · **Who:** Business admin, branch staff

Only drafts can be changed.

**Request:**

```json
{
  "from_branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "from_warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
  "to_branch_id": "4d22f47f-d9a3-4887-ad3a-9e47003e67ce",
  "to_warehouse_id": "afcd5c6b-d3db-470d-94f5-a3e5206a5295",
  "transfer_date": "2026-10-22",
  "status": "DRAFT",
  "notes": "Send beef to the airport branch",
  "items": [{"ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6", "quantity": "1.500"}]
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "a92563e9-dd02-4365-a8ad-4783c42cdc60",
    "from_branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "from_warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
    "to_branch_id": "4d22f47f-d9a3-4887-ad3a-9e47003e67ce",
    "to_warehouse_id": "afcd5c6b-d3db-470d-94f5-a3e5206a5295",
    "transfer_date": "2026-10-22",
    "status": "DRAFT",
    "notes": "Send beef to the airport branch",
    "items": [
      {
        "id": "e1a1e5c7-528e-414c-ad4d-c820b993199a",
        "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
        "quantity": "1.500",
        "unit_cost": "800.00",
        "created_at": "2026-10-21T22:20:02.054699Z",
        "updated_at": "2026-10-21T22:20:02.054710Z"
      }
    ],
    "…": "same fields as the Create Branch Transfer response"
  }
}
```

### Complete Branch Transfer (PATCH)

`PATCH /api/branch-transfers/{id}/` · **Who:** Business admin, branch staff

Setting `status: COMPLETED` on a draft moves the stock.

**Request:**

```json
{"status": "COMPLETED"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "a92563e9-dd02-4365-a8ad-4783c42cdc60",
    "transfer_no": "TRF-20261022-0001",
    "status": "COMPLETED",
    "…": "same fields as the Create Branch Transfer response"
  }
}
```

### Delete Branch Transfer

`DELETE /api/branch-transfers/{id}/` · **Who:** Business admin, branch staff

Completed transfers cannot be deleted.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### List Stock Movements

`GET /api/stock-movements/?branch_id=06cc46af-bd32-44d0-8abb-f1a3d0a0353c` · **Who:** Business admin, branch staff

Read-only history. `movement_type`: `PURCHASE`, `SALE`, `SALE_RETURN`, `CONSUMPTION`, `WASTAGE`, `TRANSFER_IN`, `TRANSFER_OUT`, `ADJUSTMENT_IN`, `ADJUSTMENT_OUT`. `quantity` and `value` are negative for stock going out.

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id`, `warehouse_id`, `ingredient_id`, `movement_type` | Filters. |
| `reference_type`, `reference_id` | e.g. `OrderModel` and an order ID. |
| `date_from` + `date_to` | Branch local dates. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 6,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [
    {
      "id": "528a262c-2d1b-4c63-b271-70faecc7296e",
      "branch": {"id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c", "name": "Gulshan Branch"},
      "warehouse": {"id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc", "name": "Gulshan Main Store"},
      "ingredient": {"id": "ac394742-8bfa-4041-bfed-39cf0ef692f6", "name": "Beef mince", "sku": "ING-BEEF", "unit": "kg"},
      "movement_type": "TRANSFER_OUT",
      "quantity": "-1.500",
      "unit_cost": "800.00",
      "value": "-1200.00",
      "reference_type": "BranchTransferModel",
      "reference_id": "a92563e9-dd02-4365-a8ad-4783c42cdc60",
      "note": "Send beef to the airport branch",
      "created_by_email": "owner@example.com",
      "created_at": "2026-10-21T22:20:02.062314Z"
    }
  ]
}
```

### Get Stock Movement

`GET /api/stock-movements/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "528a262c-2d1b-4c63-b271-70faecc7296e", "…": "same fields as the List Stock Movements response"}
}
```

## Customers and Loyalty

Customers belong to a branch. Business admins and branch staff manage customers; super admins can read.

Loyalty is off until a business admin enables it. Customers earn points when an order is fully `PAID` (based on money paid, not on points) and spend them as a `LOYALTY_POINTS` payment ([Pay with Loyalty Points](#pay-with-loyalty-points)). Refunds reverse earned points and return redeemed ones.

### Get Loyalty Settings

`GET /api/loyalty-settings/` · **Who:** Business admin, staff; super admin with `?business_id=`

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {
    "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
    "is_enabled": false,
    "earn_points": 1,
    "earn_per_amount": "100.00",
    "point_value": "1.00",
    "min_redeem_points": 0,
    "max_redeem_percent": 100,
    "updated_at": "2026-10-21T22:20:02.089842Z"
  }
}
```

### Update Loyalty Settings (PATCH)

`PATCH /api/loyalty-settings/` · **Who:** Business admin

**Request:**

```json
{"is_enabled": true}
```

| Field | Required | Notes |
| --- | --- | --- |
| `is_enabled` | No | Default `false`. |
| `earn_points`, `earn_per_amount` | No | Earn `earn_points` for every full `earn_per_amount` paid (default 1 per 100.00). |
| `point_value` | No | Money value of one point (default 1.00). |
| `min_redeem_points` | No | Fewest points per redemption. |
| `max_redeem_percent` | No | Points can pay at most this % of an order (1–100). |

**Response** `200`:

```json
{
  "success": true,
  "message": "Loyalty settings updated",
  "data": {"is_enabled": true, "…": "same fields as the Get Loyalty Settings response"}
}
```

### Update Loyalty Settings (PUT)

`PUT /api/loyalty-settings/` · **Who:** Business admin

**Request:**

```json
{
  "is_enabled": true,
  "earn_points": 1,
  "earn_per_amount": "100.00",
  "point_value": "1.00",
  "min_redeem_points": 10,
  "max_redeem_percent": 50
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Loyalty settings updated",
  "data": {
    "is_enabled": true,
    "earn_points": 1,
    "earn_per_amount": "100.00",
    "point_value": "1.00",
    "min_redeem_points": 10,
    "max_redeem_percent": 50,
    "…": "same fields as the Get Loyalty Settings response"
  }
}
```

### Create Customer

`POST /api/customers/` · **Who:** Business admin, branch staff

Blocked by the plan `customers` limit. `email` and `phone` are unique in the branch. `loyalty_points` is read-only.

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "full_name": "Nadia Islam",
  "email": "nadia@example.com",
  "phone": "01555555555",
  "address": "House 5, Road 11, Banani"
}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "f641a69e-37d5-4dcc-9e16-8ffaba001b51",
    "branch": {"id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c", "name": "Gulshan Branch", "…": "Branch object"},
    "full_name": "Nadia Islam",
    "email": "nadia@example.com",
    "phone": "01555555555",
    "address": "House 5, Road 11, Banani",
    "loyalty_points": 0,
    "created_at": "2026-10-21T22:20:02.103048Z",
    "updated_at": "2026-10-21T22:20:02.103059Z"
  }
}
```

### List Customers

`GET /api/customers/` · **Who:** Business admin, branch staff

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id` | Filter. |
| `search` | Name, email, phone, address. |
| `ordering` | `full_name`, `loyalty_points`, `created_at`, `updated_at`. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "f641a69e-37d5-4dcc-9e16-8ffaba001b51", "…": "same fields as the Create Customer response"}]
}
```

### Get Customer

`GET /api/customers/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "f641a69e-37d5-4dcc-9e16-8ffaba001b51", "…": "same fields as the Create Customer response"}
}
```

### Update Customer (PATCH)

`PATCH /api/customers/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{"address": "House 7, Road 11, Banani"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "f641a69e-37d5-4dcc-9e16-8ffaba001b51",
    "address": "House 7, Road 11, Banani",
    "…": "same fields as the Create Customer response"
  }
}
```

### Update Customer (PUT)

`PUT /api/customers/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "full_name": "Nadia Islam",
  "email": "nadia@example.com",
  "phone": "01555555555",
  "address": "House 7, Road 11, Banani"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "f641a69e-37d5-4dcc-9e16-8ffaba001b51",
    "full_name": "Nadia Islam",
    "email": "nadia@example.com",
    "phone": "01555555555",
    "address": "House 7, Road 11, Banani",
    "…": "same fields as the Create Customer response"
  }
}
```

### Delete Customer

`DELETE /api/customers/{id}/` · **Who:** Business admin, branch staff

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Adjust Customer Points

`POST /api/customers/{id}/loyalty-adjustment/` · **Who:** Business admin, manager

`points` positive or negative (not 0); the balance cannot go below 0. `note` is required.

**Request:**

```json
{"points": 50, "note": "Welcome bonus"}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Loyalty points adjusted",
  "data": {
    "id": "0bcbc238-c875-4636-a9a8-4e146aa55076",
    "transaction_type": "ADJUSTMENT",
    "points": 50,
    "balance_after": 50,
    "order_id": null,
    "order_number": "",
    "payment_id": null,
    "note": "Welcome bonus",
    "created_by_email": "manager@example.com",
    "created_at": "2026-10-21T22:20:02.139690Z"
  }
}
```

### Customer Points History

`GET /api/customers/{id}/loyalty-transactions/` · **Who:** Business admin, branch staff

`transaction_type`: `EARN`, `EARN_REVERSAL`, `REDEEM`, `REDEEM_RETURN`, `ADJUSTMENT`. Newest first.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 3,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "6e0c8121-f076-48f1-8121-56b8756f832c", "…": "same fields as the Adjust Customer Points response"}]
}
```

## Reservations

Business admins and branch staff manage reservations; super admins can read. `reservation_date`/`reservation_time` are branch local time; a booking lasts `duration_minutes` (15–720, default 90).

- A table cannot be in two `PENDING`/`CONFIRMED` reservations that overlap (back-to-back is fine): `400` `{"table_ids": ["Table VIP-1 is reserved on … from 19:30 to 21:00."]}`.
- Not more than 15 minutes in the past; inside the branch opening hours; total table capacity ≥ `number_of_guests`.
- A table shows `RESERVED` from 30 minutes before the start until the end; then new orders on it fail unless they [seat the reservation](#seat-a-reservation).

### Table Availability

`GET /api/reservations/availability/?branch_id=06cc46af-bd32-44d0-8abb-f1a3d0a0353c&date=2026-10-23&time=19%3A30&duration_minutes=90&guests=6` · **Who:** Business admin, branch staff

Which tables are free for a time slot. `duration_minutes` and `guests` are optional.

**Response** `200`:

```json
{
  "success": true,
  "message": "Availability retrieved successfully",
  "data": {
    "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "time_zone": "Asia/Dhaka",
    "starts_at": "2026-10-23T19:30:00+06:00",
    "ends_at": "2026-10-23T21:00:00+06:00",
    "guests": 6,
    "available_capacity": 16,
    "enough_capacity": true,
    "tables": [
      {
        "id": "26fb5354-144d-4ca1-900b-596dc4def389",
        "table_number": "T1",
        "capacity": 4,
        "table_location": "Indoor",
        "available": true,
        "occupied": false,
        "conflicts": []
      }
    ]
  }
}
```

### Create Reservation

`POST /api/reservations/` · **Who:** Business admin, branch staff

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "customer_id": "f641a69e-37d5-4dcc-9e16-8ffaba001b51",
  "table_ids": ["b81131d8-ed51-4718-ba58-1d6b9d9ed7ee"],
  "reservation_date": "2026-10-23",
  "reservation_time": "19:30:00",
  "duration_minutes": 90,
  "number_of_guests": 6,
  "status": "CONFIRMED",
  "source": "phone",
  "note": "Birthday, window side"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `branch_id` | Yes |  |
| `customer_id` | No | Or send `guest_name` and `guest_phone`. |
| `table_ids` | No | Can be assigned later. |
| `reservation_date`, `reservation_time` | Yes | Branch local. |
| `duration_minutes` | No | Default 90. |
| `number_of_guests` | Yes |  |
| `status` | No | `PENDING` (default), `CONFIRMED`, `CANCELLED`, `COMPLETED`, `NO_SHOW`. |
| `source` | No | `phone`, `web`, `app`, `walk_in`. |
| `note` | No |  |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "6efc8ef3-c0ea-4bfc-b03d-55fe785e0687",
    "branch": {
      "id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
      "name": "Gulshan Branch",
      "address": "42 Food Street, Dhaka",
      "phone_number": "01700000010",
      "status": "active",
      "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
      "business_name": "Demo Restaurant"
    },
    "customer": {
      "id": "f641a69e-37d5-4dcc-9e16-8ffaba001b51",
      "full_name": "Nadia Islam",
      "email": "nadia@example.com",
      "phone": "01555555555",
      "loyalty_points": 50,
      "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
      "branch_name": "Gulshan Branch"
    },
    "tables": [
      {
        "id": "b81131d8-ed51-4718-ba58-1d6b9d9ed7ee",
        "table_number": "VIP-1",
        "capacity": 8,
        "status": "AVAILABLE",
        "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
        "branch_name": "Gulshan Branch"
      }
    ],
    "total_table_capacity": 8,
    "guest_name": null,
    "guest_phone": null,
    "reservation_date": "2026-10-23",
    "reservation_time": "19:30:00",
    "duration_minutes": 90,
    "starts_at": "2026-10-23T19:30:00+06:00",
    "ends_at": "2026-10-23T21:00:00+06:00",
    "number_of_guests": 6,
    "status": "CONFIRMED",
    "source": "phone",
    "note": "Birthday, window side",
    "order_id": null,
    "created_at": "2026-10-21T22:20:02.164731Z",
    "updated_at": "2026-10-21T22:20:02.164740Z"
  }
}
```

### List Reservations

`GET /api/reservations/?reservation_date=2026-10-23` · **Who:** Business admin, branch staff

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id`, `customer_id`, `reservation_date`, `status`, `source` | Filters. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "6efc8ef3-c0ea-4bfc-b03d-55fe785e0687", "…": "same fields as the Create Reservation response"}]
}
```

### Get Reservation

`GET /api/reservations/{id}/` · **Who:** Business admin, branch staff

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "6efc8ef3-c0ea-4bfc-b03d-55fe785e0687", "…": "same fields as the Create Reservation response"}
}
```

### Update Reservation (PATCH)

`PATCH /api/reservations/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{"number_of_guests": 7}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "6efc8ef3-c0ea-4bfc-b03d-55fe785e0687",
    "number_of_guests": 7,
    "…": "same fields as the Create Reservation response"
  }
}
```

### Update Reservation (PUT)

`PUT /api/reservations/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "customer_id": "f641a69e-37d5-4dcc-9e16-8ffaba001b51",
  "table_ids": ["b81131d8-ed51-4718-ba58-1d6b9d9ed7ee"],
  "reservation_date": "2026-10-23",
  "reservation_time": "20:00:00",
  "duration_minutes": 90,
  "number_of_guests": 6,
  "status": "CONFIRMED",
  "source": "phone",
  "note": "Birthday, window side"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "6efc8ef3-c0ea-4bfc-b03d-55fe785e0687",
    "reservation_date": "2026-10-23",
    "reservation_time": "20:00:00",
    "duration_minutes": 90,
    "number_of_guests": 6,
    "status": "CONFIRMED",
    "source": "phone",
    "note": "Birthday, window side",
    "…": "same fields as the Create Reservation response"
  }
}
```

### Mark Reservation as No-Show

`POST /api/reservations/{id}/no-show/` · **Who:** Business admin, branch staff

Only `PENDING`/`CONFIRMED` reservations whose start time has passed. Frees the tables.

No request body.

**Response** `200`:

```json
{
  "success": true,
  "message": "Reservation marked as no-show",
  "data": {
    "id": "38452ec5-4db4-414a-9184-0b9c71e490d8",
    "status": "NO_SHOW",
    "tables": [],
    "…": "same fields as the Create Reservation response"
  }
}
```

### Delete Reservation

`DELETE /api/reservations/{id}/` · **Who:** Business admin, branch staff

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Orders

Business admins and branch staff create and manage orders; super admins can read. Each new order also creates a [kitchen ticket](#kitchen) and takes recipe stock.

Pricing (calculated by the server):
- Line total = (variant price + addons + modifier extras) × quantity. `subtotal` = sum of lines.
- `discount_amount` comes from the offer (`offer_code` or `offer_id`); without an offer a manual discount can be sent.
- `tax_amount` = (subtotal − discount) × branch VAT %, when the branch has VAT.
- `payable_amount` = subtotal − discount + tax + service charge + delivery charge.
- `paid_amount` and `payment_status` (`UNPAID`, `PARTIAL`, `PAID`, `REFUNDED`) come from completed [payments](#payments).

Tables: dine-in orders need `table_ids`; the tables must be `AVAILABLE` and become `OCCUPIED`. They stay occupied after payment until [Release Order Table](#release-order-table).

What can be ordered (otherwise `400`, e.g. `{"items": ["Burger is not available right now."]}`): items and combos that are not deleted, active and available, inside their time windows (and combo `valid_from`–`valid_to`); variants, addons and modifier options that are not deleted and available. When editing, lines already on the order are kept even if the menu changed.

Modifiers: each option once; required groups need at least `min_select` (defaults are used when nothing is sent); at most `max_select`. Combos take no modifiers.

### Create Order

`POST /api/orders/` · **Who:** Business admin, branch staff

Blocked by the monthly `sales` limit.

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "customer_id": "f641a69e-37d5-4dcc-9e16-8ffaba001b51",
  "table_ids": ["26fb5354-144d-4ca1-900b-596dc4def389"],
  "waiter_id": "92b1b3a2-b869-490b-8c2b-50c93555a203",
  "guest_count": 2,
  "order_type": "DINE_IN",
  "offer_code": "BURGER10",
  "service_charge": "0.00",
  "notes": "No onion",
  "items": [
    {
      "menu_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
      "variant_id": "f935d909-6701-4fe9-9f17-3fd7b1472a5b",
      "quantity": 2,
      "note": "Well done",
      "addons": [{"addon_id": "0c71bf99-efdc-4fca-95e1-9ed2e1b14ba4"}],
      "modifiers": [{"modifier_option_id": "6bb96086-7205-4c44-8ffa-6fbf0daec867"}]
    },
    {"combo_id": "2f89c387-020c-43ca-aa36-fc54ce6f1027", "quantity": 1}
  ]
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `branch_id` | Yes |  |
| `order_type` | No | `DINE_IN` (default), `TAKEAWAY`, `DELIVERY`, `ONLINE`. |
| `table_ids` | Dine-in | Available tables of the branch. |
| `customer_id` | No | Customer of the branch. |
| `waiter_id` | No | Active `WAITER` of the branch. |
| `guest_count` | No |  |
| `offer_code` / `offer_id` | No | Active offer of the branch, within its dates and minimum amount. |
| `discount_amount` | No | Only without an offer; not more than the subtotal. |
| `tax_amount` | No | Used only when the branch has no VAT. |
| `service_charge`, `delivery_charge` | No |  |
| `paid_amount` | No | Create only: recorded as an `OTHER` payment. |
| `reservation_id` | No | Seats a reservation; see [Seat a Reservation](#seat-a-reservation). |
| `notes` | No |  |
| `items[]` | Yes | Each: `menu_item_id` (+ `variant_id`, else the default variant) or `combo_id`; `quantity`; `note`; `addons: [{addon_id}]`; `modifiers: [{modifier_option_id}]`. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "6744625b-c8b7-49fc-b1ff-35bdb18f37e4",
    "order_number": "ORD-20261022-0001",
    "branch": {
      "id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
      "name": "Gulshan Branch",
      "address": "42 Food Street, Dhaka",
      "phone_number": "01700000010",
      "status": "active",
      "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
      "business_name": "Demo Restaurant"
    },
    "customer": {
      "id": "f641a69e-37d5-4dcc-9e16-8ffaba001b51",
      "full_name": "Nadia Islam",
      "email": "nadia@example.com",
      "phone": "01555555555",
      "loyalty_points": 50,
      "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
      "branch_name": "Gulshan Branch"
    },
    "tables": [
      {
        "id": "26fb5354-144d-4ca1-900b-596dc4def389",
        "table_number": "T1",
        "capacity": 4,
        "status": "OCCUPIED",
        "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
        "branch_name": "Gulshan Branch"
      }
    ],
    "waiter": {"id": "92b1b3a2-b869-490b-8c2b-50c93555a203", "full_name": "Wasim Waiter", "…": "Staff object"},
    "order_by": {
      "id": "8f4f4243-99f3-4e14-b723-a92c6935f7a1",
      "username": "waiter@example.com",
      "email": "waiter@example.com",
      "role": "WAITER"
    },
    "offer": {
      "id": "53fbe9fc-8df3-477f-81c6-2fa70baa5350",
      "title": "Burger Week",
      "code": "BURGER10",
      "discount_type": "percent",
      "discount_value": "10.00",
      "max_discount": "100.00"
    },
    "reservation": null,
    "guest_count": 2,
    "order_type": "DINE_IN",
    "subtotal": "1180.00",
    "discount_amount": "80.00",
    "tax_amount": "55.00",
    "service_charge": "0.00",
    "delivery_charge": "0.00",
    "paid_amount": "0.00",
    "payable_amount": "1155.00",
    "payment_status": "UNPAID",
    "notes": "No onion",
    "items": [
      {
        "id": "aa1dbc97-a5b8-42e1-b9fb-83c4f11ddbb6",
        "menu_item": "8ea57832-f55c-49bd-8037-0f04478fa085",
        "variant": "f935d909-6701-4fe9-9f17-3fd7b1472a5b",
        "combo": null,
        "item_name": "Classic Beef Burger - Regular",
        "quantity": 2,
        "unit_price": "350.00",
        "total_price": "800.00",
        "kitchen_status": "PENDING",
        "note": "Well done",
        "addons": [
          {
            "id": "8197f343-4e9d-460e-8d98-d75a4e32457b",
            "addon": "0c71bf99-efdc-4fca-95e1-9ed2e1b14ba4",
            "name": "Extra Cheese",
            "price": "40.00",
            "created_at": "2026-10-21T22:20:02.267951Z",
            "updated_at": "2026-10-21T22:20:02.267961Z"
          }
        ],
        "modifiers": [
          {
            "id": "8262e6f3-444c-45a4-92eb-66f6d1bfe706",
            "modifier_option": "6bb96086-7205-4c44-8ffa-6fbf0daec867",
            "group_name": "Spice level",
            "name": "Hot",
            "extra_price": "10.00",
            "created_at": "2026-10-21T22:20:02.268227Z",
            "updated_at": "2026-10-21T22:20:02.268235Z"
          }
        ],
        "created_at": "2026-10-21T22:20:02.267613Z",
        "updated_at": "2026-10-21T22:20:02.267624Z"
      }
    ],
    "payments": [],
    "created_at": "2026-10-21T22:20:02.265996Z",
    "updated_at": "2026-10-21T22:20:02.272385Z"
  }
}
```

### List Orders

`GET /api/orders/?branch_id=06cc46af-bd32-44d0-8abb-f1a3d0a0353c` · **Who:** Business admin, branch staff, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id`, `customer_id`, `table_id`, `waiter_id`, `order_by_id` | Filters. |
| `order_type`, `payment_status` | Filters. |
| `search` | Order number, customer, table, waiter, notes, item name. |
| `ordering` | `order_number`, `created_at`, `updated_at`, `subtotal`, `paid_amount`, `payment_status`, `order_type`. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "6744625b-c8b7-49fc-b1ff-35bdb18f37e4", "…": "same fields as the Create Order response"}]
}
```

### Get Order

`GET /api/orders/{id}/` · **Who:** Business admin, branch staff, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "6744625b-c8b7-49fc-b1ff-35bdb18f37e4", "…": "same fields as the Create Order response"}
}
```

### Update Order (PATCH)

`PATCH /api/orders/{id}/` · **Who:** Business admin, branch staff

Sending `items` replaces all lines (and recalculates totals, stock and the kitchen ticket); omit it to change only other fields. `table_ids` replaces the tables. `paid_amount` cannot be sent; use payments. A change that makes `payable_amount` lower than what is paid returns `400`.

**Request:**

```json
{"notes": "No onion, extra napkins"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "6744625b-c8b7-49fc-b1ff-35bdb18f37e4",
    "notes": "No onion, extra napkins",
    "…": "same fields as the Create Order response"
  }
}
```

### Update Order (PUT)

`PUT /api/orders/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "customer_id": "f641a69e-37d5-4dcc-9e16-8ffaba001b51",
  "table_ids": ["26fb5354-144d-4ca1-900b-596dc4def389"],
  "waiter_id": "92b1b3a2-b869-490b-8c2b-50c93555a203",
  "guest_count": 2,
  "order_type": "DINE_IN",
  "offer_code": "BURGER10",
  "notes": "No onion, extra napkins",
  "items": [
    {
      "menu_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
      "variant_id": "f935d909-6701-4fe9-9f17-3fd7b1472a5b",
      "quantity": 2,
      "note": "Well done",
      "addons": [{"addon_id": "0c71bf99-efdc-4fca-95e1-9ed2e1b14ba4"}],
      "modifiers": [{"modifier_option_id": "6bb96086-7205-4c44-8ffa-6fbf0daec867"}]
    },
    {"combo_id": "2f89c387-020c-43ca-aa36-fc54ce6f1027", "quantity": 1}
  ]
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "6744625b-c8b7-49fc-b1ff-35bdb18f37e4",
    "guest_count": 2,
    "order_type": "DINE_IN",
    "notes": "No onion, extra napkins",
    "items": [
      {
        "id": "60dc6ffd-b0cb-4e9f-bf5b-96aec76135f7",
        "menu_item": "8ea57832-f55c-49bd-8037-0f04478fa085",
        "variant": "f935d909-6701-4fe9-9f17-3fd7b1472a5b",
        "combo": null,
        "item_name": "Classic Beef Burger - Regular",
        "quantity": 2,
        "unit_price": "350.00",
        "total_price": "800.00",
        "kitchen_status": "PENDING",
        "note": "Well done",
        "addons": [
          {
            "id": "2a543eff-8e85-4eae-98e2-0ea2806d95a9",
            "addon": "0c71bf99-efdc-4fca-95e1-9ed2e1b14ba4",
            "name": "Extra Cheese",
            "price": "40.00",
            "created_at": "2026-10-21T22:20:02.377216Z",
            "updated_at": "2026-10-21T22:20:02.377225Z"
          }
        ],
        "modifiers": [
          {
            "id": "25fc39b3-fccc-4a7a-b513-d0b4425532bc",
            "modifier_option": "6bb96086-7205-4c44-8ffa-6fbf0daec867",
            "group_name": "Spice level",
            "name": "Hot",
            "extra_price": "10.00",
            "created_at": "2026-10-21T22:20:02.377418Z",
            "updated_at": "2026-10-21T22:20:02.377427Z"
          }
        ],
        "created_at": "2026-10-21T22:20:02.376974Z",
        "updated_at": "2026-10-21T22:20:02.376986Z"
      }
    ],
    "…": "same fields as the Create Order response"
  }
}
```

### Seat a Reservation

`POST /api/orders/` · **Who:** Business admin, branch staff

Create the order with `reservation_id` when the guest arrives. Tables, customer and guest count default from the reservation, which becomes `COMPLETED`. The reservation must be in the branch and `PENDING`/`CONFIRMED`.

**Request:**

```json
{
  "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
  "reservation_id": "6efc8ef3-c0ea-4bfc-b03d-55fe785e0687",
  "order_type": "DINE_IN",
  "items": [{"menu_item_id": "0f353df3-3aa7-410b-bf7c-388e730d97dd", "quantity": 6}]
}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "df858351-0394-4390-bb67-677f23d27ab2",
    "order_number": "ORD-20261022-0002",
    "reservation": {
      "id": "6efc8ef3-c0ea-4bfc-b03d-55fe785e0687",
      "status": "COMPLETED",
      "guest_name": null,
      "guest_phone": null,
      "starts_at": "2026-10-23T20:00:00+06:00",
      "number_of_guests": 6
    },
    "tables": [
      {
        "id": "b81131d8-ed51-4718-ba58-1d6b9d9ed7ee",
        "table_number": "VIP-1",
        "capacity": 8,
        "status": "OCCUPIED",
        "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
        "branch_name": "Gulshan Branch"
      }
    ],
    "customer": {
      "id": "f641a69e-37d5-4dcc-9e16-8ffaba001b51",
      "full_name": "Nadia Islam",
      "email": "nadia@example.com",
      "phone": "01555555555",
      "loyalty_points": 11,
      "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
      "branch_name": "Gulshan Branch"
    },
    "guest_count": 6,
    "…": "same fields as the Create Order response"
  }
}
```

### Release Order Table

`POST /api/orders/{id}/release-table/` · **Who:** Business admin, branch staff

Frees the order's tables after the guests leave. `400` if the order has no table; a table used by another open order stays occupied.

No request body.

**Response** `200`:

```json
{
  "success": true,
  "message": "Tables released successfully",
  "data": {
    "order_id": "6744625b-c8b7-49fc-b1ff-35bdb18f37e4",
    "table_ids": ["26fb5354-144d-4ca1-900b-596dc4def389"],
    "table_status": "AVAILABLE"
  }
}
```

### Delete Order

`DELETE /api/orders/{id}/` · **Who:** Business admin, branch staff

Deletes its payments and kitchen ticket, returns stock and loyalty points, and frees its tables.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Get Receipt

`GET /api/orders/{id}/receipt/` · **Who:** Anyone who can see the order

Receipt data for the frontend to print, paid or not (works as a pre-bill). Times in branch local time; only completed payments; `loyalty` is `null` without a customer.

**Response** `200`:

```json
{
  "success": true,
  "message": "Receipt retrieved successfully",
  "data": {
    "receipt_number": "ORD-20261022-0001",
    "business": {
      "name": "Demo Restaurant",
      "address": "42 Food Street, Dhaka",
      "phone_number": "01700000001",
      "email": "restaurant@example.com",
      "website": "https://restaurant.example.com",
      "logo": "http://testserver/media/business/logos/logo.png"
    },
    "branch": {"name": "Gulshan Branch", "address": "42 Food Street, Dhaka", "phone_number": "01700000010"},
    "currency": {"code": "BDT", "name": "Bangladeshi Taka", "symbol": "৳"},
    "time_zone": "Asia/Dhaka",
    "ordered_at": "2026-10-22T04:20:02.265996+06:00",
    "printed_at": "2026-10-22T04:20:02.485847+06:00",
    "order_type": "DINE_IN",
    "order_type_display": "Dine In",
    "tables": ["T1"],
    "guest_count": 2,
    "waiter": "Wasim Waiter",
    "customer": {"name": "Nadia Islam", "phone": "01555555555", "email": "nadia@example.com"},
    "items": [
      {
        "name": "Classic Beef Burger - Regular",
        "quantity": 2,
        "unit_price": "350.00",
        "total_price": "800.00",
        "addons": [{"name": "Extra Cheese", "price": "40.00"}],
        "modifiers": [{"group": "Spice level", "name": "Hot", "extra_price": "10.00"}],
        "note": "Well done"
      }
    ],
    "subtotal": "1180.00",
    "offer_code": "BURGER10",
    "discount_amount": "80.00",
    "vat_tax_percentage": "5.00",
    "tax_amount": "55.00",
    "service_charge": "0.00",
    "delivery_charge": "0.00",
    "total": "1155.00",
    "paid_amount": "1155.00",
    "due_amount": "0.00",
    "payment_status": "PAID",
    "payments": [
      {
        "method": "CARD",
        "method_display": "Card",
        "amount": "100.00",
        "loyalty_points": null,
        "transaction_reference": "POS-7781",
        "paid_at": "2026-10-22T04:20:02.441675+06:00"
      }
    ],
    "loyalty": {"points_earned": 11, "points_redeemed": 50, "points_balance": 11},
    "notes": "No onion, extra napkins"
  }
}
```

### Print Receipt (HTML)

`GET /api/orders/{id}/receipt/print/` · **Who:** Anyone who can see the order

A printable page (80 mm thermal width, also fine on A4). Load it with the `Authorization` header, e.g. into an iframe, and call `print()`.

**Response** `200`:

```html
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Receipt ORD-20261022-0001</title>
…
```

### Email Receipt

`POST /api/orders/{id}/receipt/email/` · **Who:** Business admin, branch staff

Body `{"email": "…"}` is optional; without it the receipt goes to the customer's email (`400` if they have none). `503` if the mail server fails.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Receipt sent to nadia@example.com", "data": {"email": "nadia@example.com"}}
```

## Payments

Money received for an order; one order can have several (split payments). Business admins and branch staff manage payments; super admins can read. Only `COMPLETED` payments count toward `paid_amount`; they can never exceed `payable_amount`. Payments do not free tables.

### Create Payment

`POST /api/payments/` · **Who:** Business admin, branch staff

**Request:**

```json
{
  "order_id": "6744625b-c8b7-49fc-b1ff-35bdb18f37e4",
  "amount": "1005.00",
  "payment_method": "CASH",
  "status": "COMPLETED",
  "notes": "Cash at counter"
}
```

| Field | Required | Notes |
| --- | --- | --- |
| `order_id` | Yes | Cannot change later. |
| `amount` | Yes | ≥ 0.01. |
| `payment_method` | Yes | `CASH`, `CARD`, `MOBILE_BANKING`, `BANK_TRANSFER`, `LOYALTY_POINTS`, `OTHER`. |
| `status` | No | `COMPLETED` (default), `PENDING`, `FAILED`, `REFUNDED`. |
| `transaction_reference`, `notes` | No |  |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "5e329dc6-973f-4ada-9c76-cd4de6395758",
    "order_id": "6744625b-c8b7-49fc-b1ff-35bdb18f37e4",
    "order_number": "ORD-20261022-0001",
    "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
    "amount": "1005.00",
    "payment_method": "CASH",
    "loyalty_points": 0,
    "status": "COMPLETED",
    "transaction_reference": "",
    "notes": "Cash at counter",
    "received_by": "a9c1397c-8e6b-41fb-a351-e2c040b873bc",
    "created_at": "2026-10-21T22:20:02.432473Z",
    "updated_at": "2026-10-21T22:20:02.432486Z"
  }
}
```

### Pay with Loyalty Points

`POST /api/payments/` · **Who:** Business admin, branch staff

`amount` = `loyalty_points` × `point_value` (a sent amount is ignored). Needs loyalty enabled, a customer on the order with enough points, `min_redeem_points` and `max_redeem_percent`. Refunding or deleting it returns the points. Only `status` and `notes` can change.

**Request:**

```json
{"order_id": "6744625b-c8b7-49fc-b1ff-35bdb18f37e4", "payment_method": "LOYALTY_POINTS", "loyalty_points": 50}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "6a088a14-9041-4bf6-9172-1ce04b0a6435",
    "amount": "50.00",
    "loyalty_points": 50,
    "payment_method": "LOYALTY_POINTS",
    "status": "COMPLETED",
    "…": "same fields as the Create Payment response"
  }
}
```

### List Payments

`GET /api/payments/?order_id=6744625b-c8b7-49fc-b1ff-35bdb18f37e4` · **Who:** Business admin, branch staff, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `order_id`, `branch_id`, `status`, `payment_method` | Filters. |
| `search` | Order number, reference, notes. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 3,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [{"id": "56e46da9-a849-4b93-9a73-5ad20b284c73", "…": "same fields as the Create Payment response"}]
}
```

### Get Payment

`GET /api/payments/{id}/` · **Who:** Business admin, branch staff, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "5e329dc6-973f-4ada-9c76-cd4de6395758", "…": "same fields as the Create Payment response"}
}
```

### Update Payment (PATCH)

`PATCH /api/payments/{id}/` · **Who:** Business admin, branch staff

Example: confirm a pending card payment. To refund, set `status: REFUNDED`.

**Request:**

```json
{"status": "COMPLETED"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "56e46da9-a849-4b93-9a73-5ad20b284c73",
    "status": "COMPLETED",
    "…": "same fields as the Create Payment response"
  }
}
```

### Update Payment (PUT)

`PUT /api/payments/{id}/` · **Who:** Business admin, branch staff

**Request:**

```json
{
  "order_id": "6744625b-c8b7-49fc-b1ff-35bdb18f37e4",
  "amount": "1005.00",
  "payment_method": "CASH",
  "status": "COMPLETED",
  "transaction_reference": "",
  "notes": "Cash at counter, drawer 2"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "5e329dc6-973f-4ada-9c76-cd4de6395758",
    "order_id": "6744625b-c8b7-49fc-b1ff-35bdb18f37e4",
    "amount": "1005.00",
    "payment_method": "CASH",
    "status": "COMPLETED",
    "transaction_reference": "",
    "notes": "Cash at counter, drawer 2",
    "…": "same fields as the Create Payment response"
  }
}
```

### Delete Payment

`DELETE /api/payments/{id}/` · **Who:** Business admin, branch staff

Removes the record and recalculates the order. Use `status: REFUNDED` to keep history instead.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Kitchen

Each order gets one kitchen ticket automatically, and each order line a ticket item. Status changes flow back to the order lines (`kitchen_status`). Business admins and branch staff work the kitchen; super admins can read.

Ticket status: `NEW` → `ACCEPTED` → `IN_PROGRESS` → `READY` → `SERVED` (or `CANCELLED`). Item status: `PENDING` → `PREPARING` → `READY` → `SERVED` (or `CANCELLED`). Action bodies take an optional `note`. Cancelling items gives their stock back.

### List Kitchen Tickets

`GET /api/kitchen-tickets/?branch_id=06cc46af-bd32-44d0-8abb-f1a3d0a0353c` · **Who:** Business admin, branch staff, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id`, `status`, `priority`, `order_id`, `date` | Filters. |
| `ordering` | `ticket_number`, `priority`, `status`, `received_at`, `created_at`. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [
    {
      "id": "8418aaf6-0bce-4f01-bcd3-53fe4d6424b8",
      "order_id": "6744625b-c8b7-49fc-b1ff-35bdb18f37e4",
      "order_number": "ORD-20261022-0001",
      "business": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
      "branch": {
        "id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
        "name": "Gulshan Branch",
        "address": "42 Food Street, Dhaka",
        "phone_number": "01700000010",
        "status": "active",
        "business_id": "9ddc5b92-34bc-4a5d-8a1e-fe6c94bfb443",
        "business_name": "Demo Restaurant"
      },
      "ticket_number": "KIT-20261022-0001",
      "status": "NEW",
      "priority": "NORMAL",
      "received_at": "2026-10-21T22:20:02.274979Z",
      "accepted_at": null,
      "ready_at": null,
      "served_at": null,
      "notes": null,
      "items": [
        {
          "id": "de5a0941-0ce5-45cb-92e6-4656a3c6d001",
          "order_item_id": "60dc6ffd-b0cb-4e9f-bf5b-96aec76135f7",
          "item_name": "Classic Beef Burger - Regular",
          "quantity": 2,
          "status": "PENDING",
          "addons": [{"id": "2a543eff-8e85-4eae-98e2-0ea2806d95a9", "name": "Extra Cheese"}],
          "modifiers": [{"id": "25fc39b3-fccc-4a7a-b513-d0b4425532bc", "group_name": "Spice level", "name": "Hot"}],
          "started_at": null,
          "ready_at": null,
          "served_at": null,
          "note": "Well done",
          "assignments": [],
          "status_logs": [],
          "created_at": "2026-10-21T22:20:02.384014Z",
          "updated_at": "2026-10-21T22:20:02.384029Z"
        }
      ],
      "assignments": [],
      "created_at": "2026-10-21T22:20:02.275104Z",
      "updated_at": "2026-10-21T22:20:02.391110Z"
    }
  ]
}
```

### Get Kitchen Ticket

`GET /api/kitchen-tickets/{id}/` · **Who:** Business admin, branch staff, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "8418aaf6-0bce-4f01-bcd3-53fe4d6424b8", "…": "same fields as the List Kitchen Tickets response"}
}
```

### Update Kitchen Ticket (PATCH)

`PATCH /api/kitchen-tickets/{id}/` · **Who:** Business admin, branch staff

Only `priority` (`LOW`, `NORMAL`, `HIGH`, `URGENT`) and `notes`.

**Request:**

```json
{"priority": "HIGH", "notes": "Birthday table"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "8418aaf6-0bce-4f01-bcd3-53fe4d6424b8",
    "priority": "HIGH",
    "notes": "Birthday table",
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Create Kitchen Ticket (Not Allowed)

`POST /api/kitchen-tickets/` · **Who:** Business admin, branch staff

Tickets are only created by orders.

No request body.

**Response** `405`:

```json
{"detail": "Kitchen tickets are created automatically when orders are created."}
```

### Accept Kitchen Ticket

`POST /api/kitchen-tickets/{id}/accept/` · **Who:** Business admin, branch staff

**Request:**

```json
{"note": "On it"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen ticket updated successfully",
  "data": {
    "id": "8418aaf6-0bce-4f01-bcd3-53fe4d6424b8",
    "status": "ACCEPTED",
    "accepted_at": "2026-10-21T22:20:02.567584Z",
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Start Kitchen Ticket

`POST /api/kitchen-tickets/{id}/start/` · **Who:** Business admin, branch staff

Sets the ticket `IN_PROGRESS` and its pending items `PREPARING`.

**Request:**

```json
{"note": "Started"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen ticket updated successfully",
  "data": {
    "id": "8418aaf6-0bce-4f01-bcd3-53fe4d6424b8",
    "status": "IN_PROGRESS",
    "items": [
      {
        "id": "de5a0941-0ce5-45cb-92e6-4656a3c6d001",
        "order_item_id": "60dc6ffd-b0cb-4e9f-bf5b-96aec76135f7",
        "item_name": "Classic Beef Burger - Regular",
        "quantity": 2,
        "status": "PREPARING",
        "addons": [{"id": "2a543eff-8e85-4eae-98e2-0ea2806d95a9", "name": "Extra Cheese"}],
        "modifiers": [{"id": "25fc39b3-fccc-4a7a-b513-d0b4425532bc", "group_name": "Spice level", "name": "Hot"}],
        "started_at": "2026-10-21T22:20:02.605678Z",
        "ready_at": null,
        "served_at": null,
        "note": "Well done",
        "assignments": [],
        "status_logs": [
          {
            "id": "dcbc6620-6b38-4e62-bd59-b6a835e9d223",
            "previous_status": "PENDING",
            "new_status": "PREPARING",
            "changed_by_id": "4e9f6070-dc42-41e9-9b23-41f234a60bc1",
            "changed_by_email": "cook@example.com",
            "note": "Started",
            "created_at": "2026-10-21T22:20:02.607030Z"
          }
        ],
        "created_at": "2026-10-21T22:20:02.384014Z",
        "updated_at": "2026-10-21T22:20:02.606031Z"
      }
    ],
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Mark Kitchen Ticket Ready

`POST /api/kitchen-tickets/{id}/mark-ready/` · **Who:** Business admin, branch staff

**Request:**

```json
{"note": "All ready"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen ticket updated successfully",
  "data": {
    "id": "8418aaf6-0bce-4f01-bcd3-53fe4d6424b8",
    "status": "READY",
    "ready_at": "2026-10-21T22:20:02.735137Z",
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Mark Kitchen Ticket Served

`POST /api/kitchen-tickets/{id}/mark-served/` · **Who:** Business admin, branch staff

**Request:**

```json
{"note": "Served to table"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen ticket updated successfully",
  "data": {
    "id": "8418aaf6-0bce-4f01-bcd3-53fe4d6424b8",
    "status": "SERVED",
    "served_at": "2026-10-21T22:20:02.762774Z",
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Cancel Kitchen Ticket

`POST /api/kitchen-tickets/{id}/cancel/` · **Who:** Business admin, branch staff

**Request:**

```json
{"note": "Order cancelled"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen ticket updated successfully",
  "data": {
    "id": "58b2918a-1977-4e71-9c7b-5f49d928bd74",
    "status": "CANCELLED",
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Assign Staff to Ticket

`POST /api/kitchen-tickets/{id}/assign-staff/` · **Who:** Business admin, branch staff

`staff_id`: an active `KITCHEN` or `MANAGER` staff member of the branch.

**Request:**

```json
{"staff_id": "21a5edf7-2179-4110-8eb9-ed96263f9d04", "note": "Grill station"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen staff assigned successfully",
  "data": {
    "id": "8418aaf6-0bce-4f01-bcd3-53fe4d6424b8",
    "assignments": [
      {
        "id": "a00edffd-ae63-4af5-a811-533aba8263c3",
        "staff": {"id": "21a5edf7-2179-4110-8eb9-ed96263f9d04", "full_name": "Kamal Cook", "…": "Staff object"},
        "assigned_by_id": "bc48dac9-95e2-4699-bb3c-93ad41808672",
        "assigned_at": "2026-10-21T22:20:02.586505Z",
        "unassigned_at": null,
        "is_active": true,
        "note": "Grill station",
        "created_at": "2026-10-21T22:20:02.586614Z",
        "updated_at": "2026-10-21T22:20:02.586626Z"
      }
    ],
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Unassign Staff from Ticket

`POST /api/kitchen-tickets/{id}/unassign-staff/` · **Who:** Business admin, branch staff

**Request:**

```json
{"staff_id": "21a5edf7-2179-4110-8eb9-ed96263f9d04"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen staff unassigned successfully",
  "data": {
    "id": "8418aaf6-0bce-4f01-bcd3-53fe4d6424b8",
    "assignments": [
      {
        "id": "a00edffd-ae63-4af5-a811-533aba8263c3",
        "staff": {"id": "21a5edf7-2179-4110-8eb9-ed96263f9d04", "full_name": "Kamal Cook", "…": "Staff object"},
        "assigned_by_id": "bc48dac9-95e2-4699-bb3c-93ad41808672",
        "assigned_at": "2026-10-21T22:20:02.586505Z",
        "unassigned_at": "2026-10-21T22:20:02.793010Z",
        "is_active": false,
        "note": "Grill station",
        "created_at": "2026-10-21T22:20:02.586614Z",
        "updated_at": "2026-10-21T22:20:02.586626Z"
      }
    ],
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### List Kitchen Ticket Items

`GET /api/kitchen-ticket-items/?ticket_id=8418aaf6-0bce-4f01-bcd3-53fe4d6424b8` · **Who:** Business admin, branch staff, super admin

Query parameters:

| Name | Notes |
| --- | --- |
| `ticket_id`, `status`, `branch_id` | Filters. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 2,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": [
    {
      "id": "de5a0941-0ce5-45cb-92e6-4656a3c6d001",
      "order_item_id": "60dc6ffd-b0cb-4e9f-bf5b-96aec76135f7",
      "item_name": "Classic Beef Burger - Regular",
      "quantity": 2,
      "status": "PREPARING",
      "addons": [{"id": "2a543eff-8e85-4eae-98e2-0ea2806d95a9", "name": "Extra Cheese"}],
      "modifiers": [{"id": "25fc39b3-fccc-4a7a-b513-d0b4425532bc", "group_name": "Spice level", "name": "Hot"}],
      "started_at": "2026-10-21T22:20:02.605678Z",
      "ready_at": null,
      "served_at": null,
      "note": "Well done",
      "assignments": [],
      "status_logs": [
        {
          "id": "dcbc6620-6b38-4e62-bd59-b6a835e9d223",
          "previous_status": "PENDING",
          "new_status": "PREPARING",
          "changed_by_id": "4e9f6070-dc42-41e9-9b23-41f234a60bc1",
          "changed_by_email": "cook@example.com",
          "note": "Started",
          "created_at": "2026-10-21T22:20:02.607030Z"
        }
      ],
      "created_at": "2026-10-21T22:20:02.384014Z",
      "updated_at": "2026-10-21T22:20:02.606031Z"
    }
  ]
}
```

### Get Kitchen Ticket Item

`GET /api/kitchen-ticket-items/{id}/` · **Who:** Business admin, branch staff, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "de5a0941-0ce5-45cb-92e6-4656a3c6d001", "…": "same fields as the List Kitchen Ticket Items response"}
}
```

### Update Kitchen Ticket Item (PATCH)

`PATCH /api/kitchen-ticket-items/{id}/` · **Who:** Business admin, branch staff

Only `note`.

**Request:**

```json
{"note": "Medium well"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "de5a0941-0ce5-45cb-92e6-4656a3c6d001",
    "note": "Medium well",
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Create Kitchen Ticket Item (Not Allowed)

`POST /api/kitchen-ticket-items/` · **Who:** Business admin, branch staff

No request body.

**Response** `405`:

```json
{"detail": "Kitchen ticket items are created automatically from order items."}
```

### Start Kitchen Ticket Item

`POST /api/kitchen-ticket-items/{id}/start/` · **Who:** Business admin, branch staff

**Request:**

```json
{"note": "Grilling"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen item updated successfully",
  "data": {
    "id": "de5a0941-0ce5-45cb-92e6-4656a3c6d001",
    "status": "PREPARING",
    "started_at": "2026-10-21T22:20:02.605678Z",
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Mark Kitchen Ticket Item Ready

`POST /api/kitchen-ticket-items/{id}/mark-ready/` · **Who:** Business admin, branch staff

**Request:**

```json
{"note": "Ready for pickup"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen item updated successfully",
  "data": {
    "id": "de5a0941-0ce5-45cb-92e6-4656a3c6d001",
    "status": "READY",
    "ready_at": "2026-10-21T22:20:02.688868Z",
    "status_logs": [
      {
        "id": "068cfe3b-c811-44f3-a630-28486bf64f72",
        "previous_status": "PREPARING",
        "new_status": "READY",
        "changed_by_id": "4e9f6070-dc42-41e9-9b23-41f234a60bc1",
        "changed_by_email": "cook@example.com",
        "note": "Ready for pickup",
        "created_at": "2026-10-21T22:20:02.690182Z"
      }
    ],
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Mark Kitchen Ticket Item Served

`POST /api/kitchen-ticket-items/{id}/mark-served/` · **Who:** Business admin, branch staff

**Request:**

```json
{"note": "Served"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen item updated successfully",
  "data": {
    "id": "de5a0941-0ce5-45cb-92e6-4656a3c6d001",
    "status": "SERVED",
    "served_at": "2026-10-21T22:20:02.704084Z",
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Cancel Kitchen Ticket Item

`POST /api/kitchen-ticket-items/{id}/cancel/` · **Who:** Business admin, branch staff

**Request:**

```json
{"note": "Guest changed their mind"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen item updated successfully",
  "data": {
    "id": "9937c6b1-9e3d-4952-a17b-c5cd41e464b4",
    "status": "CANCELLED",
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Assign Staff to Ticket Item

`POST /api/kitchen-ticket-items/{id}/assign-staff/` · **Who:** Business admin, branch staff

**Request:**

```json
{"staff_id": "21a5edf7-2179-4110-8eb9-ed96263f9d04", "note": "Patties"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen staff assigned successfully",
  "data": {
    "id": "de5a0941-0ce5-45cb-92e6-4656a3c6d001",
    "assignments": [
      {
        "id": "399956e8-50ae-4b8d-81ef-dc67a1cebdbe",
        "staff": {"id": "21a5edf7-2179-4110-8eb9-ed96263f9d04", "full_name": "Kamal Cook", "…": "Staff object"},
        "assigned_by_id": "bc48dac9-95e2-4699-bb3c-93ad41808672",
        "assigned_at": "2026-10-21T22:20:02.659093Z",
        "started_at": null,
        "completed_at": null,
        "is_active": true,
        "note": "Patties",
        "created_at": "2026-10-21T22:20:02.659205Z",
        "updated_at": "2026-10-21T22:20:02.659218Z"
      }
    ],
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Unassign Staff from Ticket Item

`POST /api/kitchen-ticket-items/{id}/unassign-staff/` · **Who:** Business admin, branch staff

**Request:**

```json
{"staff_id": "21a5edf7-2179-4110-8eb9-ed96263f9d04"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen staff unassigned successfully",
  "data": {
    "id": "de5a0941-0ce5-45cb-92e6-4656a3c6d001",
    "assignments": [
      {
        "id": "399956e8-50ae-4b8d-81ef-dc67a1cebdbe",
        "staff": {"id": "21a5edf7-2179-4110-8eb9-ed96263f9d04", "full_name": "Kamal Cook", "…": "Staff object"},
        "assigned_by_id": "bc48dac9-95e2-4699-bb3c-93ad41808672",
        "assigned_at": "2026-10-21T22:20:02.659093Z",
        "started_at": "2026-10-21T22:20:02.672026Z",
        "completed_at": "2026-10-21T22:20:02.688868Z",
        "is_active": false,
        "note": "Patties",
        "created_at": "2026-10-21T22:20:02.659205Z",
        "updated_at": "2026-10-21T22:20:02.659218Z"
      }
    ],
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Kitchen Dashboard

`GET /api/kitchen-dashboard/?branch_id=06cc46af-bd32-44d0-8abb-f1a3d0a0353c` · **Who:** Business admin, branch staff, super admin

Ticket counts by status and priority. Read-only (`POST` returns `405`).

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen dashboard retrieved successfully",
  "data": {
    "new_tickets": 0,
    "accepted_tickets": 0,
    "in_progress_tickets": 0,
    "ready_tickets": 0,
    "served_tickets": 1,
    "cancelled_tickets": 0,
    "delayed_tickets": 0,
    "average_prep_seconds": 0,
    "tickets_by_priority": [{"priority": "HIGH", "count": 1}]
  }
}
```

## Reports

Read-only reports. Business admins see all branches (or one with `branch_id`); managers and other allowed staff see their own branch. Super admins must pass `business_id` or `branch_id`. Every report includes the business `currency`.

Common query parameters: `branch_id`; `date_from` + `date_to` (`YYYY-MM-DD`, both or neither, max 366 days, default the last 30 days, branch local dates).

### Dashboard

`GET /api/reports/dashboard/` · **Who:** Business admin, manager

Today's snapshot (branch local "today"). `sales_today.collected` = payments received today for any order; `paid` = what today's orders have paid. `open_orders` = all unpaid/partial orders and what they owe.

**Response** `200`:

```json
{
  "success": true,
  "message": "Dashboard retrieved successfully",
  "data": {
    "date_from": "2026-10-22",
    "date_to": "2026-10-22",
    "branches": [{"id": "4d22f47f-d9a3-4887-ad3a-9e47003e67ce", "name": "Airport Branch", "time_zone": "Asia/Dhaka"}],
    "sales_today": {
      "orders": 2,
      "gross_sales": "1240.00",
      "discount": "80.00",
      "tax": "58.00",
      "service_charge": "0.00",
      "delivery_charge": "0.00",
      "net_sales": "1218.00",
      "paid": "1155.00",
      "outstanding": "63.00",
      "average_order_value": "609.00",
      "collected": "1155.00"
    },
    "sales_yesterday": {"orders": 0, "net_sales": "0.00"},
    "open_orders": {"count": 1, "due": "63.00"},
    "tables": {"total": 3, "occupied": 0, "reserved": 0, "available": 3},
    "reservations_today": {"total": 1, "upcoming": 0, "seated": 0, "no_show": 1},
    "kitchen": {"new": 1, "accepted": 0, "in_progress": 0, "ready": 0},
    "low_stock_count": 2,
    "top_items_today": [
      {
        "item_name": "Classic Beef Burger - Regular",
        "menu_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
        "combo_id": null,
        "quantity": 2,
        "revenue": "800.00",
        "orders": 1
      }
    ],
    "currency": {"code": "BDT", "name": "Bangladeshi Taka", "symbol": "৳"}
  }
}
```

### Sales Report

`GET /api/reports/sales/?date_from=2026-10-16&date_to=2026-10-22&group_by=day` · **Who:** Business admin, manager

`group_by`: `day` (default), `week`, `month`. `gross_sales` = sum of subtotals; `net_sales` = sum of payable amounts; `outstanding` = what unpaid/partial orders owe. `series` lists only periods with orders.

**Response** `200`:

```json
{
  "success": true,
  "message": "Report retrieved successfully",
  "data": {
    "date_from": "2026-10-16",
    "date_to": "2026-10-22",
    "summary": {
      "orders": 2,
      "gross_sales": "1240.00",
      "discount": "80.00",
      "tax": "58.00",
      "service_charge": "0.00",
      "delivery_charge": "0.00",
      "net_sales": "1218.00",
      "paid": "1155.00",
      "outstanding": "63.00",
      "average_order_value": "609.00"
    },
    "series": [{"period": "2026-10-22", "orders": 2, "net_sales": "1218.00"}],
    "by_order_type": [{"order_type": "DINE_IN", "orders": 1, "net_sales": "1155.00"}],
    "by_payment_status": [{"payment_status": "PAID", "orders": 1}],
    "by_branch": [
      {
        "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
        "branch_name": "Gulshan Branch",
        "orders": 2,
        "net_sales": "1218.00"
      }
    ],
    "currency": {"code": "BDT", "name": "Bangladeshi Taka", "symbol": "৳"}
  }
}
```

### Payments Report

`GET /api/reports/payments/` · **Who:** Business admin, manager

Money by payment method and status (`LOYALTY_POINTS` is its own method).

**Response** `200`:

```json
{
  "success": true,
  "message": "Report retrieved successfully",
  "data": {
    "date_from": "2026-09-23",
    "date_to": "2026-10-22",
    "totals": {"payments": 3, "completed": "1155.00", "pending": "0.00", "refunded": "0.00", "failed": "0.00"},
    "by_method": [
      {
        "payment_method": "CARD",
        "count": 1,
        "completed": "100.00",
        "pending": "0.00",
        "refunded": "0.00",
        "failed": "0.00"
      }
    ],
    "currency": {"code": "BDT", "name": "Bangladeshi Taka", "symbol": "৳"}
  }
}
```

### Top Items Report

`GET /api/reports/top-items/?sort=revenue&limit=5` · **Who:** Business admin, manager

`sort`: `quantity` (default) or `revenue`; `limit` 1–50 (default 10). Grouped by the line name, so variants are separate. Cancelled lines are left out.

**Response** `200`:

```json
{
  "success": true,
  "message": "Report retrieved successfully",
  "data": {
    "date_from": "2026-09-23",
    "date_to": "2026-10-22",
    "items": [
      {
        "item_name": "Classic Beef Burger - Regular",
        "menu_item_id": "8ea57832-f55c-49bd-8037-0f04478fa085",
        "combo_id": null,
        "quantity": 2,
        "revenue": "800.00",
        "orders": 1
      }
    ],
    "currency": {"code": "BDT", "name": "Bangladeshi Taka", "symbol": "৳"}
  }
}
```

### Inventory Report

`GET /api/reports/inventory/?branch_id=06cc46af-bd32-44d0-8abb-f1a3d0a0353c` · **Who:** Business admin, manager, inventory manager, warehouse incharge

`stock_value`, `by_warehouse` and `low_stock` are current; `movements` and `top_wastage` cover the dates. `limit` applies to wastage.

**Response** `200`:

```json
{
  "success": true,
  "message": "Report retrieved successfully",
  "data": {
    "date_from": "2026-09-23",
    "date_to": "2026-10-22",
    "stock_value": "5570.00",
    "by_warehouse": [
      {
        "warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
        "warehouse_name": "Gulshan Main Store",
        "branch_id": "06cc46af-bd32-44d0-8abb-f1a3d0a0353c",
        "branch_name": "Gulshan Branch",
        "items": 2,
        "stock_value": "5570.00"
      }
    ],
    "low_stock": [
      {
        "ingredient_id": "2c2adc95-c7ad-4c7e-9921-f15aeb334d51",
        "ingredient_name": "Burger bun",
        "unit": "pc",
        "warehouse_id": "b40c47c1-efe0-40cd-a252-7b0c004f72bc",
        "warehouse_name": "Gulshan Main Store",
        "branch_name": "Gulshan Branch",
        "quantity": "22.000",
        "reorder_level": "30.000"
      }
    ],
    "movements": [{"movement_type": "ADJUSTMENT_OUT", "count": 1, "value": "-1125.00"}],
    "top_wastage": [
      {
        "ingredient_id": "ac394742-8bfa-4041-bfed-39cf0ef692f6",
        "ingredient_name": "Beef mince",
        "unit": "kg",
        "quantity": "0.500",
        "value": "400.00"
      }
    ],
    "currency": {"code": "BDT", "name": "Bangladeshi Taka", "symbol": "৳"}
  }
}
```

### Purchases Report

`GET /api/reports/purchases/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

Purchase totals by supplier and status, by `purchase_date`. Cancelled orders are left out.

**Response** `200`:

```json
{
  "success": true,
  "message": "Report retrieved successfully",
  "data": {
    "date_from": "2026-09-23",
    "date_to": "2026-10-22",
    "summary": {"purchase_orders": 1, "total": "9600.00", "paid": "5000.00", "due": "4600.00"},
    "by_supplier": [
      {
        "supplier_id": "2e3e6ac1-82d6-4b05-a559-776102374163",
        "supplier_name": "Fresh Meat Co.",
        "purchase_orders": 1,
        "total": "9600.00",
        "paid": "5000.00",
        "due": "4600.00"
      }
    ],
    "by_status": [{"status": "RECEIVED", "purchase_orders": 1, "total": "9600.00"}],
    "currency": {"code": "BDT", "name": "Bangladeshi Taka", "symbol": "৳"}
  }
}
```

## Real-Time Updates (WebSocket)

POS, kitchen and floor-plan screens can listen for changes instead of polling.

```
wss://stokogenrestuapi.mrshakil.com/ws/updates/?token=<access_token>
wss://stokogenrestuapi.mrshakil.com/ws/updates/?token=<access_token>&branch_id=<branch-uuid>
```

The access token goes in the query string (browsers cannot set headers on a WebSocket). An expired token, a token from before a password change, an inactive user or a user who must change their temporary password is refused.

| User | Receives |
| --- | --- |
| Business admin | All branches of the business, or only `branch_id`. |
| Branch staff | Their own branch. |
| Super admin | Must pass `branch_id`. |

Close codes: `4401` not signed in / bad token, `4403` no access to the branch. (Before the socket opens, a refused upgrade shows as HTTP `403`.)

First message:

```json
{"type": "connected", "branch_ids": ["branch-uuid"]}
```

Events tell what changed; fetch details over REST:

```json
{"type": "order.updated", "branch_id": "branch-uuid", "id": "order-uuid", "sent_at": "2026-10-22T07:40:00.123456+00:00",
 "order_number": "ORD-20261022-0001", "order_type": "DINE_IN", "payment_status": "PAID"}
```

| `type` | When | Extra fields |
| --- | --- | --- |
| `order.created`, `order.updated` | An order is created or changed, including payments added, refunded or deleted. | `order_number`, `order_type`, `payment_status` |
| `order.deleted` | An order is deleted. | `order_number` |
| `kitchen_ticket.created`, `kitchen_ticket.updated` | A ticket is created, or it or one of its items changes. | `ticket_number`, `order_id`, `status`, `priority` |
| `kitchen_ticket.deleted` | A ticket is deleted. | `ticket_number` |
| `reservation.created`, `reservation.updated`, `reservation.deleted` | A reservation changes (table `RESERVED` status may change). | `status`, `reservation_date`, `reservation_time` |

- Events are sent after the change is saved, at most one per record per request.
- Send `{"type": "ping"}` every 30–60 seconds; the server answers `{"type": "pong"}`.
- Events missed while disconnected are not replayed: refetch the screen's data after reconnecting.

## OpenAPI and Swagger

| URL | What |
| --- | --- |
| `/api/docs/` | Swagger UI. Click **Authorize** and paste an access token to try endpoints. |
| `/api/redoc/` | ReDoc reference. |
| `/api/schema/` | OpenAPI 3 spec (YAML; `?format=json` for JSON), e.g. to generate a typed client. |

The spec is generated from the code and lists every endpoint, parameter and field. Business rules and examples are in this document. On production these URLs need `API_DOCS_PUBLIC=True` on the server; otherwise they return `404`.
