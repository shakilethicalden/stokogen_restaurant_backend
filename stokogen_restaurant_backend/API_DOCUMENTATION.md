# Stokogen Restaurant Backend API Documentation

Base URL:

```
https://stokogenrestuapi.mrshakil.com
```

Authentication uses JWT bearer tokens from `djangorestframework-simplejwt`.

An OpenAPI 3 spec generated from the code is served at `/api/schema/`, with Swagger UI at `/api/docs/` and ReDoc at `/api/redoc/` (see [OpenAPI Spec](#openapi-spec)). Live updates for POS and kitchen screens use the WebSocket at `/ws/updates/` (see [Real-Time Updates](#real-time-updates)).

```http
Authorization: Bearer <access_token>
Content-Type: application/json
```

Paginated list endpoints return:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 1,
  "total_pages": 1,
  "current_page": 1,
  "next": null,
  "previous": null,
  "data": []
}
```

Create, retrieve, update, delete, and custom action endpoints commonly return:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {}
}
```

## Roles

| Role           | Value                                                                    | Notes                                                                                                     |
| -------------- | ------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------- |
| Super Admin    | `SUPER_ADMIN`                                                          | Can manage plans, plan limits, coupons, businesses, and subscriptions.                                    |
| Business Admin | `BUSINESS_ADMIN`                                                       | Can register a business, view own business, own subscriptions, current subscription, and billing history. |
| Staff roles    | `MANAGER`, `CASHIER`, `WAITER`, `KITCHEN`, `INVENTORY_MANAGER`, `WAREHOUSE_INCHARGE` | Login accounts are created through `POST /api/staff/` with a temporary password that must be changed on first login. |

## Authentication

### Register Super Admin

`POST /api/auth/register/super-admin/`

Permission: Public

Request:

```json
{
  "email": "superadmin@example.com",
  "password": "StrongPass123",
  "password_confirm": "StrongPass123"
}
```

The user `username` is generated from the submitted `email`.

Success: `201 Created`

```json
{
  "message": "Super admin registered successfully.",
  "user": {
    "id": "uuid",
    "username": "superadmin@example.com",
    "email": "superadmin@example.com",
    "role": "SUPER_ADMIN",
    "business_id": null,
    "staff_id": null,
    "branch_id": null,
    "staff_role": null
  }
}
```

Registration endpoints do not issue JWT tokens. Use `POST /api/auth/login/` after registration to get access and refresh tokens.

Validation:

| Status  | Reason                                                                               |
| ------- | ------------------------------------------------------------------------------------ |
| `400` | Passwords do not match, password too short, duplicate email, or invalid field value. |

### Login

`POST /api/auth/login/`

Permission: Public

Request:

```json
{
  "email": "superadmin@example.com",
  "password": "StrongPass123"
}
```

Success: `200 OK`

```json
{
  "message": "Login successful.",
  "user": {
    "id": "uuid",
    "username": "superadmin@example.com",
    "email": "superadmin@example.com",
    "role": "SUPER_ADMIN",
    "business_id": null,
    "staff_id": null,
    "branch_id": null,
    "staff_role": null
  },
  "tokens": {
    "refresh": "jwt-refresh-token",
    "access": "jwt-access-token"
  }
}
```

### Refresh Token

`POST /api/auth/token/refresh/`

Permission: Public

Request:

```json
{
  "refresh": "jwt-refresh-token"
}
```

Success: `200 OK`

```json
{
  "access": "new-jwt-access-token",
  "refresh": "new-jwt-refresh-token"
}
```

Because token rotation is enabled, clients should store the new refresh token returned by this endpoint.

### Current User

`GET /api/auth/me/`

Permission: Authenticated

Success: `200 OK`

```json
{
  "user": {
    "id": "uuid",
    "username": "owner",
    "email": "owner@example.com",
    "role": "BUSINESS_ADMIN",
    "business_id": "business-uuid",
    "staff_id": null,
    "branch_id": null,
    "staff_role": null,
    "must_change_password": false,
    "subscription": {"status": "active", "plan_name": "Starter", "end_date": "2026-11-20T09:00:00Z", "grace_ends_at": "2026-11-23T09:00:00Z", "days_left": 30, "read_only": false}
  }
}
```

`subscription` is explained in [Subscription Expiry](#subscription-expiry).

`must_change_password` is also returned in the `user` object from login, registration and change password.

### Logout

`POST /api/auth/logout/`

Permission: Authenticated

```json
{"refresh": "<refresh_token>"}
```

Success: `200 OK` with `{"message": "Logged out successfully."}`. The refresh token is blacklisted and can no longer be used at `/api/auth/token/refresh/`. The client should also discard its access token, which stays valid until it expires.

Errors (`400`): an invalid or expired token, or a refresh token that belongs to another user.

### Password OTP Rules

Change password and forgot password both use a 6-digit code (OTP) sent to the account email, in three steps: request OTP → verify OTP → set the new password.

| Rule | Behavior |
| ---- | -------- |
| OTP lifetime | 10 minutes (`PASSWORD_OTP_TIMEOUT`, seconds). |
| Wrong attempts | After 5 wrong codes (`PASSWORD_OTP_MAX_ATTEMPTS`) the OTP stops working; request a new one. |
| New request | Requesting a new OTP cancels the previous unused one. |
| Verification token | Returned after a correct OTP. Valid for 10 minutes, usable once, and only in the same flow (a reset token cannot be used to change a password, and the other way round). |
| Rate limits | OTP requests: 5 per hour (`PASSWORD_OTP_THROTTLE_RATE`). OTP verification: 20 per hour (`PASSWORD_OTP_VERIFY_THROTTLE_RATE`). Counted per user when logged in, otherwise per IP. Extra requests return `429`. |
| Password rules | At least 8 characters, not too common, not entirely numeric, not too similar to the email, and different from the current password. |
| After success | All existing sessions are signed out: refresh tokens are blacklisted and older access tokens return `401`. `must_change_password` becomes `false`. |

Emails are sent with the `EMAIL_*` settings; the default console backend only prints them to the server log.

### Change Password

Permission: Authenticated. Works for users with a temporary password.

**Step 1: request an OTP**

`POST /api/auth/change-password/request-otp/` (no body)

```json
{"message": "An OTP has been sent to your email."}
```

**Step 2: verify the OTP**

`POST /api/auth/change-password/verify-otp/`

```json
{"otp": "482913"}
```

Success: `200 OK`

```json
{
  "message": "OTP verified. Use the verification token to set a new password.",
  "verification_token": "<verification_token>"
}
```

Error (`400`): `{"otp": ["Invalid or expired OTP."]}`, or `{"otp": ["Enter the 6-digit OTP."]}` for a badly formatted code.

**Step 3: set the new password**

`POST /api/auth/change-password/`

```json
{
  "verification_token": "<verification_token>",
  "new_password": "An0ther-Pass!2026",
  "new_password_confirm": "An0ther-Pass!2026"
}
```

Success: `200 OK`. Store the new tokens; the old ones no longer work.

```json
{
  "message": "Password changed successfully. Other sessions have been signed out.",
  "user": {"id": "uuid", "email": "owner@example.com", "must_change_password": false},
  "tokens": {"refresh": "<new_refresh_token>", "access": "<new_access_token>"}
}
```

Errors (`400`): `{"verification_token": ["Invalid or expired verification token. Verify the OTP again."]}`, or password errors on `new_password` / `new_password_confirm`. A password error does not use up the verification token, so the user can try again with the same token.

### Temporary Passwords

Business admins created through `POST /api/auth/register/business-admin/` and staff created through `POST /api/staff/` get a random 12-character temporary password, sent to their email, and `must_change_password: true`. The password is never returned by the API. Until they change it, every endpoint except `GET /api/auth/me/`, `POST /api/auth/logout/` and the three change-password endpoints returns `403`:

```json
{"detail": "You must change your temporary password before using the API."}
```

Clients should check `user.must_change_password` after login and start the change-password flow.

The login email contains the account email, the temporary password and, when the server sets `FRONTEND_LOGIN_URL`, a sign-in link. It is sent after the account is saved; if sending fails the account still exists and the error is logged. If the email does not arrive:

- Staff: an admin or manager calls [`POST /api/staff/{id}/resend-login-details/`](#resend-staff-login-details), which sends a new temporary password and makes the old one stop working.
- Anyone (including business admins): use [Forgot Password](#forgot-password). Resetting the password also clears `must_change_password`.

Accounts created before this change all had the password `12345678`. Logging in with that password now sets `must_change_password: true`, so those users must change it (with the email OTP) before using the API. To flag them all ahead of time, run once on the server:

```
python manage.py flag_default_passwords --dry-run   # list them
python manage.py flag_default_passwords
```

### Forgot Password

Permission: Public

**Step 1: request an OTP**

`POST /api/auth/password-reset/`

```json
{"email": "owner@example.com"}
```

Success: always `200 OK` with the same message, whether or not the email has an account:

```json
{"message": "If an account exists for this email, an OTP has been sent."}
```

**Step 2: verify the OTP**

`POST /api/auth/password-reset/verify-otp/`

```json
{"email": "owner@example.com", "otp": "482913"}
```

Success: `200 OK` with `verification_token`, same shape as change password step 2. A wrong code and an unknown email both return `{"otp": ["Invalid or expired OTP."]}`.

**Step 3: set the new password**

`POST /api/auth/password-reset/confirm/`

```json
{
  "email": "owner@example.com",
  "verification_token": "<verification_token>",
  "new_password": "An0ther-Pass!2026",
  "new_password_confirm": "An0ther-Pass!2026"
}
```

Success: `200 OK`

```json
{"message": "Password has been reset. Please log in with your new password."}
```

Errors (`400`): `{"verification_token": ["Invalid or expired verification token. Verify the OTP again."]}`, or password errors on `new_password` / `new_password_confirm`. The token is checked before the password, so password errors only appear with a valid token.

## Time Zones

Each business works in its own time zone, so businesses in different countries can use the same API.

- `time_zone` on the business (set at registration, default `UTC`) applies to all its branches.
- A branch can set its own `time_zone` (for a branch in another country). Empty means it uses the business zone. `effective_time_zone` on the branch shows the zone in use.
- The branch zone is used for: reservation dates and times, the "not in the past" and opening hours checks, the reservation hold window, table availability, the date in order numbers (`ORD-YYYYMMDD-0001`) and kitchen ticket numbers, and the default date of purchase orders, goods received and transfers.
- The business zone is used for the date in purchase, GRN and transfer numbers.
- Timestamps such as `created_at` are stored and returned in UTC (`...Z`). Convert them to the user's zone in the frontend.

### List Time Zones

`GET /api/time-zones/`

Permission: Public (for registration and branch forms).

```json
{
  "success": true,
  "message": "Time zones retrieved successfully",
  "data": ["Africa/Abidjan", "...", "Asia/Dhaka", "...", "UTC"]
}
```

Sending a name that is not in this list returns `400` with `{"time_zone": ["Enter a valid IANA time zone, for example Asia/Dhaka."]}`.

## Currencies

Each business has one `currency`, an ISO 4217 code such as `BDT`, `USD` or `EUR`. All amounts in that business (menu prices, orders, payments, purchases, reports, receipts) are in this currency. Amounts are not converted, and they are still stored with 2 decimal places.

- Set it at registration (`currency`, default `USD`) or change it with [Update Business](#update-business). Codes are not case-sensitive (`bdt` is saved as `BDT`).
- Businesses created before this field existed have `USD`; set the right currency for each.
- The business response includes `currency` and `currency_symbol`. Receipts and every report include `"currency": {"code", "name", "symbol"}`.
- Changing the currency only changes the label; existing amounts are not converted.
- Plan prices are the platform's own prices and are not affected.

### List Currencies

`GET /api/currencies/`

Permission: Public (for registration and business forms).

```json
{
  "success": true,
  "message": "Currencies retrieved successfully",
  "data": [{"code": "AED", "name": "UAE Dirham", "symbol": "د.إ"}, "...", {"code": "BDT", "name": "Bangladeshi Taka", "symbol": "৳"}, "..."]
}
```

An unknown code returns `400` with `{"currency": ["Enter a valid ISO 4217 currency code, for example BDT or USD."]}`.

## Plans

Plan object:

```json
{
  "id": "plan-uuid",
  "name": "Starter",
  "billing_cycle": "monthly",
  "description": "Starter monthly plan",
  "price": "29.99",
  "plan_order_id": 1,
  "limits": [
    {
      "id": "limit-uuid",
      "plan_name": "Starter",
      "code": "products",
      "label": "Products",
      "limit_value": 100,
      "is_unlimited": false
    }
  ],
  "created_at": "2026-10-10T00:00:00Z",
  "updated_at": "2026-10-10T00:00:00Z"
}
```

### List Plans

`GET /api/plans/`

Permission: Authenticated

Query parameters:

| Name          | Notes                       |
| ------------- | --------------------------- |
| `page`      | Page number.                |
| `page_size` | Items per page, max`100`. |

### Get Plan

`GET /api/plans/{id}/`

Permission: Authenticated

### Create Plan

`POST /api/plans/`

Permission: Super Admin

Request:

```json
{
  "name": "Business",
  "billing_cycle": "monthly",
  "description": "Business monthly plan",
  "price": "79.99",
  "plan_order_id": 2,
  "limits": [
    {
      "code": "staffs",
      "limit_value": 25
    }
  ]
}
```

Return Response:

```json
{
    "success": true,
    "message": "Created successfully",
    "data": {
        "id": "1311f648-c126-40cd-8916-e4672c96eb74",
        "name": "Business",
        "billing_cycle": "monthly",
        "description": "Business monthly plan",
        "price": "79.99",
        "plan_order_id": 2,
        "limits": [
            {
                "id": "97b50871-036e-4b44-b912-1c3977547b15",
                "plan_name": "Business",
                "code": "staffs",
                "label": "Staffs",
                "limit_value": 25,
                "is_unlimited": false
            }
        ],
        "created_at": "2026-10-11T17:47:24.925921Z",
        "updated_at": "2026-10-11T17:47:24.925954Z"
    }
}
```

Notes:

| Field                    | Notes                                                       |
| ------------------------ | ----------------------------------------------------------- |
| `name`                 | One of`Trail`, `Starter`, `Business`, `Enterprise`. |
| `billing_cycle`        | One of`monthly`, `yearly`.                              |
| `plan_order_id`        | Must be unique.                                             |
| `limits[].limit_value` | `null` means unlimited.                                   |

### Update Plan

`PUT /api/plans/{id}/`

`PATCH /api/plans/{id}/`

Permission: Super Admin

### Delete Plan

`DELETE /api/plans/{id}/`

Permission: Super Admin

Success: `200 OK`

```json
{
  "success": true,
  "message": "Deleted successfully",
  "data": []
}
```

### Plan Types

`GET /api/plans/types/`

Permission: Authenticated

Success:

```json
[
  {
    "code": "Starter",
    "label": "Starter"
  }
]
```

## Plan Limits

Available limit codes and how they are enforced:

| Code              | Label           | Counts                                                             | Checked when creating            |
| ----------------- | --------------- | ------------------------------------------------------------------ | -------------------------------- |
| `products`        | Products        | Menu items of the business that are not deleted                    | `POST /api/menu-items/`          |
| `branches`        | Branches        | Branches of the business                                           | `POST /api/branches/`            |
| `tables`          | Tables          | Tables in all branches                                             | `POST /api/tables/`              |
| `staffs`          | Staffs          | Staff members of the business                                      | `POST /api/staff/`               |
| `customers`       | Customers       | Customers in all branches                                          | `POST /api/customers/`           |
| `suppliers`       | Suppliers       | Suppliers of the business                                          | `POST /api/suppliers/`           |
| `purchase_orders` | Purchase Orders | Purchase orders created **this calendar month** (business time zone) | `POST /api/purchase-orders/`   |
| `sales`           | Sales           | Orders created **this calendar month** (business time zone)          | `POST /api/orders/`            |

- A limit applies when the business plan has a plan limit with that code and a `limit_value`. A missing limit, `limit_value: null`, or a business without a plan means unlimited.
- When the limit is reached, the create request returns `400`, for example `{"sales": ["Monthly sales limit reached for the current plan."]}` or `{"products": ["Product limit reached for the current plan."]}`.
- Monthly limits reset on the 1st of each month in the business time zone. Deleting records frees room for total limits (a deleted menu item no longer counts).
- See current usage with [Plan Usage](#plan-usage).

### List Plan Limits

`GET /api/plan-limits/`

Permission: Super Admin

Query parameters:

| Name                    | Notes                                                                                                         |
| ----------------------- | ------------------------------------------------------------------------------------------------------------- |
| `plan_id`             | Optional plan UUID filter.                                                                                    |
| `search`              | Searches code, label, and plan name.                                                                          |
| `ordering`            | One of`code`, `label`, `limit_value`, `created_at`, `updated_at`; prefix with `-` for descending. |
| `page`, `page_size` | Pagination.                                                                                                   |

### Get Plan Limit

`GET /api/plan-limits/{id}/`

Permission: Super Admin

### Create Plan Limit

`POST /api/plan-limits/`

Permission: Super Admin

Request:

```json
{
  "plan_id": "plan-uuid",
  "code": "staffs",
  "limit_value": 10
}
```

The API sets `label` automatically from the limit code.

### Update Plan Limit

`PUT /api/plan-limits/{id}/`

`PATCH /api/plan-limits/{id}/`

Permission: Super Admin

### Delete Plan Limit

`DELETE /api/plan-limits/{id}/`

Permission: Super Admin

### Plan Limit Types

`GET /api/plan-limits/types/`

Permission: Super Admin

Success:

```json
[
  {
    "code": "products",
    "label": "Products"
  }
]
```

## Coupons

Coupon object:

```json
{
  "id": "coupon-uuid",
  "code": "SAVE10",
  "description": "Ten percent off",
  "discount_type": "percentage",
  "discount_value": "10.00",
  "plans": [],
  "applies_to_all_plans": true,
  "valid_from": null,
  "valid_until": null,
  "usage_limit": null,
  "used_count": 0,
  "is_active": true,
  "created_by": "user-uuid",
  "created_at": "2026-10-10T00:00:00Z",
  "updated_at": "2026-10-10T00:00:00Z"
}
```

### List Coupons

`GET /api/coupons/`

Permission: Super Admin

Query parameters:

| Name                    | Notes                                                                                                                                    |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `search`              | Searches code, description, and plan name.                                                                                               |
| `ordering`            | One of`code`, `discount_type`, `discount_value`, `used_count`, `created_at`, `updated_at`; prefix with `-` for descending. |
| `page`, `page_size` | Pagination.                                                                                                                              |

### Get Coupon

`GET /api/coupons/{id}/`

Permission: Super Admin

### Create Coupon

`POST /api/coupons/`

Permission: Super Admin

Request:

```json
{
  "code": "SAVE10",
  "description": "Ten percent off",
  "discount_type": "percentage",
  "discount_value": "10.00",
  "plan_ids": ["plan-uuid"],
  "valid_from": "2026-10-10T00:00:00Z",
  "valid_until": "2026-12-31T23:59:59Z",
  "usage_limit": 100,
  "is_active": true
}
```

Return Response:

```json
{
    "success": true,
    "message": "Created successfully",
    "data": {
        "id": "476c0534-2dba-42de-aae6-4f1b0b90bd10",
        "code": "SAVE10",
        "description": "Ten percent off",
        "discount_type": "percentage",
        "discount_value": "10.00",
        "plans": [
            {
                "id": "1311f648-c126-40cd-8916-e4672c96eb74",
                "name": "Business",
                "billing_cycle": "monthly",
                "description": "Business monthly plan",
                "price": "79.99",
                "plan_order_id": 2,
                "limits": [
                    {
                        "id": "97b50871-036e-4b44-b912-1c3977547b15",
                        "plan_name": "Business",
                        "code": "staffs",
                        "label": "Staffs",
                        "limit_value": 25,
                        "is_unlimited": false
                    }
                ],
                "created_at": "2026-10-11T17:47:24.925921Z",
                "updated_at": "2026-10-11T17:47:24.925954Z"
            }
        ],
        "applies_to_all_plans": false,
        "valid_from": "2026-10-10T00:00:00Z",
        "valid_until": "2026-12-31T23:59:59Z",
        "usage_limit": 100,
        "used_count": 0,
        "is_active": true,
        "created_by": "0e68a7c8-ebd0-4ad1-9952-1a847aa9fd18",
        "created_at": "2026-10-11T17:50:33.151134Z",
        "updated_at": "2026-10-11T17:50:33.151145Z"
    }
}
```

Notes:

| Field                           | Notes                                                                 |
| ------------------------------- | --------------------------------------------------------------------- |
| `discount_type`               | `fixed` or `percentage`.                                          |
| `discount_value`              | Must be greater than zero. Percentage discounts cannot exceed`100`. |
| `plan_ids`                    | Optional. If omitted or empty, coupon applies to all plans.           |
| `valid_from`, `valid_until` | Optional.`valid_from` cannot be after `valid_until`.              |

### Update Coupon

`PUT /api/coupons/{id}/`

`PATCH /api/coupons/{id}/`

Permission: Super Admin

### Delete Coupon

`DELETE /api/coupons/{id}/`

Permission: Super Admin

### Validate Coupon

`POST /api/coupons/validate/`

Permission: Super Admin

Request:

```json
{
  "code": "SAVE10",
  "plan_id": "plan-uuid"
}
```

Success: `200 OK`

```json
{
  "success": true,
  "message": "Coupon validated successfully",
  "data": {
    "coupon": {},
    "plan": {},
    "discount_amount": "3.00",
    "final_price": "26.99"
  }
}
```

## Businesses

### Register Business Admin

`POST /api/auth/register/business-admin/`

Permission: Public

Creates a `BUSINESS_ADMIN` user, business profile, and optional initial subscription when `plan_id` is supplied.
The user `username` is generated from the submitted `email`.
A random temporary password is emailed to `email` (see [Temporary Passwords](#temporary-passwords)); the response does not include it.
For public self-registration, `business.created_by` is set to the newly created business admin. If an authenticated user calls this endpoint, `business.created_by` is set to that authenticated user.

Request:

```json
{
  "email": "owner@example.com",
  "business_name": "Demo Restaurant",
  "contact_person": "Business Owner",
  "business_address": "42 Food Street",
  "business_phone_number": "01700000001",
  "business_email": "restaurant@example.com",
  "business_website": "https://restaurant.example.com",
  "time_zone": "Asia/Dhaka",
  "currency": "BDT",
  "plan_id": "plan-uuid",
  "coupon_code": "SAVE10"
}
```

Return Response:

```json
{
    "message": "Business admin registered successfully.",
    "user": {
        "id": "47e1a51c-7549-48b1-b7fe-2971c2fc210b",
        "username": "owner3@example.com",
        "email": "owner3@example.com",
        "role": "BUSINESS_ADMIN",
        "business_id": "8773398a-ab92-4804-8dda-edb808d14805",
        "staff_id": null,
        "branch_id": null,
        "staff_role": null
    },
    "business": {
        "id": "8773398a-ab92-4804-8dda-edb808d14805",
        "name": "Demo3 Restaurant",
        "contact_person": "Business Owner3",
        "address": "42 Food Street",
        "phone_number": "017000000301",
        "email": "restaurant3@example.com",
        "website": "https://restaurant.example.com",
        "subscription": {
            "id": "e1dbeeb4-fe53-42c7-b09f-e7ba8e5b4ee4",
            "user": {
                "id": "47e1a51c-7549-48b1-b7fe-2971c2fc210b",
                "username": "owner3@example.com",
                "email": "owner3@example.com",
                "role": "BUSINESS_ADMIN"
            },
            "plan": {
                "id": "1311f648-c126-40cd-8916-e4672c96eb74",
                "name": "Business",
                "billing_cycle": "monthly",
                "description": "Business monthly plan",
                "price": "79.99",
                "plan_order_id": 2,
                "limits": [
                    {
                        "id": "97b50871-036e-4b44-b912-1c3977547b15",
                        "plan_name": "Business",
                        "code": "staffs",
                        "label": "Staffs",
                        "limit_value": 25,
                        "is_unlimited": false
                    }
                ],
                "created_at": "2026-10-11T17:47:24.925921Z",
                "updated_at": "2026-10-11T17:47:24.925954Z"
            },
            "coupon": {
                "id": "476c0534-2dba-42de-aae6-4f1b0b90bd10",
                "code": "SAVE10",
                "description": "Ten percent off",
                "discount_type": "percentage",
                "discount_value": "10.00",
                "plans": [
                    {
                        "id": "1311f648-c126-40cd-8916-e4672c96eb74",
                        "name": "Business",
                        "billing_cycle": "monthly",
                        "description": "Business monthly plan",
                        "price": "79.99",
                        "plan_order_id": 2,
                        "limits": [
                            {
                                "id": "97b50871-036e-4b44-b912-1c3977547b15",
                                "plan_name": "Business",
                                "code": "staffs",
                                "label": "Staffs",
                                "limit_value": 25,
                                "is_unlimited": false
                            }
                        ],
                        "created_at": "2026-10-11T17:47:24.925921Z",
                        "updated_at": "2026-10-11T17:47:24.925954Z"
                    }
                ],
                "applies_to_all_plans": false,
                "valid_from": "2026-10-10T00:00:00Z",
                "valid_until": "2026-12-31T23:59:59Z",
                "usage_limit": 100,
                "used_count": 3,
                "is_active": true,
                "created_by": "0e68a7c8-ebd0-4ad1-9952-1a847aa9fd18",
                "created_at": "2026-10-11T17:50:33.151134Z",
                "updated_at": "2026-10-11T18:08:37.389944Z"
            },
            "original_price": "79.99",
            "discount_amount": "8.00",
            "final_price": "71.99",
            "start_date": "2026-10-11T18:08:37.389530Z",
            "end_date": "2026-11-10T18:08:37.389248Z",
            "is_active": true
        },
        "joined_date": "2026-10-11T18:08:37.390476Z",
        "is_active": true,
        "created_by": {
            "id": "0e68a7c8-ebd0-4ad1-9952-1a847aa9fd18",
            "username": "shakil@ethicalden.com",
            "email": "shakil@ethicalden.com",
            "role": "SUPER_ADMIN"
        },
        "created_at": "2026-10-11T18:08:37.390489Z",
        "updated_at": "2026-10-11T18:08:37.390494Z"
    }
}
```

Notes:

| Field                     | Required | Notes                                                                                  |
| ------------------------- | -------- | -------------------------------------------------------------------------------------- |
| `email`                 | Yes      | User email; must be unique. This value is also saved as`username`.                   |
| `business_name`         | Yes      | Must be unique.                                                                        |
| `contact_person`        | Yes      | Main contact person for the business.                                                  |
| `business_address`      | Yes      | Business address.                                                                      |
| `business_phone_number` | Yes      | Must be unique.                                                                        |
| `business_email`        | Yes      | Business email; must be unique.                                                        |
| `business_website`      | No       | URL or blank/null.                                                                     |
| `time_zone`             | No       | IANA time zone of the business, e.g. `Asia/Dhaka` or `Europe/London`. Defaults to `UTC`. See [Time Zones](#time-zones). |
| `plan_id`               | No       | If present, creates the first subscription.                                            |
| `coupon_code`           | No       | Requires`plan_id`; coupon must be active, valid for the plan, and under usage limit. |

Validation:

| Status  | Reason                                                                                         |
| ------- | ---------------------------------------------------------------------------------------------- |
| `400` | Duplicate user/business data, invalid plan, invalid coupon, or coupon used without`plan_id`. |

Business object:

```json
{
  "id": "business-uuid",
  "owner": {},
  "created_by": null,
  "name": "Demo Restaurant",
  "contact_person": "Business Owner",
  "address": "42 Food Street",
  "phone_number": "01700000001",
  "email": "restaurant@example.com",
  "website": "https://restaurant.example.com",
  "plan": {},
  "subscription": {},
  "joined_date": "2026-10-10T00:00:00Z",
  "is_active": true,
  "created_at": "2026-10-10T00:00:00Z",
  "updated_at": "2026-10-10T00:00:00Z"
}
```

### List Businesses

`GET /api/businesses/`

Permission: Authenticated

Behavior:

| User role      | Result                                           |
| -------------- | ------------------------------------------------ |
| Super Admin    | All businesses, newest first.                    |
| Business Admin | Only businesses owned by the authenticated user. |

Each business includes `subscription_status` (`active`, `grace`, `expired`, `suspended`, or `none`; see [Subscription Expiry](#subscription-expiry)). Super admins can filter with `?subscription_status=expired`.

### Get Business

`GET /api/businesses/{id}/`

Permission: Authenticated

The same ownership filtering from list applies. A business admin cannot retrieve another ownerâ€™s business.

### My Business

`GET /api/businesses/me/`

Permission: business admin or staff. Returns the business of the signed-in user in the same shape as Get Business (including `logo`, `time_zone` and `subscription_status`). Users without a business, such as super admins, get `404`.

### Update Business

`PATCH /api/businesses/me/` or `PATCH /api/businesses/{id}/` (partial update)

`PUT /api/businesses/me/` or `PUT /api/businesses/{id}/` (all required fields)

Permission: the business admin of that business, or a super admin. Staff get `403`; a business admin asking for another business gets `404`.

```json
{
  "name": "Demo Restaurant",
  "contact_person": "Business Owner",
  "address": "42 Food Street",
  "phone_number": "01700000001",
  "email": "restaurant@example.com",
  "website": "https://restaurant.example.com",
  "time_zone": "Asia/Dhaka",
  "currency": "BDT"
}
```

| Field | Required on `PUT` | Notes |
| ----- | ----------------- | ----- |
| `name` | Yes | Unique across businesses (case-insensitive). |
| `contact_person` | Yes | |
| `address` | Yes | Up to 200 characters. |
| `phone_number` | Yes | Unique across businesses. |
| `email` | Yes | Business contact email, unique (case-insensitive). Not the login email. |
| `website` | No | URL, or `null`. |
| `time_zone` | Yes | IANA time zone; see [Time Zones](#time-zones). Branches without their own `time_zone` follow it. Existing reservations keep their saved local date and time. |
| `currency` | No | ISO 4217 code; see [Currencies](#currencies). Changing it does not convert existing amounts. |
| `logo` | No | Image file, at most 2 MB. Send it as `multipart/form-data`. Send `null` (JSON) to remove it. The old file is deleted when it is replaced. |
| `is_active` | No | Super admins only: `false` suspends the business (read-only, see [Subscription Expiry](#subscription-expiry)), `true` reactivates it. |

Plan and subscription cannot be changed here; use [Change Business Subscription](#change-business-subscription).

Upload a logo:

```
PATCH /api/businesses/me/
Content-Type: multipart/form-data

logo=<image file>
```

Success: `200 OK`

```json
{
  "success": true,
  "message": "Business updated successfully",
  "data": {
    "id": "business-uuid",
    "name": "Demo Restaurant",
    "contact_person": "Business Owner",
    "address": "42 Food Street",
    "phone_number": "01700000001",
    "email": "restaurant@example.com",
    "website": "https://restaurant.example.com",
    "logo": "https://stokogenrestuapi.mrshakil.com/media/business/logos/logo.png",
    "time_zone": "Asia/Dhaka",
    "currency": "BDT",
    "currency_symbol": "৳",
    "subscription": {},
    "subscription_status": "active",
    "joined_date": "2026-10-10T10:00:00Z",
    "is_active": true,
    "created_by": {},
    "created_at": "2026-10-10T10:00:00Z",
    "updated_at": "2026-10-21T10:00:00Z"
  }
}
```

Example error: `{"name": ["A business with this name already exists."]}`. While the business is expired or suspended, updates return `402`.

### Change Business Subscription

`POST /api/businesses/{id}/change-subscription/`

Permission: Super Admin

Creates a new subscription for the business owner, deactivates previous active subscriptions, updates the business plan/subscription, and increments coupon usage when a coupon is applied.

- **Renewal:** when `plan_id` is the business's current plan and the current subscription has not ended yet, the new period starts at the current `end_date`, so no paid days are lost. The previous subscription keeps its end date.
- **Plan change or late renewal:** the new period starts now, and the previous subscription ends now.
- Renewing an expired business removes the read-only restriction immediately.

Request:

```json
{
  "plan_id": "plan-uuid",
  "coupon_code": "SAVE10"
}
```

Success: `200 OK`

```json
{
  "success": true,
  "message": "Business subscription changed successfully",
  "data": {
    "business": {},
    "previous_subscription": {},
    "new_subscription": {},
    "over_limit_usages": []
  }
}
```

### Grant Free Trial

`POST /api/businesses/{id}/grant-trial/`

Permission: Super Admin only (others get `403`). Businesses cannot start a trial themselves.

```json
{
  "plan_id": "plan-uuid",
  "days": 14
}
```

| Field | Required | Notes |
| ----- | -------- | ----- |
| `plan_id` | Yes | The plan the business gets during the trial, with that plan's limits. Any plan can be used, for example the `Trail` plan or a higher plan to try. |
| `days` | No | 1 to `TRIAL_MAX_DAYS` (default 90). Defaults to `TRIAL_DEFAULT_DAYS` (default 14). The trial ends this many days from now. |

The business gets a new subscription with `is_trial: true`, all prices `0.00`, and `granted_by` set to the super admin. The owner is emailed with the end date.

```json
{
  "success": true,
  "message": "Free trial granted until 2026-11-05",
  "data": {
    "business": {"id": "business-uuid", "subscription_status": "active", "subscription": {"is_trial": true}},
    "previous_subscription": null,
    "trial": {
      "id": "subscription-uuid",
      "plan": {"id": "plan-uuid", "name": "Trail"},
      "original_price": "0.00",
      "discount_amount": "0.00",
      "final_price": "0.00",
      "start_date": "2026-10-22T09:00:00Z",
      "end_date": "2026-11-05T09:00:00Z",
      "is_active": true,
      "is_trial": true,
      "granted_by": {"id": "user-uuid", "username": "super@example.com", "email": "super@example.com", "role": "SUPER_ADMIN"}
    }
  }
}
```

Rules:

- A business with an active paid subscription cannot get a trial (`400`, `"This business already has an active paid subscription..."`). It can before its first subscription, or after a paid subscription has ended (in grace or expired).
- Granting again replaces the running trial: the old one ends now and the new one runs for `days` from now. Use this to extend or shorten a trial.
- The trial has no grace period. When it ends the business is `expired` and read-only right away (see [Subscription Expiry](#subscription-expiry)). Its data is kept.
- To convert to a paid plan, use [Change Business Subscription](#change-business-subscription). Choosing the same plan as the trial adds the paid period after the remaining trial days; choosing another plan ends the trial now.
- Trials appear in `GET /api/subscriptions/` and billing history with `final_price: "0.00"`.

## Subscription Expiry

Every business admin and staff user works under their business's subscription. Its state is returned as `user.subscription` from login, registration, change password and `GET /api/auth/me/` (it is `null` for super admins):

```json
"subscription": {
  "status": "grace",
  "plan_name": "Starter",
  "is_trial": false,
  "end_date": "2026-10-20T09:00:00Z",
  "grace_ends_at": "2026-10-23T09:00:00Z",
  "days_left": 0,
  "read_only": false
}
```

| `status` | Meaning | Access |
| -------- | ------- | ------ |
| `active` | Before `end_date` (or no end date). `days_left` counts whole days left. | Full |
| `grace` | Up to `SUBSCRIPTION_GRACE_DAYS` (default 3) days after `end_date`. Show a renew warning. Free trials have no grace period. | Full |
| `expired` | Grace period over, a free trial has ended, or the subscription was deactivated. | Read-only |
| `suspended` | The business is set to `is_active: false`. | Read-only |
| `none` | The business has no subscription yet. | Full |

Read-only means `GET` requests still work (so data can be viewed and exported), but `POST`, `PUT`, `PATCH` and `DELETE` return `402 Payment Required`:

```json
{"detail": "Your subscription has expired. Data is read-only until the subscription is renewed."}
```

Account endpoints under `/api/auth/` (login, logout, `/me`, change and reset password) keep working, and super admins are never restricted. A super admin renews a business with [Change Business Subscription](#change-business-subscription).

### Expiry Reminder Emails

`python manage.py send_subscription_reminders` emails the business owner when the subscription ends in `SUBSCRIPTION_REMINDER_DAYS` days (default `7,3,1`), on the end date, and when the grace period ends.

Run it **every hour** from cron:

```
0 * * * * cd /path/to/project && /path/to/venv/bin/python manage.py send_subscription_reminders
```

- Each business gets its email at `SUBSCRIPTION_REMINDER_HOUR` (default `9`, so 9:00) in its own time zone, so a business in Dhaka and one in London both get it at 9 in the morning. The server's own time zone does not matter.
- Days are counted in each business's time zone.
- A business gets at most one reminder per local day (the date is saved in `reminder_sent_on`), so an extra run never sends duplicates.
- `--dry-run` lists the emails without sending them. `--any-hour` ignores the reminder hour, for a manual run.

For a free trial the emails say "Your free trial ends in N days" and "Your free trial ends today"; there is no grace-ended email because trials have no grace period.

## Subscriptions

### List Subscriptions

`GET /api/subscriptions/`

Permission: Authenticated

Behavior:

| User role      | Result                                              |
| -------------- | --------------------------------------------------- |
| Super Admin    | All subscriptions, newest first.                    |
| Business Admin | Only subscriptions owned by the authenticated user. |

### Get Subscription

`GET /api/subscriptions/{id}/`

Permission: Authenticated

The same ownership filtering from list applies.

### Current Subscription

`GET /api/subscriptions/current/`

Permission: Authenticated

Returns the newest active subscription visible to the authenticated user.

Responses:

| Status  | Reason                        |
| ------- | ----------------------------- |
| `200` | Active subscription found.    |
| `404` | No active subscription found. |

### Plan Usage

`GET /api/subscriptions/usage/`

Permission: business admin (own business). Super admins must pass `?business_id=business-uuid`. Other roles get `403`.

```json
{
  "business_id": "business-uuid",
  "plan": {"id": "plan-uuid", "name": "Starter"},
  "limits": [
    {"code": "products", "label": "Products", "period": "total", "used": 1, "limit": 3, "remaining": 2, "reached": false},
    {"code": "sales", "label": "Sales", "period": "month", "used": 1, "limit": 1, "remaining": 0, "reached": true},
    {"code": "suppliers", "label": "Suppliers", "period": "total", "used": 1, "limit": null, "remaining": null, "reached": false}
  ]
}
```

All eight limit codes are listed. `limit` and `remaining` are `null` when the limit is unlimited. `period` is `month` for `sales` and `purchase_orders`, otherwise `total`.

### Billing History

`GET /api/subscriptions/billing-history/`

Permission: Super Admin or Business Admin

Query parameters:

| Name            | Permission  | Notes                                    |
| --------------- | ----------- | ---------------------------------------- |
| `business_id` | Super Admin | Optional filter for a specific business. |

Success: `200 OK`

```json
{
    "success": true,
    "message": "Subscription billing history retrieved successfully",
    "data": [
        {
            "business_id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
            "business_name": "Demo Restaurant",
            "billing_history": [
                {
                    "id": "39a18141-0f38-4dbd-8ac8-79d18d8b8246",
                    "user": {
                        "id": "687061e4-9906-47ac-ae5c-e8dd91c87715",
                        "username": "owner@example.com",
                        "email": "owner@example.com",
                        "role": "BUSINESS_ADMIN"
                    },
                    "plan": {
                        "id": "1311f648-c126-40cd-8916-e4672c96eb74",
                        "name": "Business",
                        "billing_cycle": "monthly",
                        "description": "Business monthly plan",
                        "price": "79.99",
                        "plan_order_id": 2,
                        "limits": [
                            {
                                "id": "97b50871-036e-4b44-b912-1c3977547b15",
                                "plan_name": "Business",
                                "code": "staffs",
                                "label": "Staffs",
                                "limit_value": 25,
                                "is_unlimited": false
                            }
                        ],
                        "created_at": "2026-10-11T17:47:24.925921Z",
                        "updated_at": "2026-10-11T17:47:24.925954Z"
                    },
                    "coupon": {
                        "id": "476c0534-2dba-42de-aae6-4f1b0b90bd10",
                        "code": "SAVE10",
                        "description": "Ten percent off",
                        "discount_type": "percentage",
                        "discount_value": "10.00",
                        "plans": [
                            {
                                "id": "1311f648-c126-40cd-8916-e4672c96eb74",
                                "name": "Business",
                                "billing_cycle": "monthly",
                                "description": "Business monthly plan",
                                "price": "79.99",
                                "plan_order_id": 2,
                                "limits": [
                                    {
                                        "id": "97b50871-036e-4b44-b912-1c3977547b15",
                                        "plan_name": "Business",
                                        "code": "staffs",
                                        "label": "Staffs",
                                        "limit_value": 25,
                                        "is_unlimited": false
                                    }
                                ],
                                "created_at": "2026-10-11T17:47:24.925921Z",
                                "updated_at": "2026-10-11T17:47:24.925954Z"
                            }
                        ],
                        "applies_to_all_plans": false,
                        "valid_from": "2026-10-10T00:00:00Z",
                        "valid_until": "2026-12-31T23:59:59Z",
                        "usage_limit": 100,
                        "used_count": 3,
                        "is_active": true,
                        "created_by": "0e68a7c8-ebd0-4ad1-9952-1a847aa9fd18",
                        "created_at": "2026-10-11T17:50:33.151134Z",
                        "updated_at": "2026-10-11T18:08:37.389944Z"
                    },
                    "original_price": "79.99",
                    "discount_amount": "8.00",
                    "final_price": "71.99",
                    "start_date": "2026-10-11T17:51:38.379624Z",
                    "end_date": "2026-11-10T17:51:38.379196Z",
                    "is_active": true
                }
            ]
        }
    ]
}
```

## Branches

Branch endpoints are available at `/api/branches/`.

Super admins can list and retrieve branches, but cannot create, update, or delete them. Business admins can create, update, and delete branches only for their own business. The `business` is assigned automatically from the authenticated business admin.

### List Branches

`GET /api/branches/`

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
            "id": "ffbf37c3-f4a4-4d8b-a739-5cd5425c459a",
            "name": "Main Branch",
            "business": {
                "id": "b35147c8-22de-41e2-8a90-27b9096f522d",
                "user_details": {
                    "id": "ee743c9d-239d-491c-8489-bf29fd05dce5",
                    "username": "owner@example.com",
                    "email": "owner@example.com",
                    "role": "BUSINESS_ADMIN"
                },
                "name": "Demo Restaurant",
                "contact_person": "Business Owner",
                "email": "restaurant@example.com",
                "phone_number": "01700000001",
                "is_active": true
            },
            "business_id": "b35147c8-22de-41e2-8a90-27b9096f522d",
            "address": "42 Food Street",
            "phone_number": "01700000001",
            "branch_manager": null,
            "opening_time": "09:00:00",
            "closing_time": "22:00:00",
            "vat_tax_percentage": "5.00",
            "map_url": "https://maps.example.com/main",
            "status": "active",
            "created_at": "2026-10-10T14:28:25.069332Z",
            "updated_at": "2026-10-10T14:28:25.069343Z"
        }
    ]
}
```

### Get Branch

`GET /api/branches/{id}/`

Permission: Authenticated

The same visibility rules from list apply.

### Create Branch

`POST /api/branches/`

Permission: Business Admin only

Creation is blocked when the current business plan has reached its `branches` limit. A `null` limit means unlimited branches.

Request:

```json
{
  "name": "Main Branch",
  "branch_manager": "staff-manager-uuid",
  "address": "42 Food Street",
  "phone_number": "01700000001",
  "opening_time": "09:00:00",
  "closing_time": "22:00:00",
  "vat_tax_percentage": "5.00",
  "time_zone": "",
  "map_url": "https://maps.example.com/main",
  "status": "active"
}
```

Notes:

| Field              | Required | Notes                                                                                                                                                               |
| ------------------ | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `branch_manager` | No       | Staff UUID for an active staff member with`MANAGER` role in the same business. `branch_manager_id` is also accepted. Use `null` to remove the branch manager. |
| `status`         | No       | `active` or `inactive`. Defaults to `active`.                                                                                                                 |
| `time_zone`      | No       | IANA time zone for this branch. Leave empty (`""`) to use the business time zone. Responses also include `effective_time_zone`, the zone actually used. |

Return Response:

```json
{
    "success": true,
    "message": "Created successfully",
    "data": {
        "id": "33527a13-333d-4ca4-9a05-9907e636c21c",
        "name": "Main Branch",
        "business": {
            "id": "b35147c8-22de-41e2-8a90-27b9096f522d",
            "user_details": {
                "id": "ee743c9d-239d-491c-8489-bf29fd05dce5",
                "username": "owner@example.com",
                "email": "owner@example.com",
                "role": "BUSINESS_ADMIN"
            },
            "name": "Demo Restaurant",
            "contact_person": "Business Owner",
            "email": "restaurant@example.com",
            "phone_number": "01700000001",
            "is_active": true
        },
        "business_id": "b35147c8-22de-41e2-8a90-27b9096f522d",
        "address": "42 Food Street",
        "phone_number": "01700000001",
        "branch_manager": null,
        "opening_time": "09:00:00",
        "closing_time": "22:00:00",
        "vat_tax_percentage": "5.00",
        "map_url": "https://maps.example.com/main",
        "status": "active",
        "created_at": "2026-10-10T15:15:24.890390Z",
        "updated_at": "2026-10-10T15:15:24.890404Z"
    }
}
```

Super admin create response: `403 Forbidden`

```json
{
  "detail": "Only business admins can create this resource."
}
```

### Update Branch

`PUT /api/branches/{id}/`

`PATCH /api/branches/{id}/`

Permission: Business Admin only, for own business branch

Request body example:

```json
{
  "branch_manager": "staff-manager-uuid"
}
```

`branch_manager_id` is also accepted for create and update requests.

### Delete Branch

`DELETE /api/branches/{id}/`

Permission: Business Admin only, for own business branch

## Tables

Table endpoints are available at `/api/tables/`.

Business admins can create, update, and delete tables only for branches in their own business.

### List Tables

`GET /api/tables/`
Return Response:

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
            "id": "ca34d33e-4d33-4a40-b141-c402ae940428",
            "branch": {
                "id": "33527a13-333d-4ca4-9a05-9907e636c21c",
                "name": "Main Branch",
                "business": {
                    "id": "b35147c8-22de-41e2-8a90-27b9096f522d",
                    "user_details": {
                        "id": "ee743c9d-239d-491c-8489-bf29fd05dce5",
                        "username": "owner@example.com",
                        "email": "owner@example.com",
                        "role": "BUSINESS_ADMIN"
                    },
                    "name": "Demo Restaurant",
                    "contact_person": "Business Owner",
                    "email": "restaurant@example.com",
                    "phone_number": "01700000001",
                    "is_active": true
                },
                "business_id": "b35147c8-22de-41e2-8a90-27b9096f522d",
                "address": "42 Food Street",
                "phone_number": "01700000001",
                "branch_manager": null,
                "opening_time": "09:00:00",
                "closing_time": "22:00:00",
                "vat_tax_percentage": "5.00",
                "map_url": "https://maps.example.com/main",
                "status": "active",
                "created_at": "2026-10-10T15:15:24.890390Z",
                "updated_at": "2026-10-10T15:15:24.890404Z"
            },
            "business_id": "b35147c8-22de-41e2-8a90-27b9096f522d",
            "table_number": "T1",
            "capacity": 4,
            "status": "AVAILABLE",
            "table_location": "VIP",
            "created_at": "2026-10-10T15:18:57.794571Z",
            "updated_at": "2026-10-10T15:18:57.794591Z"
        }
    ]
}
```

Behavior:

| User role      | Result                                            |
| -------------- | ------------------------------------------------- |
| Super Admin    | All tables, newest first.                         |
| Business Admin | Only tables in the authenticated user's business. |

Query parameters:

| Name                    | Notes                                                                                                               |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `branch_id`           | Optional branch UUID filter.                                                                                        |
| `search`              | Searches table number, branch name, and business name.                                                              |
| `ordering`            | One of`table_number`, `capacity`, `status`, `created_at`, `updated_at`; prefix with `-` for descending. |
| `page`, `page_size` | Pagination.                                                                                                         |

### Get Table

`GET /api/tables/{id}/`

Permission: Authenticated

The same visibility rules from list apply.

### Create Table

`POST /api/tables/`

Permission: Business Admin only

Creation is blocked when the current business plan has reached its `tables` limit. A `null` limit means unlimited tables.

Request:

```json
{
  "branch_id": "branch-uuid",
  "table_number": "T1",
  "capacity": 4,
  "status": "AVAILABLE",
  "table_location": "VIP"
}
```

Return Response:

```json
{
    "success": true,
    "message": "Created successfully",
    "data": {
        "id": "ca34d33e-4d33-4a40-b141-c402ae940428",
        "branch": {
            "id": "33527a13-333d-4ca4-9a05-9907e636c21c",
            "name": "Main Branch",
            "business": {
                "id": "b35147c8-22de-41e2-8a90-27b9096f522d",
                "user_details": {
                    "id": "ee743c9d-239d-491c-8489-bf29fd05dce5",
                    "username": "owner@example.com",
                    "email": "owner@example.com",
                    "role": "BUSINESS_ADMIN"
                },
                "name": "Demo Restaurant",
                "contact_person": "Business Owner",
                "email": "restaurant@example.com",
                "phone_number": "01700000001",
                "is_active": true
            },
            "business_id": "b35147c8-22de-41e2-8a90-27b9096f522d",
            "address": "42 Food Street",
            "phone_number": "01700000001",
            "branch_manager": null,
            "opening_time": "09:00:00",
            "closing_time": "22:00:00",
            "vat_tax_percentage": "5.00",
            "map_url": "https://maps.example.com/main",
            "status": "active",
            "created_at": "2026-10-10T15:15:24.890390Z",
            "updated_at": "2026-10-10T15:15:24.890404Z"
        },
        "business_id": "b35147c8-22de-41e2-8a90-27b9096f522d",
        "table_number": "T1",
        "capacity": 4,
        "status": "AVAILABLE",
        "table_location": "VIP",
        "created_at": "2026-10-10T15:18:57.794571Z",
        "updated_at": "2026-10-10T15:18:57.794591Z"
    }
}
```

Notes:

| Field | Required | Notes |
| `status` | No | `AVAILABLE` or `OCCUPIED`; defaults to `AVAILABLE`. Sending `RESERVED` returns `400`. Responses show `RESERVED` while a reservation holds the table (see [Table Status and the Hold Window](#table-status-and-the-hold-window)). |
| `table_location` | No | `Indoor`, `outdoor`, or `VIP`; defaults to `Indoor`. |

Super admin create response: `403 Forbidden`

```json
{
  "detail": "Only business admins can create this resource."
}
```

### Update Table

`PUT /api/tables/{id}/`

`PATCH /api/tables/{id}/`

Permission: Business Admin only, for own business branch

### Delete Table

`DELETE /api/tables/{id}/`

Permission: Business Admin only, for own business branch

## Warehouse Management

Warehouse endpoints are available at `/api/warehouses/`.

Permission behavior:

| User role      | Access                                                                                        |
| -------------- | --------------------------------------------------------------------------------------------- |
| Super Admin    | Can list/retrieve all warehouses. Cannot create, update, or delete.                           |
| Business Admin | Can create, list, retrieve, update, and delete warehouses for branches in their own business. |
| Other roles    | No access.                                                                                    |

### List Warehouses

Endpoint:

`GET /api/warehouses/`

Permission: Super Admin or Business Admin

Query parameters:

| Name                          | Notes                                                                                                                        |
| ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `branch_id`                 | Optional branch UUID filter.                                                                                                 |
| `business_id`               | Optional business UUID filter. Business admins still only see their own business data.                                       |
| `status`                    | Optional`active` or `inactive` filter.                                                                                   |
| `is_default_sale_warehouse` | Optional boolean filter:`true` or `false`.                                                                               |
| `search`                    | Searches warehouse name, address, phone number, branch name, and warehouse incharge full name.                               |
| `ordering`                  | One of`name`, `status`, `is_default_sale_warehouse`, `created_at`, `updated_at`; prefix with `-` for descending. |
| `page`, `page_size`       | Pagination.                                                                                                                  |

Response body:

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
      "id": "warehouse-uuid",
      "name": "Main Warehouse",
      "branch": {
        "id": "branch-uuid",
        "name": "Main Branch",
        "business_id": "business-uuid",
        "address": "42 Food Street",
        "phone_number": "01700000001",
        "branch_manager": null,
        "opening_time": "09:00:00",
        "closing_time": "22:00:00",
        "vat_tax_percentage": "5.00",
        "map_url": "https://maps.example.com/main",
        "status": "active",
        "created_at": "2026-10-11T00:00:00Z",
        "updated_at": "2026-10-11T00:00:00Z"
      },
      "business_id": "business-uuid",
      "address": "42 Food Street",
      "phone_number": "01700000004",
      "warehouse_incharge": {
        "id": "staff-uuid",
        "user_id": "user-uuid",
        "full_name": "Warehouse Incharge",
        "business_id": "business-uuid",
        "branch_id": "branch-uuid",
        "email": "warehouse@example.com",
        "phone": "01700000005",
        "join_date": "2026-10-11",
        "role": "WAREHOUSE_INCHARGE",
        "status": "active",
        "created_at": "2026-10-11T00:00:00Z",
        "updated_at": "2026-10-11T00:00:00Z"
      },
      "map_url": "https://maps.example.com/warehouse",
      "is_default_sale_warehouse": true,
      "status": "active",
      "created_at": "2026-10-11T00:00:00Z",
      "updated_at": "2026-10-11T00:00:00Z"
    }
  ]
}
```

### Get Warehouse

Endpoint:

`GET /api/warehouses/{id}/`

Permission: Super Admin or Business Admin for own business

Response body:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {
    "id": "warehouse-uuid",
    "name": "Main Warehouse",
    "branch": {},
    "business_id": "business-uuid",
    "address": "42 Food Street",
    "phone_number": "01700000004",
    "warehouse_incharge": {},
    "map_url": "https://maps.example.com/warehouse",
    "is_default_sale_warehouse": true,
    "status": "active",
    "created_at": "2026-10-11T00:00:00Z",
    "updated_at": "2026-10-11T00:00:00Z"
  }
}
```

### Create Warehouse

Endpoint:

`POST /api/warehouses/`

Permission: Business Admin only

Request body:

```json
{
  "name": "Main Warehouse",
  "branch_id": "branch-uuid",
  "address": "42 Food Street",
  "phone_number": "01700000004",
  "warehouse_incharge_id": "staff-uuid",
  "map_url": "https://maps.example.com/warehouse",
  "is_default_sale_warehouse": true,
  "status": "active"
}
```

Response body:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "warehouse-uuid",
    "name": "Main Warehouse",
    "branch": {},
    "business_id": "business-uuid",
    "address": "42 Food Street",
    "phone_number": "01700000004",
    "warehouse_incharge": {},
    "map_url": "https://maps.example.com/warehouse",
    "is_default_sale_warehouse": true,
    "status": "active",
    "created_at": "2026-10-11T00:00:00Z",
    "updated_at": "2026-10-11T00:00:00Z"
  }
}
```

Notes:

| Field                         | Required | Notes                                                                                                           |
| ----------------------------- | -------- | --------------------------------------------------------------------------------------------------------------- |
| `name`                      | Yes      | Warehouse name.                                                                                                 |
| `branch_id`                 | Yes      | Branch must belong to the authenticated business admin's business.                                              |
| `address`                   | No       | Warehouse address.                                                                                              |
| `phone_number`              | No       | Warehouse contact number.                                                                                       |
| `warehouse_incharge_id`     | No       | Must be an active`WAREHOUSE_INCHARGE` staff member in the same branch and business. Use `null` to clear it. |
| `map_url`                   | No       | Warehouse map URL.                                                                                              |
| `is_default_sale_warehouse` | No       | Only one default sale warehouse is allowed per branch.                                                          |
| `status`                    | No       | `active` or `inactive`. Defaults to `active`.                                                             |

Validation:

| Status  | Reason                                                                                                                             |
| ------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `400` | Invalid branch, invalid incharge, duplicate default sale warehouse for the branch, invalid UUID filter, or invalid boolean filter. |
| `403` | User is not a business admin for create, update, or delete.                                                                        |

### Update Warehouse

Endpoint:

`PUT /api/warehouses/{id}/`

`PATCH /api/warehouses/{id}/`

Permission: Business Admin only, for own business branch

Request body:

```json
{
  "name": "Updated Warehouse",
  "phone_number": "01700000006",
  "warehouse_incharge_id": null,
  "is_default_sale_warehouse": false,
  "status": "inactive"
}
```

Response body:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "warehouse-uuid",
    "name": "Updated Warehouse",
    "branch": {},
    "business_id": "business-uuid",
    "address": "42 Food Street",
    "phone_number": "01700000006",
    "warehouse_incharge": null,
    "map_url": "https://maps.example.com/warehouse",
    "is_default_sale_warehouse": false,
    "status": "inactive",
    "created_at": "2026-10-11T00:00:00Z",
    "updated_at": "2026-10-11T00:00:00Z"
  }
}
```

### Delete Warehouse

Endpoint:

`DELETE /api/warehouses/{id}/`

Permission: Business Admin only, for own business branch

Response body:

```json
{
  "success": true,
  "message": "Deleted successfully",
  "data": []
}
```

## Staff Management

Staff endpoints are available at `/api/staff/`.

Permission behavior:

| User role      | Access                                                                                                           |
| -------------- | ---------------------------------------------------------------------------------------------------------------- |
| Super Admin    | Can list/retrieve all staff. Cannot create, update, or delete.                                                   |
| Business Admin | Can create, list, retrieve, update, and delete staff for their own business.                                     |
| Manager        | Can create, list, retrieve, update, and delete staff only for branches where they are the active branch manager. |
| Other roles    | No access.                                                                                                       |

Staff creation automatically creates a linked user account. The staff username is the staff email, the user role matches the staff role, and a random temporary password is emailed to the staff member (see [Temporary Passwords](#temporary-passwords)).

Staff creation is blocked when the current business plan has reached its `staffs` limit. A `null` limit means unlimited staff.

### List Staff

Endpoint:

`GET /api/staff/`

Permission: Super Admin, Business Admin, or assigned active Manager

Query parameters:

| Name                    | Notes                                                                                                                       |
| ----------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| `branch_id`           | Optional branch UUID filter.                                                                                                |
| `business_id`         | Optional business UUID filter. Business admins/managers still only see allowed records.                                     |
| `role`                | Optional staff role filter.                                                                                                 |
| `status`              | Optional`active` or `inactive` filter.                                                                                  |
| `search`              | Searches full name, email, phone, and branch name.                                                                          |
| `ordering`            | One of`full_name`, `join_date`, `role`, `status`, `created_at`, `updated_at`; prefix with `-` for descending. |
| `page`, `page_size` | Pagination.                                                                                                                 |

### Get Staff

Endpoint:

`GET /api/staff/{id}/`

Permission: Super Admin, Business Admin for own business, or assigned active Manager for managed branch

Response body:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {
    "id": "staff-uuid",
    "user_id": "user-uuid",
    "full_name": "Test Staff",
    "business_id": "business-uuid",
    "branch_id": "branch-uuid",
    "email": "staff@example.com",
    "phone": "01700000002",
    "join_date": "2026-10-11",
    "role": "WAITER",
    "status": "active",
    "created_at": "2026-10-11T00:00:00Z",
    "updated_at": "2026-10-11T00:00:00Z"
  }
}
```

### Create Staff

Endpoint:

`POST /api/staff/`

Permission: Business Admin or assigned active Manager

Request body:

```json
{
  "full_name": "Test Staff",
  "branch_id": "branch-uuid",
  "email": "staff@example.com",
  "phone": "01700000002",
  "join_date": "2026-10-11",
  "role": "WAITER",
  "status": "active"
}
```

Response body:

```json
{
    "success": true,
    "message": "Created successfully",
    "data": {
        "id": "8cb67167-3c2e-4ba5-b798-b8c65e2cce6e",
        "user_id": "user-uuid",
        "full_name": "Test Staff",
        "business_id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
        "branch_id": "96806f83-7690-4657-a27e-9a9e7f893596",
        "email": "staff@example.com",
        "phone": "01700000002",
        "join_date": "2026-10-11",
        "role": "WAITER",
        "status": "active",
        "created_at": "2026-10-11T18:33:49.802848Z",
        "updated_at": "2026-10-11T18:33:49.802862Z"
    }
}
```

Notes:

| Field         | Required                               | Notes                                                                                                                                               |
| ------------- | -------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `full_name` | Yes                                    | Staff full name.                                                                                                                                    |
| `branch_id` | No for Business Admin; yes for Manager | If provided, branch must belong to the authenticated business. Managers can only use branches they manage.                                          |
| `email`     | Yes                                    | Must be unique inside the business and not already used by another user account. This becomes the staff login username.                             |
| `phone`     | No                                     | Staff phone number.                                                                                                                                 |
| `join_date` | Yes                                    | Format:`YYYY-MM-DD`.                                                                                                                              |
| `role`      | No                                     | One of`BUSINESS_ADMIN`, `MANAGER`, `CASHIER`, `WAITER`, `KITCHEN`, `INVENTORY_MANAGER`, `WAREHOUSE_INCHARGE`. Defaults to `WAITER`. |
| `status`    | No                                     | `active` or `inactive`. Defaults to `active`.                                                                                                 |

Validation:

| Status  | Reason                                                                                                                                                               |
| ------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `400` | Invalid branch, invalid email/date, duplicate staff email in business, email already used by another user account, invalid role/status, or staff plan limit reached. |
| `403` | User is not a business admin or assigned active branch manager.                                                                                                      |

### Update Staff

Endpoint:

`PUT /api/staff/{id}/`

`PATCH /api/staff/{id}/`

Permission: Business Admin for own business, or assigned active Manager for managed branch

Request body:

```json
{
  "full_name": "Renamed Staff",
  "phone": "01700000003",
  "status": "inactive"
}
```

Response body:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "staff-uuid",
    "user_id": "user-uuid",
    "full_name": "Renamed Staff",
    "business_id": "business-uuid",
    "branch_id": "branch-uuid",
    "email": "staff@example.com",
    "phone": "01700000003",
    "join_date": "2026-10-11",
    "role": "WAITER",
    "status": "inactive",
    "created_at": "2026-10-11T00:00:00Z",
    "updated_at": "2026-10-11T00:00:00Z"
  }
}
```

### Delete Staff

Endpoint:

`DELETE /api/staff/{id}/`

Permission: Business Admin for own business, or assigned active Manager for managed branch

Response body:

```json
{
  "success": true,
  "message": "Deleted successfully",
  "data": []
}
```

### Resend Staff Login Details

`POST /api/staff/{id}/resend-login-details/`

Permission: Business Admin for own business, or assigned active Manager for managed branch

No request body. Emails a new temporary password and signs out any session that used the old one.

```json
{"success": true, "message": "Login details sent to staff@example.com", "data": {"email": "staff@example.com"}}
```

Errors (`400`): the staff member has no active login, or has already set their own password (`"This staff member has already set a password. They can use Forgot password instead."`).

## Staff Shifts and Attendance

Shifts are the schedule; attendance records are when staff actually clocked in and out.

| User role | Access |
| --------- | ------ |
| Super Admin | Read all shifts and attendance. Summary needs `branch_id`. |
| Business Admin | Manage shifts and attendance for every branch and staff member of their business. |
| Manager | Manage shifts and attendance for branches where they are the active branch manager. |
| All staff (including managers) | Read their own shifts and attendance; clock themselves in and out. |

Writes by other roles return `403`.

### Endpoint Summary

| Method | Endpoint | Purpose |
| ------ | -------- | ------- |
| GET, POST | `/api/shifts/` | List or create shifts. Filters: `branch_id`, `staff_id`, `date_from`, `date_to`, `mine=true`, `ordering`. |
| GET, PUT, PATCH, DELETE | `/api/shifts/{id}/` | One shift. |
| POST | `/api/shifts/bulk/` | The same shift for several staff on several dates. |
| GET, POST | `/api/attendance/` | List records, or enter one by hand. Filters: `branch_id`, `staff_id`, `date_from` + `date_to` (local clock-in date), `open=true`, `mine=true`. |
| GET, PUT, PATCH, DELETE | `/api/attendance/{id}/` | One record; edit to correct times. |
| POST | `/api/attendance/clock-in/` | The signed-in staff member clocks in. |
| POST | `/api/attendance/clock-out/` | The signed-in staff member clocks out. |
| GET | `/api/attendance/current/` | The signed-in staff member's open record and current or next shift. |
| GET | `/api/attendance/summary/` | Per-staff totals for a date range. |

### Shifts

```json
{
  "staff_id": "staff-uuid",
  "branch_id": "branch-uuid",
  "date": "2026-11-01",
  "start_time": "22:00",
  "end_time": "06:00",
  "break_minutes": 30,
  "note": "Night shift"
}
```

Response `data`:

```json
{
  "id": "shift-uuid",
  "staff": {"id": "staff-uuid", "full_name": "Waiter", "role": "WAITER"},
  "branch_id": "branch-uuid",
  "date": "2026-11-01",
  "start_time": "22:00:00",
  "end_time": "06:00:00",
  "break_minutes": 30,
  "note": "Night shift",
  "starts_at": "2026-11-01T22:00:00+06:00",
  "ends_at": "2026-11-02T06:00:00+06:00",
  "scheduled_minutes": 450,
  "created_at": "...",
  "updated_at": "..."
}
```

- `date`, `start_time` and `end_time` are the branch's local time. An `end_time` earlier than `start_time` means the shift ends the next day. `starts_at` / `ends_at` show the exact times with the branch's UTC offset.
- `branch_id` is optional and defaults to the staff member's branch. It must be a branch you manage, in the staff member's business.
- The staff member must be active and managed by you. `break_minutes` must be shorter than the shift.
- A staff member's shifts cannot overlap: `{"start_time": ["Waiter already has a shift on 2026-11-01 from 22:00 to 06:00."]}`.
- Deleting a shift keeps its attendance records; they just lose the link.

#### Bulk Shifts

`POST /api/shifts/bulk/`

```json
{
  "staff_ids": ["staff-uuid-1", "staff-uuid-2"],
  "dates": ["2026-11-10", "2026-11-11", "2026-11-12"],
  "start_time": "09:00",
  "end_time": "17:00",
  "break_minutes": 60,
  "branch_id": "branch-uuid"
}
```

Creates one shift per staff member per date (up to 100 staff and 31 dates) and returns them with `201`. Every shift is checked like a single create. If any one fails, nothing is created and the response lists each failure:

```json
{"shifts": [{"staff_id": "staff-uuid-1", "date": "2026-11-12", "errors": {"start_time": ["Waiter already has a shift on 2026-11-12 from 09:00 to 17:00."]}}]}
```

### Clock In and Clock Out

`POST /api/attendance/clock-in/` and `POST /api/attendance/clock-out/`, optional body `{"note": "Bus was late"}`.

Only users with an active staff profile and a branch can use them (`403` otherwise; business admins have no staff profile).

- Clock-in records the server time. It links to the staff member's shift that is running now, or starts within `CLOCK_IN_EARLY_MINUTES` (default 120), and has no attendance yet. The record's branch is the shift's branch, or the staff member's branch when there is no shift.
- Clocking in twice returns `400` `"You are already clocked in. Clock out first."`. Clocking out without an open record returns `400` `"You are not clocked in."`. A clock-out note is added to the clock-in note.

Attendance record:

```json
{
  "id": "attendance-uuid",
  "staff": {"id": "staff-uuid", "full_name": "Waiter", "role": "WAITER"},
  "branch_id": "branch-uuid",
  "shift_id": "shift-uuid",
  "clock_in": "2026-10-22T03:10:00Z",
  "clock_out": "2026-10-22T11:05:00Z",
  "source": "SELF",
  "note": "Bus was late",
  "worked_minutes": 475,
  "late_minutes": 10,
  "left_early_minutes": 0,
  "is_open": false,
  "created_by": "waiter@example.com",
  "updated_by": "waiter@example.com",
  "created_at": "...",
  "updated_at": "..."
}
```

- `clock_in` / `clock_out` are UTC. `worked_minutes` counts up to now while the record is open.
- `late_minutes` is how long after the shift start the staff member clocked in; `left_early_minutes` is how long before the shift end they clocked out. Both are `0` without a shift.
- `source` is `SELF` for clock-in/out and `MANUAL` for records entered by an admin or manager.

`GET /api/attendance/current/` returns `{"on_duty": true, "attendance": {...} | null, "shift": {...} | null}`, where `shift` is the open record's shift, otherwise the current or next shift.

### Manual Entry and Corrections

Admins and managers can `POST /api/attendance/` for someone who forgot to clock in, and `PATCH /api/attendance/{id}/` to correct times:

```json
{
  "staff_id": "staff-uuid",
  "clock_in": "2026-10-21T03:00:00Z",
  "clock_out": "2026-10-21T11:00:00Z",
  "shift_id": "shift-uuid",
  "note": "Forgot to clock in"
}
```

- `note` is required, so every manual change has a reason. `updated_by` records who changed it last.
- Times cannot be in the future, `clock_out` cannot be before `clock_in`, and records of one staff member cannot overlap.
- `shift_id` must be the same staff member's shift. A record cannot be moved to another staff member.

### Attendance Summary

`GET /api/attendance/summary/?date_from=2026-10-01&date_to=2026-10-31&branch_id=branch-uuid&staff_id=staff-uuid`

Permission: Business Admin and Managers (their branches), Super Admin with `branch_id`. Both dates are required; the range can be up to 93 days.

```json
{
  "date_from": "2026-10-01",
  "date_to": "2026-10-31",
  "staff": [
    {
      "staff": {"id": "staff-uuid", "full_name": "Waiter", "role": "WAITER"},
      "scheduled_shifts": 20,
      "scheduled_minutes": 9600,
      "attended_shifts": 18,
      "absent_shifts": 1,
      "late_count": 3,
      "late_minutes": 42,
      "left_early_count": 1,
      "attendance_records": 18,
      "worked_minutes": 8710,
      "on_duty": false
    }
  ]
}
```

- Shifts are counted by their local `date`; attendance by the local date of `clock_in`.
- `absent_shifts` are shifts that have ended with no attendance. Shifts still to come are neither attended nor absent.
- Staff appear only when they have a shift or attendance in the range.

## Menu Management

Menu endpoints follow the same ownership policy as branches and tables.

| User role      | Access                                                                                         |
| -------------- | ---------------------------------------------------------------------------------------------- |
| Super Admin    | Can list/retrieve all menu resources. Cannot create, update, or delete.                        |
| Business Admin | Can list/retrieve/create/update/delete/restore menu resources only for branches in their own business. |
| Branch staff   | Active staff can list/retrieve the menu of their own branch (to take orders). Cannot change it. |

### Deleting, Trash and Restore

- All deletes are soft deletes (`is_deleted=true`). Deleted records are hidden from lists, details and nested lists (an item's `variants`, `addons`, `modifier_groups` and `options`, a combo's `items`, an offer's items and categories). Records under a deleted parent are hidden too, and come back when the parent is restored.
- Old orders are not affected: order lines keep their own copy of the item name and price.
- Business admins list deleted categories, menu items and combo meals with `?deleted=true`, for example `GET /api/menu-items/?deleted=true`, and restore one with `POST /api/menu-categories/{id}/restore/`, `POST /api/menu-items/{id}/restore/` or `POST /api/combo-meals/{id}/restore/`. The response is the restored record.
- A menu item can only be restored when its category is not deleted (`{"category": ["Restore the category first."]}`), when its SKU and its variants' SKUs have not been reused since, and when the plan's `products` limit allows it. Restoring a category checks the SKUs of its items the same way.
- Other roles cannot restore (`403`), and `?deleted=true` is ignored for them.

### Unique Values

| Value | Unique within | Notes |
| ----- | ------------- | ----- |
| Menu item `sku` | The business | Case-insensitive. Another business can use the same SKU. |
| Variant `sku` | The business | Case-insensitive. |
| Variant, addon and modifier group `name` | The menu item | Case-insensitive. |
| Modifier option `name` | The modifier group | Case-insensitive. |
| Offer `code` | The business | Case-insensitive. |

Only records that are not deleted count, so a deleted item's name or SKU can be used again right away. Example error: `{"sku": ["SKU BURGER is already used in this business."]}`.
Category, menu item, and combo meal `slug` values are generated automatically from `name` and returned in responses. Do not send `slug` in request bodies.

### Endpoint Summary

| Resource           | Endpoint                     | Common filters                                                                    |
| ------------------ | ---------------------------- | --------------------------------------------------------------------------------- |
| Menu Categories    | `/api/menu-categories/`    | `branch_id`, `search`, `ordering`, `page`, `page_size`, `deleted` (business admin); `POST {id}/restore/` |
| Menu Items         | `/api/menu-items/`         | `branch_id`, `category_id`, `search`, `ordering`, `page`, `page_size`, `deleted` (business admin); `POST {id}/restore/` |
| Menu Item Variants | `/api/menu-item-variants/` | `food_item_id`, `search`, `ordering`, `page`, `page_size`               |
| Menu Item Addons   | `/api/menu-item-addons/`   | `food_item_id`, `search`, `ordering`, `page`, `page_size`               |
| Modifier Groups    | `/api/modifier-groups/`    | `food_item_id`, `search`, `ordering`, `page`, `page_size`               |
| Modifier Options   | `/api/modifier-options/`   | `group_id`, `search`, `ordering`, `page`, `page_size`                   |
| Combo Meals        | `/api/combo-meals/`        | `branch_id`, `search`, `ordering`, `page`, `page_size`, `deleted` (business admin); `POST {id}/restore/` |
| Combo Items        | `/api/combo-items/`        | `combo_id`, `search`, `ordering`, `page`, `page_size`                   |
| Offers             | `/api/offers/`             | `branch_id`, `search`, `ordering`, `page`, `page_size`                  |

### Menu Categories

Endpoint:

`GET /api/menu-categories/`

`POST /api/menu-categories/`

`GET /api/menu-categories/{id}/`

`PUT/PATCH /api/menu-categories/{id}/`

`DELETE /api/menu-categories/{id}/`

Request body:

```json
{
  "branch_id": "branch-uuid",
  "name": "Pizza",
  "description": "Pizza items",
  "sort_order": 1,
  "is_active": true,
  "available_from": "09:00:00",
  "available_to": "23:00:00"
}
```

Response body:

```json
{
    "success": true,
    "message": "Created successfully",
    "data": {
          "id": "9ea9dabd-c995-4a24-8955-6e0f0aaba05b",
          "branch": {
              "id": "96806f83-7690-4657-a27e-9a9e7f893596",
              "name": "New Main Branch",
              "business": {
                  "id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
                  "user_details": {
                      "id": "687061e4-9906-47ac-ae5c-e8dd91c87715",
                      "username": "owner@example.com",
                      "email": "owner@example.com",
                      "role": "BUSINESS_ADMIN"
                  },
                  "name": "Demo Restaurant",
                  "contact_person": "Business Owner",
                  "email": "restaurant@example.com",
                  "phone_number": "01700000001",
                  "is_active": true
              },
              "business_id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
              "address": "42 Food Street",
              "phone_number": "01700000001",
              "branch_manager": {
                  "id": "4a94eae7-07f7-4041-b29c-dc27bbc6ceac",
                  "user_id": "3e0508e3-8a6c-4cba-aec6-d645cb82fa0e",
                  "full_name": "New Staff with manager",
                  "business_id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
                  "branch_id": "96806f83-7690-4657-a27e-9a9e7f893596",
                  "email": "staff3@example.com",
                  "phone": "017000000023",
                  "join_date": "2026-10-11",
                  "role": "MANAGER",
                  "status": "active",
                  "created_at": "2026-10-11T18:47:22.102191Z",
                  "updated_at": "2026-10-11T18:47:22.102204Z"
              },
              "opening_time": "09:00:00",
              "closing_time": "22:00:00",
              "vat_tax_percentage": "5.00",
              "map_url": "https://maps.example.com/main",
              "status": "active",
              "created_at": "2026-10-11T18:15:54.521506Z",
              "updated_at": "2026-10-11T18:47:54.939690Z"
          },
          "name": "Pizza",
          "slug": "pizza",
          "image": null,
          "description": "Pizza items",
          "sort_order": 1,
          "is_active": true,
          "available_from": "09:00:00",
          "available_to": "23:00:00",
          "created_at": "2026-10-11T18:39:08.575619Z",
          "updated_at": "2026-10-11T18:39:08.575646Z"
    }
}
```

### Menu Items

Endpoint:

`GET /api/menu-items/`

`POST /api/menu-items/`

`GET /api/menu-items/{id}/`

`PUT/PATCH /api/menu-items/{id}/`

`DELETE /api/menu-items/{id}/`

Request body:

```json
{
  "category_id": "category-id",
  "name": "Margherita",
  "description": "Classic pizza",
  "preparation_time": 15,
  "sku": "PIZ-MAR",
  "sort_order": 1,
  "is_available": true,
  "is_active": true,
  "is_featured": false
}
```

Response body:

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
            "id": "269bc81d-dd3a-4da2-a6c6-0f0cfe86921f",
            "category": {
                "id": "9ea9dabd-c995-4a24-8955-6e0f0aaba05b",
                "branch": {
                    "id": "96806f83-7690-4657-a27e-9a9e7f893596",
                    "name": "New Main Branch",
                    "business": {
                        "id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
                        "user_details": {
                            "id": "687061e4-9906-47ac-ae5c-e8dd91c87715",
                            "username": "owner@example.com",
                            "email": "owner@example.com",
                            "role": "BUSINESS_ADMIN"
                        },
                        "name": "Demo Restaurant",
                        "contact_person": "Business Owner",
                        "email": "restaurant@example.com",
                        "phone_number": "01700000001",
                        "is_active": true
                    },
                    "business_id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
                    "address": "42 Food Street",
                    "phone_number": "01700000001",
                    "branch_manager": {
                        "id": "4a94eae7-07f7-4041-b29c-dc27bbc6ceac",
                        "user_id": "3e0508e3-8a6c-4cba-aec6-d645cb82fa0e",
                        "full_name": "New Staff with manager",
                        "business_id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
                        "branch_id": "96806f83-7690-4657-a27e-9a9e7f893596",
                        "email": "staff3@example.com",
                        "phone": "017000000023",
                        "join_date": "2026-10-11",
                        "role": "MANAGER",
                        "status": "active",
                        "created_at": "2026-10-11T18:47:22.102191Z",
                        "updated_at": "2026-10-11T18:47:22.102204Z"
                    },
                    "opening_time": "09:00:00",
                    "closing_time": "22:00:00",
                    "vat_tax_percentage": "5.00",
                    "map_url": "https://maps.example.com/main",
                    "status": "active",
                    "created_at": "2026-10-11T18:15:54.521506Z",
                    "updated_at": "2026-10-11T18:47:54.939690Z"
                },
                "name": "Pizza",
                "slug": "pizza",
                "image": null,
                "description": "Pizza items",
                "sort_order": 1,
                "is_active": true,
                "available_from": "09:00:00",
                "available_to": "23:00:00",
                "created_at": "2026-10-11T18:39:08.575619Z",
                "updated_at": "2026-10-11T18:39:08.575646Z"
            },
            "name": "Margherita",
            "slug": "margherita",
            "description": "Classic pizza",
            "image": null,
            "preparation_time": 15,
            "sku": "PIZ-MAR",
            "sort_order": 1,
            "is_available": true,
            "is_active": true,
            "is_featured": false,
            "available_from": null,
            "available_to": null,
            "variants": [
                {
                    "id": "ab3ae701-1555-4a65-83bc-5b7f8b70ce89",
                    "name": "Regular",
                    "sku": "PIZ-MAR-REG",
                    "base_price": "12.00",
                    "discount_price": "10.00",
                    "final_price": "10.00",
                    "is_available": true,
                    "is_default": true,
                    "sort_order": 1,
                    "created_at": "2026-10-11T19:07:17.835889Z",
                    "updated_at": "2026-10-11T19:07:17.835903Z"
                }
            ],
            "addons": [
                {
                    "id": "1a517597-8ad0-420a-a87e-a9ed1782dd55",
                    "name": "Extra Spicy",
                    "price": "2.00",
                    "max_quantity": 3,
                    "is_available": true,
                    "sort_order": 1,
                    "created_at": "2026-10-11T19:09:26.326348Z",
                    "updated_at": "2026-10-11T19:09:26.326361Z"
                }
            ],
            "modifier_groups": [
                {
                    "id": "93b0bad6-1723-4b61-b4f7-365394c4db1b",
                    "name": "Crust",
                    "is_required": true,
                    "min_select": 1,
                    "max_select": 1,
                    "sort_order": 1,
                    "options": [
                        {
                            "id": "5ab7c145-adf2-4697-8200-580c3552cf4c",
                            "name": "Thin",
                            "extra_price": "0.00",
                            "is_default": true,
                            "is_available": true,
                            "sort_order": 1,
                            "created_at": "2026-10-11T19:12:17.063360Z",
                            "updated_at": "2026-10-11T19:12:17.063379Z"
                        }
                    ],
                    "created_at": "2026-10-11T19:11:11.213631Z",
                    "updated_at": "2026-10-11T19:11:11.213646Z"
                }
            ],
            "created_at": "2026-10-11T19:06:44.935337Z",
            "updated_at": "2026-10-11T19:06:44.935374Z"
        }
    ]
}
```

`sku` must be globally unique. `image` is optional and supports multipart upload.

### Menu Item Variants

Endpoint:

`GET /api/menu-item-variants/`

`POST /api/menu-item-variants/`

`GET /api/menu-item-variants/{id}/`

`PUT/PATCH /api/menu-item-variants/{id}/`

`DELETE /api/menu-item-variants/{id}/`

Request body:

```json
{
  "food_item_id": "menu-item-id",
  "name": "Regular",
  "sku": "PIZ-MAR-REG",
  "base_price": "12.00",
  "discount_price": "10.00",
  "is_available": true,
  "is_default": true,
  "sort_order": 1
}
```

Response body:

```json
{
    "success": true,
    "message": "Created successfully",
    "data": {
        "id": "3b156319-2ae2-46d3-951e-f1bb9f3f960b",
        "name": "Regular",
        "sku": "PIZ-MAR-REG",
        "base_price": "12.00",
        "discount_price": "10.00",
        "final_price": "10.00",
        "is_available": true,
        "is_default": true,
        "sort_order": 1,
        "created_at": "2026-10-10T17:44:18.709409Z",
        "updated_at": "2026-10-10T17:44:18.709432Z"
    }
}
```

There is no `cost_price` field in the variant API. `final_price` equals `discount_price` when present; otherwise it equals `base_price`.

### Menu Item Addons

Endpoint:

`GET /api/menu-item-addons/`

`POST /api/menu-item-addons/`

`GET /api/menu-item-addons/{id}/`

`PUT/PATCH /api/menu-item-addons/{id}/`

`DELETE /api/menu-item-addons/{id}/`

Request body:

```json
{
  "food_item_id": "menu-item-id",
  "name": "Extra Cheese",
  "price": "2.00",
  "sort_order": 1,
  "max_quantity": 3
}
```

Response body:

```json
{
    "success": true,
    "message": "Created successfully",
    "data": {
        "id": "48807bf1-d898-4500-84a9-dca51bf088d8",
        "name": "Extra Cheese",
        "price": "2.00",
        "max_quantity": 3,
        "is_available": true,
        "sort_order": 1,
        "created_at": "2026-10-10T17:47:23.053026Z",
        "updated_at": "2026-10-10T17:47:23.053051Z"
    }
}
```

### Modifier Groups

Endpoint:

`GET /api/modifier-groups/`

`POST /api/modifier-groups/`

`GET /api/modifier-groups/{id}/`

`PUT/PATCH /api/modifier-groups/{id}/`

`DELETE /api/modifier-groups/{id}/`

Request body:

```json
{
  "food_item_id": "menu-item-id",
  "name": "Crust",
  "is_required": true,
  "min_select": 1,
  "sort_order": 1,
  "max_select": 1
}
```

Response body:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "58bf2d8d-a227-4a96-9c37-9055aff7a87b",
    "name": "Crust",
    "is_required": true,
    "min_select": 1,
    "max_select": 1,
    "sort_order": 0,
    "options": [
        {
            "id": "beee8491-5375-41ee-b653-ae258890430e",
            "name": "Thin",
            "extra_price": "0.00",
            "is_default": true,
            "is_available": true,
            "sort_order": 0,
            "created_at": "2026-10-10T18:10:37.195074Z",
            "updated_at": "2026-10-10T18:10:37.195089Z"
        }
    ],
    "created_at": "2026-10-10T18:09:56.647403Z",
    "updated_at": "2026-10-10T18:09:56.647419Z"
  }
}
```

### Modifier Options

Endpoint:

`GET /api/modifier-options/`

`POST /api/modifier-options/`

`GET /api/modifier-options/{id}/`

`PUT/PATCH /api/modifier-options/{id}/`

`DELETE /api/modifier-options/{id}/`

Request body:

```json
{
  "group_id": "93b0bad6-1723-4b61-b4f7-365394c4db1b",
  "name": "Thin",
  "extra_price": "0.00",
  "sort_order": 1,
  "is_default": true
}
```

Response body:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "beee8491-5375-41ee-b653-ae258890430e",
    "name": "Thin",
    "extra_price": "0.00",
    "is_default": true,
    "is_available": true,
    "sort_order": 0,
    "created_at": "2026-10-10T18:10:37.195074Z",
    "updated_at": "2026-10-10T18:10:37.195089Z"
  }
}
```

### Combo Meals

Endpoint:

`GET /api/combo-meals/`

`POST /api/combo-meals/`

`GET /api/combo-meals/{id}/`

`PUT/PATCH /api/combo-meals/{id}/`

`DELETE /api/combo-meals/{id}/`

Request body:

```json
{
  "branch_id": "branch-uuid",
  "name": "Pizza Combo",
  "description": "Pizza with drink",
  "combo_price": "15.00",
  "is_available": true,
  "is_active": true,
  "is_featured": false,
  "valid_from": "2026-10-10T00:00:00Z",
  "valid_to": "2026-10-17T23:59:59Z",
  "sort_order": 1
}
```

Response body:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "combo-id",
    "branch": {},
    "name": "Pizza Combo",
    "slug": "pizza-combo",
    "description": "Pizza with drink",
    "image": null,
    "combo_price": "15.00",
    "is_available": true,
    "is_active": true,
    "is_featured": false,
    "valid_from": "2026-10-10T00:00:00Z",
    "valid_to": "2026-10-17T23:59:59Z",
    "sort_order": 1,
    "items": [],
    "created_at": "2026-10-10T00:00:00Z",
    "updated_at": "2026-10-10T00:00:00Z"
  }
}
```

### Combo Items

Endpoint:

`GET /api/combo-items/`

`POST /api/combo-items/`

`GET /api/combo-items/{id}/`

`PUT/PATCH /api/combo-items/{id}/`

`DELETE /api/combo-items/{id}/`

Request body:

```json
{
  "combo_id": "combo-id",
  "menu_item_id": "menu-item-id",
  "variant_id": "variant-id",
  "quantity": 1
}
```

Response body:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "combo-item-id",
    "combo_id": "combo-id",
    "menu_item_id": "menu-item-id",
    "variant_id": "variant-id",
    "quantity": 1,
    "is_swappable": false,
    "sort_order": 0,
    "created_at": "2026-10-10T00:00:00Z",
    "updated_at": "2026-10-10T00:00:00Z"
  }
}
```

### Offers

Endpoint:

`GET /api/offers/`

`POST /api/offers/`

`GET /api/offers/{id}/`

`PUT/PATCH /api/offers/{id}/`

`DELETE /api/offers/{id}/`

Request body:

```json
{
  "branch_id": "branch-uuid",
  "title": "Launch Offer",
  "code": "LAUNCH10",
  "discount_type": "percent",
  "discount_value": "10.00",
  "applies_to_item_ids": ["menu-item-id"],
  "applies_to_category_ids": ["category-id"],
  "start_at": "2026-10-10T00:00:00Z",
  "end_at": "2026-10-17T23:59:59Z"
}
```

Response body:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "offer-id",
    "branch": {},
    "title": "Launch Offer",
    "code": "LAUNCH10",
    "discount_type": "percent",
    "discount_value": "10.00",
    "min_order_amount": "0.00",
    "max_discount": null,
    "applies_to_items": [],
    "applies_to_categories": [],
    "start_at": "2026-10-10T00:00:00Z",
    "end_at": "2026-10-17T23:59:59Z",
    "is_active": true,
    "created_at": "2026-10-10T00:00:00Z",
    "updated_at": "2026-10-10T00:00:00Z"
  }
}
```

Validation highlights:

| Rule                                                                   | Applies to             |
| ---------------------------------------------------------------------- | ---------------------- |
| IDs must belong to the authenticated business admin's branch/business. | All menu writes        |
| `min_select` cannot be greater than `max_select`.                  | Modifier groups        |
| Combo item menu item must belong to the combo branch.                  | Combo items            |
| Variant must belong to the selected menu item.                         | Combo items            |
| Applied offer items/categories must belong to the offer branch.        | Offers                 |
| Start date cannot be after end date.                                   | Offers and combo meals |

## Inventory & Purchasing Management

Inventory endpoints are business scoped. Business admins can manage records for their own business. Active staff can work only with their assigned branch. Super admins can view records but cannot create, update, or delete inventory records.

All endpoints require:

```http
Authorization: Bearer <access_token>
Content-Type: application/json
```

Common response wrapper:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {}
}
```

### Endpoint Summary

| Method                  | Endpoint                              | Notes                                                                            |
| ----------------------- | ------------------------------------- | -------------------------------------------------------------------------------- |
| GET, POST               | `/api/ingredient-units/`            | List or create ingredient units.                                                 |
| GET, PUT, PATCH, DELETE | `/api/ingredient-units/{id}/`       | Retrieve, update, or delete one unit.                                            |
| GET, POST               | `/api/suppliers/`                   | List or create suppliers.                                                        |
| GET, PUT, PATCH, DELETE | `/api/suppliers/{id}/`              | Retrieve, update, or delete one supplier. `current_balance` is calculated.       |
| GET                     | `/api/suppliers/{id}/statement/`    | Purchases and payments with a running balance. See [Supplier Statement](#supplier-statement). |
| GET, POST               | `/api/supplier-payments/`           | List or record supplier payments. See [Supplier Payments](#supplier-payments).   |
| GET                     | `/api/supplier-payments/{id}/`      | Retrieve one supplier payment. Payments cannot be edited or deleted.             |
| POST                    | `/api/supplier-payments/{id}/void/` | Void a payment with a reason.                                                    |
| GET, POST               | `/api/ingredient-categories/`       | List or create ingredient categories.                                            |
| GET, PUT, PATCH, DELETE | `/api/ingredient-categories/{id}/`  | Retrieve, update, or delete one category.                                        |
| GET, POST               | `/api/ingredients/`                 | List or create ingredients.                                                      |
| GET, PUT, PATCH, DELETE | `/api/ingredients/{id}/`            | Retrieve, update, or delete one ingredient.                                      |
| GET, POST               | `/api/recipe-ingredients/`          | List or add ingredients to a menu item recipe.                                   |
| GET, PUT, PATCH, DELETE | `/api/recipe-ingredients/{id}/`     | Retrieve, update, or delete one recipe line.                                     |
| GET                     | `/api/ingredient-stocks/`           | Read-only branch/warehouse stock list.                                           |
| GET                     | `/api/ingredient-stocks/{id}/`      | Read-only stock detail.                                                          |
| GET                     | `/api/ingredient-stocks/low-stock/` | Stock at or below the reorder level. See [Low Stock](#low-stock).               |
| GET                     | `/api/stock-movements/`             | Read-only history of every stock change. See [Stock Movements](#stock-movements). |
| GET, POST               | `/api/stock-adjustments/`           | List or create manual stock corrections. See [Stock Adjustments](#stock-adjustments). |
| GET                     | `/api/stock-adjustments/{id}/`      | Retrieve one adjustment. Adjustments cannot be edited or deleted.                |
| GET, POST               | `/api/purchase-orders/`             | List or create purchase orders.                                                  |
| GET, PUT, PATCH, DELETE | `/api/purchase-orders/{id}/`        | Retrieve, update, or delete one purchase order. `paid_amount` comes from supplier payments. |
| GET, POST               | `/api/goods-received/`              | List or receive purchase order items into stock.                                 |
| GET                     | `/api/goods-received/{id}/`         | Retrieve one GRN record. GRNs cannot be edited or deleted; use a stock adjustment to correct stock. |
| GET, POST               | `/api/inventory-consumptions/`      | List or create kitchen/production consumption.                                   |
| GET                     | `/api/inventory-consumptions/{id}/` | Retrieve one consumption record. Records cannot be edited or deleted.            |
| GET, POST               | `/api/kitchen-wastages/`            | List or create wastage.                                                          |
| GET                     | `/api/kitchen-wastages/{id}/`       | Retrieve one wastage record. Records cannot be edited or deleted.                |
| GET, POST               | `/api/branch-transfers/`            | List or create branch warehouse transfers.                                       |
| GET, PUT, PATCH, DELETE | `/api/branch-transfers/{id}/`       | Retrieve, update, or delete one transfer. Completed transfers cannot be changed or deleted. |

List endpoints support `search`, `ordering`, `page`, and `page_size`. Stock, purchase, GRN, and movement endpoints also support relevant UUID filters such as `branch_id`, `warehouse_id`, `ingredient_id`, `supplier_id`, and `purchase_ref_id`.

### Ingredient Unit

`POST /api/ingredient-units/`

Request:

```json
{
  "name": "Kilogram",
  "short_name": "kg",
  "status": "active"
}
```

Response:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "unit-uuid",
    "business_id": "business-uuid",
    "name": "Kilogram",
    "short_name": "kg",
    "status": "active",
    "created_at": "2026-10-12T10:00:00Z",
    "updated_at": "2026-10-12T10:00:00Z"
  }
}
```

### Supplier

`POST /api/suppliers/`

Request:

```json
{
  "name": "Fresh Supplier",
  "contact_person": "Rahim",
  "email": "supplier@example.com",
  "phone": "01700000002",
  "address": "Dhaka",
  "tax_number": "BIN-123",
  "opening_balance": "10.00",
  "status": "active"
}
```

Response:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "supplier-uuid",
    "business_id": "business-uuid",
    "name": "Fresh Supplier",
    "contact_person": "Rahim",
    "email": "supplier@example.com",
    "phone": "01700000002",
    "address": "Dhaka",
    "tax_number": "BIN-123",
    "opening_balance": "10.00",
    "current_balance": "10.00",
    "status": "active",
    "created_at": "2026-10-12T10:00:00Z",
    "updated_at": "2026-10-12T10:00:00Z"
  }
}
```

### Ingredient Category

`POST /api/ingredient-categories/`

Request:

```json
{
  "name": "Vegetables",
  "description": "Fresh kitchen vegetables",
  "status": "active"
}
```

Response:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "category-uuid",
    "business_id": "business-uuid",
    "name": "Vegetables",
    "description": "Fresh kitchen vegetables",
    "status": "active",
    "created_at": "2026-10-12T10:00:00Z",
    "updated_at": "2026-10-12T10:00:00Z"
  }
}
```

### Ingredient

`POST /api/ingredients/`

Request:

```json
{
  "category_id": "category-uuid",
  "unit_id": "unit-uuid",
  "name": "Potato",
  "sku": "POT-001",
  "cost_per_unit": "5.00",
  "reorder_level": "2.000",
  "is_perishable": false,
  "status": "active"
}
```

Response:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "ingredient-uuid",
    "business_id": "business-uuid",
    "category_id": "category-uuid",
    "unit": {
      "id": "unit-uuid",
      "business_id": "business-uuid",
      "name": "Kilogram",
      "short_name": "kg",
      "status": "active",
      "created_at": "2026-10-12T10:00:00Z",
      "updated_at": "2026-10-12T10:00:00Z"
    },
    "unit_id": "unit-uuid",
    "name": "Potato",
    "sku": "POT-001",
    "cost_per_unit": "5.00",
    "reorder_level": "2.000",
    "is_perishable": false,
    "status": "active",
    "created_at": "2026-10-12T10:00:00Z",
    "updated_at": "2026-10-12T10:00:00Z"
  }
}
```

### Purchase Order

Purchase numbers are generated automatically as `PUR-YYYYMMDD-0001` per business.

`POST /api/purchase-orders/`

Request:

```json
{
  "branch_id": "branch-uuid",
  "warehouse_id": "warehouse-uuid",
  "supplier_id": "supplier-uuid",
  "purchase_date": "2026-10-12",
  "expected_delivery_date": "2026-10-14",
  "status": "ORDERED",
  "discount_amount": "0.00",
  "tax_amount": "0.00",
  "shipping_charge": "0.00",
  "paid_amount": "0.00",
  "notes": "Weekly purchase",
  "items": [
    {
      "ingredient_id": "ingredient-uuid",
      "quantity": "10.000",
      "unit_price": "5.00",
      "note": "Fresh stock"
    }
  ]
}
```

Response:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "purchase-order-uuid",
    "business": "business-uuid",
    "purchase_number": "PUR-20261012-0001",
    "branch": {"id": "branch-uuid", "name": "Main Branch"},
    "branch_id": "branch-uuid",
    "warehouse": {"id": "warehouse-uuid", "name": "Main Store"},
    "warehouse_id": "warehouse-uuid",
    "supplier": {"id": "supplier-uuid", "name": "Fresh Supplier"},
    "supplier_id": "supplier-uuid",
    "purchase_date": "2026-10-12",
    "expected_delivery_date": "2026-10-14",
    "status": "ORDERED",
    "subtotal": "50.00",
    "discount_amount": "0.00",
    "tax_amount": "0.00",
    "shipping_charge": "0.00",
    "paid_amount": "0.00",
    "payable_amount": "50.00",
    "payment_status": "UNPAID",
    "notes": "Weekly purchase",
    "items": [
      {
        "id": "purchase-item-uuid",
        "ingredient_id": "ingredient-uuid",
        "quantity": "10.000",
        "unit_price": "5.00",
        "total_price": "50.00",
        "received_quantity": "0.000",
        "note": "Fresh stock"
      }
    ],
    "created_by": {"id": "user-uuid", "email": "owner@example.com", "role": "BUSINESS_ADMIN"},
    "created_at": "2026-10-12T10:00:00Z",
    "updated_at": "2026-10-12T10:00:00Z"
  }
}
```

### Supplier Balance and Payments

`current_balance` is what the business owes the supplier. It is always recalculated from the records:

`current_balance = opening_balance + payable of confirmed purchase orders − completed supplier payments`

- Confirmed purchase orders are `ORDERED`, `PARTIAL_RECEIVED` and `RECEIVED`. `DRAFT` and `CANCELLED` orders are not owed.
- A purchase order's `paid_amount` and `payment_status` (`UNPAID`, `PARTIAL`, `PAID`) come from its completed payments.
- `paid_amount` can still be sent when creating a confirmed purchase order; it is recorded as an `OTHER` payment. On update, sending `paid_amount` returns `400`; use `/api/supplier-payments/`.
- A purchase order with completed payments cannot change supplier, be set back to `DRAFT` or `CANCELLED`, or have its payable amount reduced below what is already paid. Void its payments first. It also cannot be deleted.
- Changing a supplier's `opening_balance`, or deleting an unpaid purchase order, recalculates the balance.
- A negative balance means the supplier owes the business (for example after an advance).

#### Supplier Payments

`GET /api/supplier-payments/`, `GET /api/supplier-payments/{id}/`, `POST /api/supplier-payments/`, `POST /api/supplier-payments/{id}/void/`

Payments are created and read only; a wrong payment is voided, never edited or deleted. Creating and voiding is allowed for business admins, managers and inventory managers (others get `403`).

Pay a purchase order:

```json
{
  "purchase_order_id": "purchase-order-uuid",
  "amount": "20.00",
  "payment_method": "BANK_TRANSFER",
  "payment_date": "2026-10-21",
  "transaction_reference": "TRX-1001",
  "note": "First installment"
}
```

Pay on account (against the supplier's total balance, business admins only):

```json
{
  "supplier_id": "supplier-uuid",
  "amount": "30.00",
  "payment_method": "CASH"
}
```

| Field | Notes |
| ----- | ----- |
| `purchase_order_id` | Optional. The order must be confirmed and in a branch you can access. The amount cannot be more than its due (`payable_amount - paid_amount`). |
| `supplier_id` | Required without `purchase_order_id`; optional with it (must match the order's supplier). On-account amounts cannot be more than the supplier's balance. |
| `amount` | Greater than zero. |
| `payment_method` | `CASH`, `BANK_TRANSFER`, `CHEQUE`, `MOBILE_BANKING`, `CARD`, or `OTHER`. |
| `payment_date` | Optional, defaults to today in the business time zone. |

Response (`201`):

```json
{
  "id": "payment-uuid",
  "payment_number": "SPY-20261021-0001",
  "supplier": {"id": "supplier-uuid", "name": "Fresh Supplier"},
  "purchase_order": {"id": "purchase-order-uuid", "purchase_number": "PUR-20261021-0001"},
  "amount": "20.00",
  "payment_method": "BANK_TRANSFER",
  "payment_date": "2026-10-21",
  "status": "COMPLETED",
  "transaction_reference": "TRX-1001",
  "note": "First installment",
  "created_by_email": "owner@example.com",
  "voided_at": null,
  "voided_by_email": null,
  "void_reason": "",
  "created_at": "2026-10-21T10:00:00Z"
}
```

Void a payment: `POST /api/supplier-payments/{id}/void/` with `{"reason": "Cheque bounced"}`. The payment becomes `VOID`, and the purchase order and supplier balance are recalculated. Voiding twice returns `400`. Only business admins can void on-account payments.

List filters: `supplier_id`, `purchase_order_id`, `status`, `payment_method`, `date_from`/`date_to` (on `payment_date`), `search`. Business admins see all payments of the business; branch staff see only payments for purchase orders of their branch.

#### Supplier Statement

`GET /api/suppliers/{id}/statement/?date_from=2026-10-01&date_to=2026-10-31`

Dates are optional. Available to business admins, managers and inventory managers.

```json
{
  "supplier": {"id": "supplier-uuid", "name": "Fresh Supplier"},
  "date_from": "2026-10-01",
  "date_to": "2026-10-31",
  "opening_balance": "100.00",
  "total_purchases": "70.00",
  "total_payments": "50.00",
  "closing_balance": "120.00",
  "entries": [
    {"date": "2026-10-01", "type": "PURCHASE", "reference": "PUR-20261001-0001", "purchase_order_id": "po-uuid", "debit": "55.00", "credit": "0.00", "balance": "155.00"},
    {"date": "2026-10-05", "type": "PAYMENT", "reference": "SPY-20261005-0001", "purchase_order_id": "po-uuid", "debit": "0.00", "credit": "50.00", "balance": "105.00"},
    {"date": "2026-10-10", "type": "PURCHASE", "reference": "PUR-20261010-0001", "purchase_order_id": "po-uuid-2", "debit": "15.00", "credit": "0.00", "balance": "120.00"}
  ]
}
```

`opening_balance` here is the balance at the start of `date_from` (the supplier's opening balance plus everything before it). Purchases use `purchase_date`, payments use `payment_date`; void payments and draft or cancelled orders are not listed.

### Goods Received

Goods received numbers are generated automatically as `GRN-YYYYMMDD-0001` per business. Creating a GRN updates purchase item received quantity, purchase status, and branch warehouse stock.

`POST /api/goods-received/`

Request:

```json
{
  "purchase_ref_id": "purchase-order-uuid",
  "received_date": "2026-10-12",
  "notes": "Partial delivery",
  "items": [
    {
      "purchase_item_id": "purchase-item-uuid",
      "received_quantity": "6.000",
      "purchase_price": "5.00"
    }
  ]
}
```

Response:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "grn-uuid",
    "business": "business-uuid",
    "grn_no": "GRN-20261012-0001",
    "purchase_ref": "purchase-order-uuid",
    "purchase_ref_id": "purchase-order-uuid",
    "branch": {"id": "branch-uuid", "name": "Main Branch"},
    "warehouse": "warehouse-uuid",
    "received_date": "2026-10-12",
    "notes": "Partial delivery",
    "items": [
      {
        "id": "grn-item-uuid",
        "purchase_item_id": "purchase-item-uuid",
        "received_quantity": "6.000",
        "purchase_price": "5.00"
      }
    ],
    "created_by": {"id": "user-uuid", "email": "owner@example.com", "role": "BUSINESS_ADMIN"},
    "created_at": "2026-10-12T10:00:00Z",
    "updated_at": "2026-10-12T10:00:00Z"
  }
}
```

Validation: cancelled purchases cannot be received, purchase items must belong to `purchase_ref_id`, and `received_quantity` cannot exceed the remaining quantity.

### Recipe Ingredients

A recipe line says how much of an ingredient one unit of a menu item uses. Leave `variant_id` empty to apply the line to every variant of the item, or set it to apply only to that variant. When a burger is ordered as the `Double` variant, both the shared lines and the `Double` lines are used.

`POST /api/recipe-ingredients/`

Request:

```json
{
  "menu_item_id": "menu-item-uuid",
  "variant_id": null,
  "ingredient_id": "ingredient-uuid",
  "quantity": "0.150",
  "note": "150 g per burger"
}
```

Response:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "recipe-ingredient-uuid",
    "business_id": "business-uuid",
    "menu_item_id": "menu-item-uuid",
    "menu_item_name": "Burger",
    "variant_id": null,
    "variant_name": null,
    "ingredient_id": "ingredient-uuid",
    "ingredient": {"id": "ingredient-uuid", "name": "Beef", "sku": "BEEF-001", "unit": {"short_name": "kg"}},
    "quantity": "0.150",
    "note": "150 g per burger",
    "created_at": "2026-10-21T10:00:00Z",
    "updated_at": "2026-10-21T10:00:00Z"
  }
}
```

List filters: `menu_item_id`, `variant_id`, `ingredient_id`, `branch_id`. Search: menu item, variant, ingredient name or SKU.

Validation: the menu item must be in a branch you can access, the variant must belong to the menu item, the ingredient must belong to your business, `quantity` must be greater than zero, and the same ingredient cannot be added twice to the same item/variant.

#### Automatic Stock Deduction From Orders

- When an order is created, recipe ingredients for all non-cancelled items are taken out of the branch's **default sale warehouse** (`is_default_sale_warehouse=true`). Combos use the recipes of their combo items multiplied by the combo item quantity.
- Each deduction is recorded as a stock movement with `movement_type: "SALE"` and the order as its reference.
- Editing order items, cancelling a kitchen ticket or ticket item, and deleting an order adjust stock to match. Returned stock is recorded as `SALE_RETURN` and does not change `last_purchase_price`.
- If any ingredient is short, the order request fails with `400` and nothing is saved:

```json
{"items": ["Insufficient stock for: Beef (needs 0.300, available 0.100)."]}
```

- If the order uses recipe ingredients and the branch has no default sale warehouse, the request fails with `400`. Items without a recipe and addons do not affect stock.

### Ingredient Stock

`GET /api/ingredient-stocks/?branch_id=branch-uuid&warehouse_id=warehouse-uuid`

Response:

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
      "id": "stock-uuid",
      "branch": {"id": "branch-uuid", "name": "Main Branch"},
      "warehouse": {"id": "warehouse-uuid", "name": "Main Store"},
      "ingredient": {"id": "ingredient-uuid", "name": "Potato", "sku": "POT-001"},
      "quantity": "6.000",
      "avg_cost": "5.00",
      "last_purchase_price": "5.00",
      "created_at": "2026-10-12T10:00:00Z",
      "updated_at": "2026-10-12T10:00:00Z"
    }
  ]
}
```

### Low Stock

`GET /api/ingredient-stocks/low-stock/` lists stock rows where `quantity <= ingredient.reorder_level` (ingredients with a reorder level of `0` are never low), lowest quantity first. It supports the same filters as the stock list (`branch_id`, `warehouse_id`, `ingredient_id`, `search`, pagination).

The stock list also accepts `?low_stock=true`, and every stock row includes `"is_low_stock": true|false`.

#### Low Stock Email Alert

When a stock change takes an ingredient from above its reorder level to at or below it (a sale, consumption, wastage, transfer out or adjustment), one email is sent to the business owner, the branch manager and the warehouse incharge (those that exist). Further decreases while the stock stays low do not send repeat emails; a new alert is sent after the stock goes back above the level and drops again. The email is sent only after the change is saved, and a mail failure never blocks the stock change. Turn alerts off with `LOW_STOCK_EMAIL_ALERTS=False`.

### Stock Movements

`GET /api/stock-movements/` (read-only)

Every stock change is recorded here: `PURCHASE`, `SALE`, `SALE_RETURN`, `CONSUMPTION`, `WASTAGE`, `TRANSFER_IN`, `TRANSFER_OUT`, `ADJUSTMENT_IN`, `ADJUSTMENT_OUT`.

Query parameters: `branch_id`, `warehouse_id`, `ingredient_id`, `movement_type`, `reference_type` (e.g. `OrderModel`, `GoodsReceivedModel`, `StockAdjustmentModel`), `reference_id`, `date_from` + `date_to` (`YYYY-MM-DD`, each branch's local dates), `search`, `ordering` (`created_at`, `quantity`, `movement_type`), `page`, `page_size`.

```json
{
  "id": "movement-uuid",
  "branch": {"id": "branch-uuid", "name": "Main"},
  "warehouse": {"id": "warehouse-uuid", "name": "Store"},
  "ingredient": {"id": "ingredient-uuid", "name": "Bun", "sku": "BUN", "unit": "pc"},
  "movement_type": "ADJUSTMENT_OUT",
  "quantity": "-1.000",
  "unit_cost": "2.00",
  "value": "-2.00",
  "reference_type": "StockAdjustmentModel",
  "reference_id": "adjustment-uuid",
  "note": "Damaged",
  "created_by_email": "owner@example.com",
  "created_at": "2026-10-21T10:00:00Z"
}
```

`quantity` and `value` are negative for stock going out and positive for stock coming in.

### Stock Adjustments

`GET /api/stock-adjustments/`, `GET /api/stock-adjustments/{id}/`, `POST /api/stock-adjustments/`

Corrects stock by hand, for example after a physical count, or for damaged, expired or found items. Adjustments cannot be edited or deleted; fix a mistake with another adjustment. Creating one is allowed for business admins, managers, inventory managers and warehouse incharges (others get `403`).

Request:

```json
{
  "branch_id": "branch-uuid",
  "warehouse_id": "warehouse-uuid",
  "ingredient_id": "ingredient-uuid",
  "adjustment_type": "SET",
  "quantity": "4.000",
  "reason": "COUNT_CORRECTION",
  "note": "Monthly stock count"
}
```

| Field | Notes |
| ----- | ----- |
| `adjustment_type` | `ADD` (add `quantity`), `REMOVE` (take away `quantity`), or `SET` (the counted quantity; the difference is calculated). |
| `quantity` | Greater than zero for `ADD`/`REMOVE`; zero or more for `SET`. |
| `reason` | `COUNT_CORRECTION`, `OPENING_STOCK`, `DAMAGED`, `EXPIRED`, `LOST`, `FOUND`, or `OTHER`. |
| `unit_cost` | Optional, only for stock that is added. Defaults to the current average cost, or the ingredient's `cost_per_unit` when there is no stock yet. Not allowed for `REMOVE`. |
| `note` | Optional. Also used as the stock movement note. |

Response (`201`):

```json
{
  "id": "adjustment-uuid",
  "branch": {"id": "branch-uuid", "name": "Main"},
  "warehouse": {"id": "warehouse-uuid", "name": "Store"},
  "ingredient": {"id": "ingredient-uuid", "name": "Bun", "sku": "BUN", "unit": "pc"},
  "adjustment_type": "SET",
  "reason": "COUNT_CORRECTION",
  "quantity": "4.000",
  "unit_cost": "2.00",
  "previous_quantity": "7.000",
  "new_quantity": "4.000",
  "difference": "-3.000",
  "note": "Monthly stock count",
  "created_by_email": "owner@example.com",
  "created_at": "2026-10-21T10:00:00Z"
}
```

Errors (`400`): removing more than is in stock, a `SET` that equals the current quantity (`"Stock is already 4.000; nothing to adjust."`), invalid `reason`, or a branch/warehouse/ingredient outside your business. List filters: `branch_id`, `warehouse_id`, `ingredient_id`, `adjustment_type`, `reason`.

### Inventory Consumption

`POST /api/inventory-consumptions/`

Request:

```json
{
  "branch_id": "branch-uuid",
  "warehouse_id": "warehouse-uuid",
  "ingredient_id": "ingredient-uuid",
  "quantity": "2.000",
  "note": "Kitchen production"
}
```

Response:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "consumption-uuid",
    "branch_id": "branch-uuid",
    "warehouse_id": "warehouse-uuid",
    "ingredient_id": "ingredient-uuid",
    "quantity": "2.000",
    "unit_cost": "5.00",
    "note": "Kitchen production",
    "created_by": "user-uuid",
    "created_at": "2026-10-12T10:00:00Z",
    "updated_at": "2026-10-12T10:00:00Z"
  }
}
```

Creating consumption decreases stock. If stock is not enough, the API returns `400 Bad Request`.

### Kitchen Wastage

`POST /api/kitchen-wastages/`

Request:

```json
{
  "branch_id": "branch-uuid",
  "warehouse_id": "warehouse-uuid",
  "ingredient_id": "ingredient-uuid",
  "quantity": "1.000",
  "reason": "Spoiled",
  "note": "Expired before prep"
}
```

Response:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "wastage-uuid",
    "branch_id": "branch-uuid",
    "warehouse_id": "warehouse-uuid",
    "ingredient_id": "ingredient-uuid",
    "quantity": "1.000",
    "unit_cost": "5.00",
    "reason": "Spoiled",
    "note": "Expired before prep",
    "created_by": "user-uuid",
    "created_at": "2026-10-12T10:00:00Z",
    "updated_at": "2026-10-12T10:00:00Z"
  }
}
```

Creating wastage decreases stock and records a wastage stock movement.

### Branch Transfer

Transfer numbers are generated automatically as `TRF-YYYYMMDD-0001` per business. A transfer with `status: COMPLETED` immediately decreases source warehouse stock and increases destination warehouse stock. A draft transfer can later be patched to `COMPLETED`; completed transfers cannot be changed.

`POST /api/branch-transfers/`

Request:

```json
{
  "from_branch_id": "source-branch-uuid",
  "from_warehouse_id": "source-warehouse-uuid",
  "to_branch_id": "destination-branch-uuid",
  "to_warehouse_id": "destination-warehouse-uuid",
  "transfer_date": "2026-10-12",
  "status": "COMPLETED",
  "notes": "Move stock to airport branch",
  "items": [
    {
      "ingredient_id": "ingredient-uuid",
      "quantity": "3.000"
    }
  ]
}
```

Response:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "transfer-uuid",
    "business": "business-uuid",
    "transfer_no": "TRF-20261012-0001",
    "from_branch_id": "source-branch-uuid",
    "from_warehouse_id": "source-warehouse-uuid",
    "to_branch_id": "destination-branch-uuid",
    "to_warehouse_id": "destination-warehouse-uuid",
    "transfer_date": "2026-10-12",
    "status": "COMPLETED",
    "notes": "Move stock to airport branch",
    "items": [
      {
        "id": "transfer-item-uuid",
        "ingredient_id": "ingredient-uuid",
        "quantity": "3.000",
        "unit_cost": "5.00",
        "created_at": "2026-10-12T10:00:00Z",
        "updated_at": "2026-10-12T10:00:00Z"
      }
    ],
    "created_by": {"id": "user-uuid", "email": "owner@example.com", "role": "BUSINESS_ADMIN"},
    "created_at": "2026-10-12T10:00:00Z",
    "updated_at": "2026-10-12T10:00:00Z"
  }
}
```

### Inventory Validation Rules

| Rule               | Behavior                                                                                                                                   |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------ |
| Business ownership | Units, suppliers, categories, ingredients, purchases, GRNs, and transfers are isolated by business.                                        |
| Branch access      | Business admins can access all own branches; staff can access only their assigned branch.                                                  |
| Warehouse relation | `warehouse_id` must belong to the selected `branch_id`. Transfer warehouses must belong to their matching source/destination branches. |
| Stock availability | Consumption, wastage, completed transfers, and orders that use recipe ingredients fail with `400` if source stock is insufficient.         |
| Supplier balances  | Supplier `current_balance` and purchase order `paid_amount`/`payment_status` are recalculated from purchase orders and supplier payments. See [Supplier Balance and Payments](#supplier-balance-and-payments). |
| History            | GRNs, consumption, wastage and stock adjustments are create-only, and completed transfers cannot be deleted, so stock always matches its movement history. Correct mistakes with a stock adjustment. |
| Auto numbers       | Purchase order, GRN, and transfer numbers are generated automatically per business and date.                                               |

## Order Management

Customer endpoints are available at `/api/customers/`.

Reservation endpoints are available at `/api/reservations/`.

Permission behavior:

| User role           | Access                                                                                                 |
| ------------------- | ------------------------------------------------------------------------------------------------------ |
| Super Admin         | Can list/retrieve all customers and reservations. Cannot create, update, or delete.                    |
| Business Admin      | Can create, list, retrieve, update, and delete customers/reservations for their own business branches. |
| Active branch staff | Can create, list, retrieve, update, and delete customers/reservations for their assigned branch.       |
| Other roles         | No access.                                                                                             |

### List Customers

Endpoint:

`GET /api/customers/`

Query parameters:

| Name                    | Notes                                                                                                      |
| ----------------------- | ---------------------------------------------------------------------------------------------------------- |
| `branch_id`           | Optional branch UUID filter.                                                                               |
| `search`              | Searches full name, email, phone, address, and branch name.                                                |
| `ordering`            | One of`full_name`, `loyalty_points`, `created_at`, `updated_at`; prefix with `-` for descending. |
| `page`, `page_size` | Pagination.                                                                                                |

### Get Customer

Endpoint:

`GET /api/customers/{id}/`

### Create Customer

Endpoint:

`POST /api/customers/`

Request body:

```json
{
  "branch_id": "branch-uuid",
  "full_name": "Customer One",
  "email": "customer@example.com",
  "phone": "01700000001",
  "address": "42 Food Street"
}
```

Response body:

```json
{
    "success": true,
    "message": "Created successfully",
    "data": {
        "id": "fdaedaff-787b-40d4-8efa-3f4bdc2df401",
        "branch": {
            "id": "96806f83-7690-4657-a27e-9a9e7f893596",
            "name": "New Main Branch",
            "business": {
                "id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
                "user_details": {
                    "id": "687061e4-9906-47ac-ae5c-e8dd91c87715",
                    "username": "owner@example.com",
                    "email": "owner@example.com",
                    "role": "BUSINESS_ADMIN"
                },
                "name": "Demo Restaurant",
                "contact_person": "Business Owner",
                "email": "restaurant@example.com",
                "phone_number": "01700000001",
                "is_active": true
            },
            "business_id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
            "address": "42 Food Street",
            "phone_number": "01700000001",
            "branch_manager": {
                "id": "4a94eae7-07f7-4041-b29c-dc27bbc6ceac",
                "user_id": "3e0508e3-8a6c-4cba-aec6-d645cb82fa0e",
                "full_name": "New Staff with manager",
                "business_id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
                "branch_id": "96806f83-7690-4657-a27e-9a9e7f893596",
                "email": "staff3@example.com",
                "phone": "017000000023",
                "join_date": "2026-10-11",
                "role": "MANAGER",
                "status": "active",
                "created_at": "2026-10-11T18:47:22.102191Z",
                "updated_at": "2026-10-11T18:47:22.102204Z"
            },
            "opening_time": "09:00:00",
            "closing_time": "22:00:00",
            "vat_tax_percentage": "5.00",
            "map_url": "https://maps.example.com/main",
            "status": "active",
            "created_at": "2026-10-11T18:15:54.521506Z",
            "updated_at": "2026-10-11T18:47:54.939690Z"
        },
        "full_name": "Customer One",
        "email": "customer@example.com",
        "phone": "01700000001",
        "address": "42 Food Street",
        "loyalty_points": 0,
        "created_at": "2026-10-11T20:11:23.395494Z",
        "updated_at": "2026-10-11T20:11:23.395510Z"
    }
}
```

Notes:

| Field              | Required  | Notes                                                           |
| ------------------ | --------- | --------------------------------------------------------------- |
| `branch_id`      | Yes       | Must be an allowed branch for the authenticated user.           |
| `full_name`      | Yes       | Customer full name.                                             |
| `email`          | No        | Must be unique inside the branch when provided.                 |
| `phone`          | No        | Must be unique inside the branch when provided.                 |
| `address`        | No        | Customer address.                                               |
| `loyalty_points` | Read-only | Returned in responses only. New customers always start at`0`. |

Customer creation is blocked when the current business plan has reached its `customers` limit. A `null` limit means unlimited customers.

### Update Customer

Endpoint:

`PUT /api/customers/{id}/`

`PATCH /api/customers/{id}/`

Request body:

```json
{
  "phone": "01700000002",
  "address": "Updated Address"
}
```

### Delete Customer

Endpoint:

`DELETE /api/customers/{id}/`

Response body:

```json
{
  "success": true,
  "message": "Deleted successfully",
  "data": []
}
```

### List Reservations

Endpoint:

`GET /api/reservations/`

Query parameters:

| Name                    | Notes                                                                                                                                                             |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `branch_id`           | Optional branch UUID filter.                                                                                                                                      |
| `customer_id`         | Optional customer UUID filter.                                                                                                                                    |
| `reservation_date`    | Optional date filter, format`YYYY-MM-DD`.                                                                                                                       |
| `status`              | Optional`PENDING`, `CONFIRMED`, `CANCELLED`, `COMPLETED`, or `NO_SHOW`.                                                                                   |
| `source`              | Optional`phone`, `web`, `app`, or `walk_in`.                                                                                                              |
| `search`              | Searches customer name/email/phone, note, branch name, and table number.                                                                                          |
| `ordering`            | One of`reservation_date`, `reservation_time`, `number_of_guests`, `status`, `source`, `created_at`, `updated_at`; prefix with `-` for descending. |
| `page`, `page_size` | Pagination.                                                                                                                                                       |

Response body:

### Get Reservation

Endpoint:

`GET /api/reservations/{id}/`

### Create Reservation

Endpoint:

`POST /api/reservations/`

Request body:

```json
{
  "branch_id": "branch-uuid",
  "customer_id": "customer-uuid",
  "table_ids": ["table-uuid-1", "table-uuid-2"],
  "guest_name": "Walk In Guest",
  "guest_phone": "01700000009",
  "reservation_date": "2026-10-12",
  "reservation_time": "19:30:00",
  "duration_minutes": 90,
  "number_of_guests": 5,
  "status": "CONFIRMED",
  "source": "phone",
  "note": "Window side"
}
```

Response body:

```json
{
    "success": true,
    "message": "Created successfully",
    "data": {
        "id": "1ed9f030-347b-49d2-ab78-c802e6f49939",
        "branch": {
            "id": "96806f83-7690-4657-a27e-9a9e7f893596",
            "name": "New Main Branch",
            "address": "42 Food Street",
            "phone_number": "01700000001",
            "status": "active",
            "business_id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
            "business_name": "Demo Restaurant"
        },
        "customer": {
            "id": "fdaedaff-787b-40d4-8efa-3f4bdc2df401",
            "full_name": "Customer One",
            "email": "customer@example.com",
            "phone": "01700000001",
            "loyalty_points": 0,
            "branch_id": "96806f83-7690-4657-a27e-9a9e7f893596",
            "branch_name": "New Main Branch"
        },
        "tables": [
            {
                "id": "595b8dcd-1e43-4545-bd88-04d43226b9d2",
                "table_number": "T1",
                "capacity": 4,
                "status": "RESERVED",
                "branch_id": "96806f83-7690-4657-a27e-9a9e7f893596",
                "branch_name": "New Main Branch"
            }
        ],
        "total_table_capacity": 4,
        "guest_name": "Walk In Guest",
        "guest_phone": "01700000009",
        "reservation_date": "2026-10-12",
        "reservation_time": "19:30:00",
        "duration_minutes": 90,
        "starts_at": "2026-10-12T19:30:00+06:00",
        "ends_at": "2026-10-12T21:00:00+06:00",
        "number_of_guests": 4,
        "status": "CONFIRMED",
        "source": "phone",
        "note": "Window side",
        "order_id": null,
        "created_at": "2026-10-11T20:13:38.671513Z",
        "updated_at": "2026-10-11T20:13:38.671524Z"
    }
}
```

Notes:

| Field                | Required      | Notes                                                                                                                             |
| -------------------- | ------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| `branch_id`        | Yes           | Must be an allowed branch for the authenticated user.                                                                             |
| `customer_id`      | No            | Customer must belong to the selected branch. Can be`null` when guest details are provided.                                      |
| `guest_name`       | Conditionally | Required with`guest_phone` when `customer_id` is not provided.                                                                |
| `guest_phone`      | Conditionally | Required with`guest_name` when `customer_id` is not provided.                                                                 |
| `table_ids`        | No            | Select one or more tables, or leave empty/null and assign tables later.`table` is also accepted as a single table UUID or list. |
| `reservation_date` | Yes           | Format:`YYYY-MM-DD`.                                                                                                            |
| `reservation_time` | Yes           | Format:`HH:MM:SS`.                                                                                                              |
| `duration_minutes` | No            | Length of the booking in minutes, 15–720. Defaults to `90`. |
| `number_of_guests` | Yes           | When tables are selected, total table capacity must be equal to or greater than this number.                                      |
| `status`           | No            | `PENDING`, `CONFIRMED`, `CANCELLED`, `COMPLETED`, or `NO_SHOW` (only after the start time). Defaults to `PENDING`. |
| `source`           | No            | `phone`, `web`, `app`, or `walk_in`. The typo value `walik_in` is accepted and saved as `walk_in`.                    |
| `note`             | No            | Reservation note.                                                                                                                 |

Reservations can be created without tables and assigned later.

#### Booking Rules

| Rule | Behavior |
| ---- | -------- |
| Time window | A reservation covers `reservation_date` + `reservation_time` for `duration_minutes` (default 90, allowed 15–720). Responses include `starts_at` and `ends_at`. `reservation_date`/`reservation_time` are the branch's local time (its `effective_time_zone`); `starts_at`/`ends_at` are returned with that zone's offset, e.g. `2026-10-25T19:00:00+06:00`. |
| No double booking | A table cannot be in two `PENDING`/`CONFIRMED` reservations whose windows overlap. Back-to-back bookings are allowed (one ending at 20:30, the next starting at 20:30). The check also runs when a cancelled reservation is confirmed again. |
| No past bookings | An active reservation cannot start more than 15 minutes in the past. |
| Opening hours | When the branch has `opening_time` and `closing_time`, the reservation must start and end within them. For branches open past midnight (e.g. 18:00–02:00), only the start time is checked. |
| Occupied tables | A reservation starting within the hold window cannot use a table that is `OCCUPIED` right now. |

Example conflict error:

```json
{"table_ids": ["Table T1 is reserved on 2026-10-25 from 19:00 to 20:30."]}
```

#### Table Status and the Hold Window

Reservations do not change a table's stored status. The API shows a table as `RESERVED` only during the hold window: from `RESERVATION_HOLD_MINUTES` (default 30) before `starts_at` until `ends_at`. Outside that window the table is shown as `AVAILABLE` and can take walk-in orders, so a booking for next week does not block the table today. `OCCUPIED` always takes priority. Cancelling, completing, deleting or marking a reservation as no-show never frees a table that has an open order.

While a table is held, new orders on it return `400` unless they seat that reservation (see [Seat a Reservation](#seat-a-reservation)).

#### Table Availability

`GET /api/reservations/availability/?branch_id=branch-uuid&date=2026-10-25&time=19:30&duration_minutes=90&guests=5`

`duration_minutes` (default 90) and `guests` are optional. Available to business admins and active staff of the branch.

```json
{
  "success": true,
  "message": "Availability retrieved successfully",
  "data": {
    "branch_id": "branch-uuid",
    "time_zone": "Asia/Dhaka",
    "starts_at": "2026-10-25T19:30:00+06:00",
    "ends_at": "2026-10-25T21:00:00+06:00",
    "guests": 5,
    "available_capacity": 4,
    "enough_capacity": false,
    "tables": [
      {
        "id": "table-uuid-1", "table_number": "T1", "capacity": 2, "table_location": "Indoor",
        "available": false, "occupied": false,
        "conflicts": [{"reservation_id": "reservation-uuid", "guest": "Guest", "starts_at": "2026-10-25T19:00:00+06:00", "ends_at": "2026-10-25T20:30:00+06:00"}]
      },
      {
        "id": "table-uuid-2", "table_number": "T2", "capacity": 4, "table_location": "Indoor",
        "available": true, "occupied": false, "conflicts": []
      }
    ]
  }
}
```

`occupied` is `true` only when the requested time starts within the hold window and the table currently has an open order.

#### Mark No-Show

`POST /api/reservations/{id}/no-show/`

Sets a `PENDING`/`CONFIRMED` reservation to `NO_SHOW` after its start time, which frees its tables. Returns the updated reservation. Errors (`400`): the reservation is not active, or its start time has not passed yet.

#### Seat a Reservation

When the guest arrives, create the order with `reservation_id`:

```json
{
  "branch_id": "branch-uuid",
  "reservation_id": "reservation-uuid",
  "order_type": "DINE_IN",
  "items": [{"menu_item_id": "menu-item-uuid", "quantity": 2}]
}
```

- `table_ids`, `customer_id` and `guest_count` default to the reservation's tables, customer and number of guests when they are not sent.
- The reservation becomes `COMPLETED`, the order response includes `reservation`, and the reservation response includes `order_id`.
- The reservation must be in the same branch, `PENDING` or `CONFIRMED`, and not already linked to an order. It can only be linked when the order is created.

### Update Reservation

Endpoint:

`PUT /api/reservations/{id}/`

`PATCH /api/reservations/{id}/`

Request body:

```json
{
  "table_ids": ["table-uuid-2"],
  "number_of_guests": 4,
  "status": "CONFIRMED"
}
```

### Delete Reservation

Endpoint:

`DELETE /api/reservations/{id}/`

Response body:

```json
{
  "success": true,
  "message": "Deleted successfully",
  "data": []
}
```

### Restaurant Order Flow

Typical order flow:

1. Create or select a customer. For walk-in orders, `customer_id` can be omitted.
2. For dine-in orders, select a table and waiter.
3. Create the order with `items`. Each item references either a menu item/variant or a combo.
4. Addons are submitted under each item. The API snapshots addon name and price.
5. The API generates `order_number`, calculates `subtotal`, item totals, `payable_amount`, and `payment_status`.
6. Kitchen tracks each order item using `kitchen_status`. Recipe ingredients are deducted from the branch's default sale warehouse; see [Recipe Ingredients](#recipe-ingredients).
7. The logged-in user is stored automatically as `order_by`. Record payments through `/api/payments/`; completed payments determine `paid_amount` and `payment_status`.
8. For dine-in orders, the selected table must be `AVAILABLE` and not held by a reservation. After order creation, the table becomes `OCCUPIED` so another dine-in order cannot be created on that table until it is released. To seat a guest with a booking, send `reservation_id` (see [Seat a Reservation](#seat-a-reservation)).
9. On creation, any selected table becomes `OCCUPIED`, including when the order is paid upfront; the order response includes this updated status. Payment completion or refunds do not release the table, and ordinary order edits preserve its status. Staff release the table manually after service by calling `/api/orders/{id}/release-table/`.

### List Orders

Endpoint:

`GET /api/orders/`

Query parameters:

| Name                    | Notes                                                                                                                                                        |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `branch_id`           | Optional branch UUID filter.                                                                                                                                 |
| `customer_id`         | Optional customer UUID filter.                                                                                                                               |
| `table_id`            | Optional table UUID filter.                                                                                                                                  |
| `waiter_id`           | Optional waiter staff UUID filter.                                                                                                                           |
| `order_by_id`         | Optional logged-in user UUID filter.                                                                                                                         |
| `order_type`          | Optional`DINE_IN`, `TAKEAWAY`, `DELIVERY`, or `ONLINE`.                                                                                              |
| `payment_status`      | Optional`UNPAID`, `PARTIAL`, `PAID`, or `REFUNDED`.                                                                                                  |
| `search`              | Searches order number, customer name/phone, table number, waiter, order_by email/username, notes, and item name.                                             |
| `ordering`            | One of`order_number`, `created_at`, `updated_at`, `subtotal`, `paid_amount`, `payment_status`, `order_type`; prefix with `-` for descending. |
| `page`, `page_size` | Pagination.                                                                                                                                                  |

### Create Order

Endpoint:

`POST /api/orders/`

Request body:

```json
{
  "branch_id": "branch-uuid",
  "customer_id": "customer-uuid",
  "table_ids": ["table-uuid-1", "table-uuid-2"],
  "waiter_id": "waiter-staff-uuid",
  "offer_code": null,
  "guest_count": 8,
  "order_type": "DINE_IN",
  "discount_amount": "5.00",
  "tax_amount": "2.00",
  "service_charge": "3.00",
  "delivery_charge": "0.00",
  "paid_amount": "50.00",
  "notes": "No onion",
  "items": [
    {
      "menu_item_id": "menu-item-uuid",
      "variant_id": "variant-uuid",
      "quantity": 2,
      "note": "Well done",
      "addons": [
        {
          "addon_id": "addon-uuid"
        }
      ],
      "modifiers": [
        {
          "modifier_option_id": "modifier-option-uuid"
        }
      ]
    }
  ]
}
```

Response body:

```json
{
    "success": true,
    "message": "Created successfully",
    "data": {
        "id": "170ac761-f49b-4d01-bc56-e2ae90ab7ba9",
        "order_number": "ORD-20261011-0001",
        "branch": {
            "id": "96806f83-7690-4657-a27e-9a9e7f893596",
            "name": "New Main Branch",
            "address": "42 Food Street",
            "phone_number": "01700000001",
            "status": "active",
            "business_id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
            "business_name": "Demo Restaurant"
        },
        "customer": {
            "id": "fdaedaff-787b-40d4-8efa-3f4bdc2df401",
            "full_name": "Customer One",
            "email": "customer@example.com",
            "phone": "01700000001",
            "loyalty_points": 0,
            "branch_id": "96806f83-7690-4657-a27e-9a9e7f893596",
            "branch_name": "New Main Branch"
        },
        "tables": [
            {
                "id": "595b8dcd-1e43-4545-bd88-04d43226b9d2",
                "table_number": "T1",
                "capacity": 4,
                "status": "OCCUPIED",
                "branch_id": "96806f83-7690-4657-a27e-9a9e7f893596",
                "branch_name": "New Main Branch"
            }
        ],
        "waiter": {
            "id": "8cb67167-3c2e-4ba5-b798-b8c65e2cce6e",
            "user_id": null,
            "full_name": "Test Staff",
            "business_id": "0924f6b7-c78b-41e1-b70a-b3d22a23cb00",
            "branch_id": "96806f83-7690-4657-a27e-9a9e7f893596",
            "email": "staff@example.com",
            "phone": "01700000002",
            "join_date": "2026-10-11",
            "role": "WAITER",
            "status": "active",
            "created_at": "2026-10-11T18:33:49.802848Z",
            "updated_at": "2026-10-11T18:33:49.802862Z"
        },
        "order_by": {
            "id": "687061e4-9906-47ac-ae5c-e8dd91c87715",
            "username": "owner@example.com",
            "email": "owner@example.com",
            "role": "BUSINESS_ADMIN"
        },
        "guest_count": 2,
        "order_type": "DINE_IN",
        "subtotal": "24.00",
        "discount_amount": "0.00",
        "tax_amount": "0.00",
        "service_charge": "0.00",
        "delivery_charge": "0.00",
        "paid_amount": "0.00",
        "payable_amount": "24.00",
        "payment_status": "UNPAID",
        "notes": "No onion",
        "items": [
            {
                "id": "0a8b4c89-8d62-45a9-bfab-c41cc8afcaba",
                "menu_item": "269bc81d-dd3a-4da2-a6c6-0f0cfe86921f",
                "variant": "ab3ae701-1555-4a65-83bc-5b7f8b70ce89",
                "combo": null,
                "item_name": "Margherita - Regular",
                "quantity": 2,
                "unit_price": "10.00",
                "total_price": "24.00",
                "kitchen_status": "PENDING",
                "note": "Well done",
                "addons": [
                    {
                        "id": "80cc2684-0776-4dc2-b2c1-949ab7406d88",
                        "addon": "4eac7d9d-9ab1-4efb-8eef-a4583e87364d",
                        "name": "Extra Cheese",
                        "price": "2.00",
                        "created_at": "2026-10-11T21:07:38.500002Z",
                        "updated_at": "2026-10-11T21:07:38.500014Z"
                    }
                ],
                "created_at": "2026-10-11T21:07:38.499326Z",
                "updated_at": "2026-10-11T21:07:38.499339Z"
            }
        ],
        "created_at": "2026-10-11T21:07:38.497027Z",
        "updated_at": "2026-10-11T21:07:38.500386Z"
    }
}
```

Notes:

| Field                           | Required                | Notes                                                                                                                                                                                                                       |
| ------------------------------- | ----------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `order_number`                | Read-only               | Generated per branch and date as`ORD-YYYYMMDD-0001`, `ORD-YYYYMMDD-0002`, etc.                                                                                                                                          |
| `customer_id`                 | No                      | Customer must belong to the selected branch when provided.                                                                                                                                                                  |
| `table_ids` | Required for dine-in | Array of one or more distinct table UUIDs. All tables must belong to the selected branch and be `AVAILABLE`. |
| `waiter_id`                   | No                      | Must be an active`WAITER` staff member in the selected branch.                                                                                                                                                            |
| `order_by`                    | Read-only               | Automatically set to the logged-in user who creates the order.                                                                                                                                                              |
| `order_type`                  | No                      | `DINE_IN`, `TAKEAWAY`, `DELIVERY`, or `ONLINE`. Defaults to `DINE_IN`.                                                                                                                                            |
| `subtotal`                    | Read-only               | Sum of all item totals.                                                                                                                                                                                                     |
| `offer_id` / `offer_code`     | No                      | Apply a menu offer by UUID or by its code (case-insensitive). The offer must belong to the order branch, be active, and be inside its `start_at`–`end_at` window. Send `offer_id: null` on PATCH to remove it. |
| `offer`                       | Read-only               | Applied offer: `id`, `title`, `code`, `discount_type`, `discount_value`, `max_discount`, or `null`. |
| `reservation_id`              | No (create only)        | Seats a `PENDING`/`CONFIRMED` reservation; tables, customer and guest count default from it and the reservation becomes `COMPLETED`. See [Seat a Reservation](#seat-a-reservation). |
| `reservation`                 | Read-only               | Linked reservation: `id`, `status`, `guest_name`, `guest_phone`, `starts_at`, `number_of_guests`, or `null`. |
| `discount_amount`             | No                      | With an offer, calculated by the server and must not be sent (a non-zero value returns 400). Without an offer, a manual discount that cannot exceed `subtotal`. |
| `tax_amount`                  | No                      | When the branch has `vat_tax_percentage`, calculated by the server as `(subtotal - discount_amount) × VAT%` and any sent value is ignored. When the branch has no VAT set, the sent value is used. |
| `paid_amount`                 | Create only             | Optional initial payment for compatibility, recorded as a completed`OTHER` payment. Must be non-negative and cannot exceed the payable amount. On update, use `/api/payments/` instead; sending this field returns 400. |
| `payments`                    | Read-only               | Array of payment records, newest first, in order list/detail/create/update responses. Use the payments API to write records.                                                                                                |
| `payment_status`              | Read-only               | Derived from completed payments:`UNPAID`, `PARTIAL`, `PAID`, or `REFUNDED`. See Payment Status and Order Totals below.                                                                                              |
| `items`                       | Yes                     | At least one item is required when creating an order.                                                                                                                                                                       |
| `menu_item_id` / `combo_id` | One required            | Each item must use either a menu item or a combo, not both.                                                                                                                                                                 |
| `variant_id`                  | Required for menu items | If omitted, the default available variant is used when one exists.                                                                                                                                                          |
| `addons`                      | No                      | Addons must belong to the selected menu item. Addon name and price are snapshotted.                                                                                                                                         |
| `modifiers`                   | Depends on groups       | Array of `{"modifier_option_id": "uuid"}`. See [Order Item Modifiers](#order-item-modifiers). Responses return `id`, `modifier_option`, `group_name`, `name`, `extra_price`. |
| `kitchen_status`              | No                      | `PENDING`, `PREPARING`, `READY`, `SERVED`, or `CANCELLED`. Defaults to `PENDING`.                                                                                                                               |

#### What Can Be Ordered

New order lines are checked against the current menu. The request returns `400` with the reason in `items` (or `addon_id` / `modifier_option_id`) when:

| Choice | Rejected when |
| ------ | ------------- |
| Menu item | Deleted, `is_active: false`, `is_available: false`, its category is deleted or `is_active: false`, or the current time is outside the item's or category's `available_from`–`available_to` window. |
| Variant | Deleted or `is_available: false`. |
| Addon | Deleted or `is_available: false`. |
| Modifier option | Deleted, `is_available: false`, or not part of the item's modifier groups. |
| Combo | Deleted, `is_active: false`, `is_available: false`, outside `valid_from`–`valid_to`, or any of its items or variants is unavailable as above. |

- Time windows use the branch's local time (see [Time Zones](#time-zones)). A window such as `22:00`–`02:00` crosses midnight.
- When editing an order, lines, addons and modifier options already on the order are kept even if the menu changed since; only newly added choices are checked.

Example errors:

```json
{"items": ["Burger is not available right now."]}
{"items": ["Breakfast Platter is not served at this time."]}
{"items": ["Burger Combo is not available: Fries has been removed from the menu."]}
```

#### Order Item Modifiers

Modifier groups are defined per menu item under [Modifier Groups](#modifier-groups). When ordering a menu item:

- Every selected option must belong to a group of that menu item and be available. Each option can be selected once. Combos cannot take modifiers.
- A group needs at least `min_select` options, or at least 1 when `is_required` is true. If such a group has no selection, its available `is_default` options are used.
- A group allows at most `max_select` options. `max_select: 0` means no limit.
- Item total: `(variant price + addon prices + modifier extra prices) × quantity`.
- Group name, option name and `extra_price` are snapshotted, so later menu changes do not change existing orders. On PATCH, sending `items` replaces all items and their modifiers.
- Kitchen ticket items show `addons` (`id`, `name`) and `modifiers` (`id`, `group_name`, `name`).

Example errors:

```json
{"modifiers": ["Select at least 1 option(s) for Spice."]}
{"modifiers": ["Select at most 2 option(s) for Extras."]}
{"modifier_option_id": ["Large is not a modifier of Burger."]}
```

#### Discounts, Offers and Tax

- Offer discount: `percent` offers take `discount_value`% of the eligible amount, capped by `max_discount`; `flat` offers take `discount_value`. The discount never exceeds the eligible amount.
- Eligible amount: the whole `subtotal`, or, when the offer has `applies_to_items` / `applies_to_categories`, only the totals of matching menu-item lines (combos are not eligible for restricted offers).
- `min_order_amount` is checked against `subtotal`. Changing items recalculates the discount and tax; if the order no longer meets the minimum, the update returns 400.
- Offer dates are checked only when the offer is applied, so later edits to an order keep its offer after the offer expires.
- If a recalculation would make `payable_amount` lower than completed payments, the request returns 400 and nothing is saved.

Example errors:

```json
{"offer_code": ["Invalid offer code for this branch."]}
{"offer_id": ["This offer needs a minimum order amount of 500.00."]}
{"discount_amount": ["Discount is calculated from the offer; do not send both."]}
```

Select any number of distinct tables from the same branch. Dine-in orders require at least one table. Newly selected tables must be `AVAILABLE`; no minimum or maximum table count is inferred from `guest_count`.

Responses include `tables`, an array of table details with their current statuses. Send `table_ids` with one UUID for one table or multiple UUIDs for multiple tables. On PATCH, `table_ids` replaces the selection; omitting it preserves the selection. An empty selection is only allowed for non-dine-in orders. Order request and response bodies no longer use `table_id` or `table`.

All selected tables become `OCCUPIED`. Payments do not release them. `POST /api/orders/{id}/release-table/` releases all selected tables together and returns `table_ids`. Filtering orders by `table_id` or searching a table number matches any selected table. Removing tables from an order or deleting the order releases those tables when no other open dine-in order uses them.

Deployment: apply `python manage.py migrate order_management` before using these fields. Migrations `0003_order_tables` and `0004_remove_order_table` preserve existing table links in `tables`, then remove the old single-table field.

On order creation, the selected table is marked `OCCUPIED`, even if the order is paid upfront, and the response includes the updated table status. A new dine-in order cannot be created with that table until the table becomes `AVAILABLE`. Payment completion or refunds do not change table occupancy. Release the table after service using `POST /api/orders/{id}/release-table/`; ordinary order edits preserve its current status.

Example occupied table error:

```json
{
  "table_ids": [
    "One or more selected tables are not available."
  ]
}
```

### Get Order

Endpoint:

`GET /api/orders/{id}/`

Response body follows the same shape as the create order response.

### Update Order

Endpoint:

`PUT /api/orders/{id}/`

`PATCH /api/orders/{id}/`

Request body example:

```json
{
  "items": [
    {
      "menu_item_id": "menu-item-uuid",
      "variant_id": "variant-uuid",
      "quantity": 2,
      "kitchen_status": "READY",
      "addons": [
        {
          "addon_id": "addon-uuid"
        }
      ]
    }
  ]
}
```

When `items` is sent on update, the order item list is replaced and totals are recalculated. To update only notes, omit `items`. Update payments using `/api/payments/{id}/`. An order with payment records cannot change branch, and updates that reduce its payable amount below completed payments return 400 and roll back. Discount, tax, service charge, delivery charge, and initial paid amount must be non-negative.

### Delete Order

Endpoint:

`DELETE /api/orders/{id}/`

Response body:

```json
{
  "success": true,
  "message": "Deleted successfully",
  "data": []
}
```

### Release Order Table

Use this endpoint after the customer finishes service and leaves the table. It changes the order's table back to `AVAILABLE` so a new dine-in order can be created for that table.

Endpoint:

`POST /api/orders/{id}/release-table/`

Request body: no body required.

Response body:

```json
{
  "success": true,
  "message": "Table released successfully",
  "data": {
    "order_id": "order-uuid",
    "table_ids": ["table-uuid-1", "table-uuid-2"],
    "table_status": "AVAILABLE"
  }
}
```

If the order has no table, the API returns `400 Bad Request`. If another open dine-in order is already using the same table, the table is not released.

### Receipts

Any user who can see the order can get its receipt, paid or not (so it also works as a pre-bill).

| Method | Endpoint | Returns |
| ------ | -------- | ------- |
| GET | `/api/orders/{id}/receipt/` | Receipt data as JSON, for the frontend to lay out. |
| GET | `/api/orders/{id}/receipt/print/` | A printable HTML page (80 mm thermal width, also fine on A4). Load it with the `Authorization` header, for example into an iframe, and call `print()`. |
| POST | `/api/orders/{id}/receipt/email/` | Emails the receipt (HTML with a plain-text copy). Business admins and active branch staff. |

`GET /api/orders/{id}/receipt/` `data`:

```json
{
  "receipt_number": "ORD-20261022-0001",
  "business": {"name": "Restaurant", "address": "...", "phone_number": "...", "email": "...", "website": null, "logo": "https://.../media/business/logos/logo.png"},
  "branch": {"name": "Main", "address": "1 Food Street", "phone_number": "..."},
  "time_zone": "Asia/Dhaka",
  "ordered_at": "2026-10-22T13:05:00+06:00",
  "printed_at": "2026-10-22T13:40:00+06:00",
  "currency": {"code": "BDT", "name": "Bangladeshi Taka", "symbol": "৳"},
  "order_type": "DINE_IN",
  "order_type_display": "Dine In",
  "tables": ["T1"],
  "guest_count": 2,
  "waiter": "Order Waiter",
  "customer": {"name": "Rina", "phone": "017...", "email": "rina@example.com"},
  "items": [
    {
      "name": "Burger - Regular",
      "quantity": 2,
      "unit_price": "110.00",
      "total_price": "220.00",
      "addons": [{"name": "Cheese", "price": "10.00"}],
      "modifiers": [{"group": "Spice", "name": "Hot", "extra_price": "0.00"}],
      "note": "Well done"
    }
  ],
  "subtotal": "220.00",
  "offer_code": null,
  "discount_amount": "5.00",
  "vat_tax_percentage": "5.00",
  "tax_amount": "2.00",
  "service_charge": "3.00",
  "delivery_charge": "0.00",
  "total": "220.00",
  "paid_amount": "200.00",
  "due_amount": "20.00",
  "payment_status": "PARTIAL",
  "payments": [{"method": "CASH", "method_display": "Cash", "amount": "200.00", "loyalty_points": null, "transaction_reference": null, "paid_at": "2026-10-22T13:39:00+06:00"}],
  "loyalty": {"points_earned": 0, "points_redeemed": 0, "points_balance": 40},
  "notes": "No onion"
}
```

- Times are in the branch's local time. Only `COMPLETED` payments are listed.
- `currency` is the business currency. The printed receipt shows the symbol on the total and due amounts.
- `loyalty` is `null` when the order has no customer, or the customer has no points and none moved on this order.
- `customer` and `vat_tax_percentage` can be `null`.

Email request (optional body):

```json
{"email": "someone@example.com"}
```

Without `email`, the receipt goes to the order customer's email; if there is none: `400` `{"email": ["This order's customer has no email. Enter an email address."]}`. If the mail server fails: `503` `{"success": false, "message": "The receipt email could not be sent. Try again later."}`.

## Loyalty Points

Customers earn points when their orders are fully paid and can spend them as a payment. Points belong to a customer (customers are per branch). Loyalty is off until a business admin enables it.

### Loyalty Settings

`GET /api/loyalty-settings/`, `PATCH /api/loyalty-settings/`, `PUT /api/loyalty-settings/`

Permission: business admins and staff can read; only business admins (and super admins, with `?business_id=`) can change. The settings are created with defaults the first time they are read.

```json
{
  "is_enabled": true,
  "earn_points": 1,
  "earn_per_amount": "100.00",
  "point_value": "1.00",
  "min_redeem_points": 0,
  "max_redeem_percent": 100
}
```

| Field | Default | Meaning |
| ----- | ------- | ------- |
| `is_enabled` | `false` | Turns earning and redeeming on or off. While off, existing balances are kept and nothing is earned or reversed. |
| `earn_points`, `earn_per_amount` | `1`, `100.00` | Earn `earn_points` for every full `earn_per_amount` paid. With the defaults, an order paid 250.00 earns 2 points. |
| `point_value` | `1.00` | Money value of one point when redeemed. |
| `min_redeem_points` | `0` | Fewest points that can be redeemed in one payment. |
| `max_redeem_percent` | `100` | Points can pay at most this percent (1–100) of an order's `payable_amount`, across all points payments on it. |

### Earning Points

- Points are added when an order with a customer becomes `PAID`. They are based on completed payments excluding `LOYALTY_POINTS` payments, so spending points does not earn points.
- If a payment is refunded, failed or deleted and the order is no longer fully paid, the earned points are reversed. When the order is paid again, they are earned again.
- Deleting an order returns points redeemed on it and reverses points earned on it.
- If the customer has already spent the points, only the points they still have are reversed.

### Redeeming Points

Pay with points through the payments API:

`POST /api/payments/`

```json
{
  "order_id": "order-uuid",
  "payment_method": "LOYALTY_POINTS",
  "loyalty_points": 40
}
```

- `amount` is calculated as `loyalty_points × point_value` (any sent `amount` is ignored), and the payment is always `COMPLETED`.
- The order must have a customer with enough points, loyalty must be enabled, and `min_redeem_points` and `max_redeem_percent` apply.
- Setting the payment to `REFUNDED` or `FAILED`, or deleting it, gives the points back. Setting it back to `COMPLETED` takes them again.
- A points payment can only change its `status` and `notes`; its amount, points and method cannot change. An order paid with points cannot change its customer until that payment is refunded.
- Points payments appear as `LOYALTY_POINTS` in the [Payments Report](#payments-report).

Example errors: `{"loyalty_points": ["The customer has only 15 points."]}`, `{"loyalty_points": ["Points can pay at most 50% (110.00) of this order."]}`, `{"payment_method": ["Loyalty points are not enabled for this business."]}`.

### Customer Points History

`GET /api/customers/{id}/loyalty-transactions/` (paginated, newest first)

```json
{
  "id": "transaction-uuid",
  "transaction_type": "REDEEM",
  "points": -40,
  "balance_after": 60,
  "order_id": "order-uuid",
  "order_number": "ORD-20261021-0001",
  "payment_id": "payment-uuid",
  "note": "Paid order ORD-20261021-0001.",
  "created_by_email": "cashier@example.com",
  "created_at": "2026-10-21T10:00:00Z"
}
```

`transaction_type` is `EARN`, `EARN_REVERSAL`, `REDEEM`, `REDEEM_RETURN` or `ADJUSTMENT`. `order_id` becomes `null` if the order is deleted; `order_number` is kept. The current balance is the customer's `loyalty_points`.

### Adjust Customer Points

`POST /api/customers/{id}/loyalty-adjustment/`

Permission: business admins and managers.

```json
{"points": 50, "note": "Birthday bonus"}
```

`points` can be positive or negative but not zero, and the balance cannot go below zero. `note` is required. Returns the new history entry with status `201`.

## Payments

Payments record collections against a restaurant order. One order can have multiple payments, including split payments using different methods. These endpoints record payments and refund status; they do not charge a card, contact a payment provider, or send money back to a customer.

All endpoints require `Authorization: Bearer <access-token>`. Business admins can manage payments for their own business; active staff can manage payments in their assigned branch. Super admins have read-only access. Other businesses' and branches' records are excluded from lists and return 404 on detail/update/delete requests. An inaccessible `order_id` on creation returns 400.

| Method | Endpoint                | Result                                                                                         |
| ------ | ----------------------- | ---------------------------------------------------------------------------------------------- |
| GET    | `/api/payments/`      | Paginated payment list (200).                                                                  |
| POST   | `/api/payments/`      | Create a payment (201).                                                                        |
| GET    | `/api/payments/{id}/` | Retrieve a payment (200).                                                                      |
| PUT    | `/api/payments/{id}/` | Replace writable payment fields (200); supply`order_id`, `amount`, and `payment_method`. |
| PATCH  | `/api/payments/{id}/` | Update selected fields (200).                                                                  |
| DELETE | `/api/payments/{id}/` | Delete the record and recalculate the order (200).                                             |

Deleting an order also deletes its related payment records. Deleting a payment removes the record rather than recording a refund; use `status: REFUNDED` to retain it.

### Payment Fields

| Field                           | Required  | Notes                                                                                                                 |
| ------------------------------- | --------- | --------------------------------------------------------------------------------------------------------------------- |
| `id`                          | Read-only | Payment UUID.                                                                                                         |
| `order_id`                    | Yes       | Order UUID; cannot be changed to another order after creation. Returned in responses too.                             |
| `order_number`, `branch_id` | Read-only | Taken from the associated order.                                                                                      |
| `amount`                      | Yes       | Positive decimal with at most 10 total digits and 2 decimal places. Minimum`0.01`. Not needed for `LOYALTY_POINTS` (calculated from the points). |
| `payment_method`              | Yes       | `CASH`, `CARD`, `MOBILE_BANKING`, `BANK_TRANSFER`, `LOYALTY_POINTS`, or `OTHER`.                            |
| `loyalty_points`              | For `LOYALTY_POINTS` | Points to redeem. See [Redeeming Points](#redeeming-points). `0` for other methods.                  |
| `status`                      | No        | `PENDING`, `COMPLETED`, `FAILED`, or `REFUNDED`. Defaults to `COMPLETED`.                                   |
| `transaction_reference`       | No        | Optional reference, up to 255 characters; defaults to an empty string. References are not unique or idempotency keys. |
| `notes`                       | No        | Optional text; defaults to an empty string.                                                                           |
| `received_by`                 | Read-only | UUID of the user who created the payment; nullable if that user is deleted.                                           |
| `created_at`, `updated_at`  | Read-only | Timestamps.                                                                                                           |

### List and Filter Payments

Example: `GET /api/payments/?order_id=order-uuid&status=COMPLETED&ordering=-created_at`

| Parameter               | Notes                                                                                                                                   |
| ----------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| `order_id`            | Filter by order UUID.                                                                                                                   |
| `branch_id`           | Filter by branch UUID within the caller's access scope.                                                                                 |
| `status`              | Filter by payment status.                                                                                                               |
| `payment_method`      | Filter by payment method.                                                                                                               |
| `search`              | Search order number, transaction reference, and notes.                                                                                  |
| `ordering`            | `amount`, `status`, `payment_method`, `created_at`, or `updated_at`; prefix with `-` for descending. Default: newest first. |
| `page`, `page_size` | Standard API pagination.                                                                                                                |

Lists use the existing paginated response format. Invalid UUID filters return 400.

### Create Payment

`POST /api/payments/`

```json
{
  "order_id": "order-uuid",
  "amount": "100.00",
  "payment_method": "CASH",
  "status": "COMPLETED",
  "transaction_reference": "POS-001",
  "notes": "First part of split payment"
}
```

Response (201; UUID and timestamp values below are illustrative):

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "payment-uuid",
    "order_id": "order-uuid",
    "order_number": "ORD-20261012-0001",
    "branch_id": "branch-uuid",
    "amount": "100.00",
    "payment_method": "CASH",
    "status": "COMPLETED",
    "transaction_reference": "POS-001",
    "notes": "First part of split payment",
    "received_by": "user-uuid",
    "created_at": "2026-10-12T10:00:00Z",
    "updated_at": "2026-10-12T10:00:00Z"
  }
}
```

Retrieve and update return the same `data` shape with `Data retrieved successfully` and `Updated successfully` respectively. Order responses include these records in their read-only `payments` array; orders without records return `payments: []`.

### Update or Refund Payment

To confirm a pending payment: `PATCH /api/payments/{id}/`

```json
{"status": "COMPLETED", "transaction_reference": "BANK-123"}
```

To record a full refund of one payment: `PATCH /api/payments/{id}/`

```json
{"status": "REFUNDED", "notes": "Payment refunded to customer"}
```

The refund status excludes that payment's entire amount from the paid total. Separate partial-refund records and payment-provider processing are not implemented. Payment fields can be corrected through PUT/PATCH; this is a mutable record API.

Delete response:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Payment Status and Order Totals

Only `COMPLETED` payments count toward `order.paid_amount`. Pending, failed, and refunded payments do not count. Order status is `PAID` when a positive completed total equals the payable amount, `PARTIAL` when it is positive but below the payable amount, and `UNPAID` when it is zero. If the completed total is zero and at least one refunded record exists, order status is `REFUNDED`. A zero-value order without completed payments remains `UNPAID`.

Creation, updates, and deletion recalculate totals within a database transaction while locking the order row. Completed totals cannot exceed the payable amount. Invalid writes are rolled back, including changes to order items and totals. Payment creation, updates (including completion or refunds), and deletion do not change table status. The table remains occupied until released after service using `POST /api/orders/{id}/release-table/`. Payment edits after a table has been released do not occupy it again.

Existing orders with a positive `paid_amount` but no payment records receive an `OTHER` opening payment on their first order update or payment creation. This preserves their previous balance. A positive initial `paid_amount` submitted when creating an order is recorded the same way. For explicit payment methods and references, create the order with zero paid amount, then create payment records.

Example overpayment error (400):

```json
{"amount": "Completed payments cannot exceed the order payable amount."}
```

Sending `paid_amount` on order update returns 400 with guidance to use the payments API. Unauthenticated requests return 401; disallowed writes return 403.

## Kitchen Management

Kitchen tickets are created automatically when an order is created. Each order gets one kitchen ticket, and every order item becomes one kitchen ticket item. Kitchen status changes are synced back to `OrderItemModel.kitchen_status`, so order details and kitchen portal show the same item state.

Permissions:

| Role                | Access                                                                              |
| ------------------- | ----------------------------------------------------------------------------------- |
| Super Admin         | Read-only.                                                                          |
| Business Admin      | Manage kitchen tickets, ticket item status, and staff assignments for own business. |
| Active branch staff | Manage kitchen records for their assigned branch.                                   |

### Kitchen Endpoint Summary

| Method     | Endpoint                                           | Result                                          |
| ---------- | -------------------------------------------------- | ----------------------------------------------- |
| GET        | `/api/kitchen-tickets/`                          | Paginated kitchen ticket queue.                 |
| GET, PATCH | `/api/kitchen-tickets/{id}/`                     | Retrieve/update ticket priority/notes.          |
| POST       | `/api/kitchen-tickets/{id}/accept/`              | Accept ticket.                                  |
| POST       | `/api/kitchen-tickets/{id}/start/`               | Mark ticket/items preparing.                    |
| POST       | `/api/kitchen-tickets/{id}/mark-ready/`          | Mark ticket/items ready.                        |
| POST       | `/api/kitchen-tickets/{id}/mark-served/`         | Mark ticket/items served.                       |
| POST       | `/api/kitchen-tickets/{id}/cancel/`              | Cancel ticket/items.                            |
| POST       | `/api/kitchen-tickets/{id}/assign-staff/`        | Assign kitchen staff to full ticket.            |
| POST       | `/api/kitchen-tickets/{id}/unassign-staff/`      | Unassign kitchen staff from full ticket.        |
| GET        | `/api/kitchen-ticket-items/`                     | Paginated kitchen item list.                    |
| GET, PATCH | `/api/kitchen-ticket-items/{id}/`                | Retrieve/update item note.                      |
| POST       | `/api/kitchen-ticket-items/{id}/start/`          | Mark item preparing.                            |
| POST       | `/api/kitchen-ticket-items/{id}/mark-ready/`     | Mark item ready.                                |
| POST       | `/api/kitchen-ticket-items/{id}/mark-served/`    | Mark item served.                               |
| POST       | `/api/kitchen-ticket-items/{id}/cancel/`         | Cancel item.                                    |
| POST       | `/api/kitchen-ticket-items/{id}/assign-staff/`   | Assign staff to one item.                       |
| POST       | `/api/kitchen-ticket-items/{id}/unassign-staff/` | Unassign staff from one item.                   |
| GET        | `/api/kitchen-dashboard/`                        | Kitchen dashboard counts and average prep time. |

Filters: `branch_id`, `status`, `priority`, `date`, `ticket_id`, `order_id`, `search`, `ordering`, `page`, and `page_size` where applicable.

### Kitchen Ticket Queue

`GET /api/kitchen-tickets/?branch_id=branch-uuid&status=NEW`

Response:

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
      "id": "ticket-uuid",
      "order_id": "order-uuid",
      "order_number": "ORD-20261014-0001",
      "business": "business-uuid",
      "branch": {"id": "branch-uuid", "name": "Main Branch"},
      "ticket_number": "KIT-20261014-0001",
      "status": "NEW",
      "priority": "NORMAL",
      "received_at": "2026-10-14T10:00:00Z",
      "accepted_at": null,
      "ready_at": null,
      "served_at": null,
      "notes": null,
      "items": [
        {
          "id": "ticket-item-uuid",
          "order_item_id": "order-item-uuid",
          "item_name": "Burger - Regular",
          "quantity": 2,
          "status": "PENDING",
          "addons": [{"id": "order-item-addon-uuid", "name": "Cheese"}],
          "modifiers": [{"id": "order-item-modifier-uuid", "group_name": "Spice", "name": "Hot"}],
          "started_at": null,
          "ready_at": null,
          "served_at": null,
          "note": null,
          "assignments": [],
          "status_logs": []
        }
      ],
      "assignments": []
    }
  ]
}
```

### Ticket Status Actions

Ticket status values: `NEW`, `ACCEPTED`, `IN_PROGRESS`, `READY`, `SERVED`, `CANCELLED`.

Example:

`POST /api/kitchen-tickets/{id}/start/`

Request:

```json
{
  "note": "Kitchen started preparing this ticket"
}
```

Response:

```json
{
  "success": true,
  "message": "Kitchen ticket updated successfully",
  "data": {
    "id": "ticket-uuid",
    "ticket_number": "KIT-20261014-0001",
    "status": "IN_PROGRESS",
    "items": [
      {
        "id": "ticket-item-uuid",
        "item_name": "Burger - Regular",
        "status": "PREPARING"
      }
    ]
  }
}
```

### Assign Kitchen Staff To Ticket

`POST /api/kitchen-tickets/{id}/assign-staff/`

Request:

```json
{
  "staff_id": "staff-uuid",
  "note": "Lead cook"
}
```

Unassign uses the same request body at:

`POST /api/kitchen-ticket-items/{id}/unassign-staff/`

Only active `KITCHEN` or `MANAGER` staff from the same branch can be assigned.


Response includes the ticket with active `assignments`. Each assignment stores `staff`, `assigned_by_id`, `assigned_at`, `unassigned_at`, `is_active`, and `note`.

### Kitchen Ticket Item Actions

Item status values: `PENDING`, `PREPARING`, `READY`, `SERVED`, `CANCELLED`.

`PATCH /api/kitchen-ticket-items/{id}/`

Request:

```json
{
  "note": "No onion"
}
```

`POST /api/kitchen-ticket-items/{id}/mark-ready/`

Request:

```json
{
  "note": "Ready for pickup"
}
```

Response:

```json
{
  "success": true,
  "message": "Kitchen item updated successfully",
  "data": {
    "id": "ticket-item-uuid",
    "order_item_id": "order-item-uuid",
    "item_name": "Burger - Regular",
    "quantity": 2,
    "status": "READY",
    "started_at": "2026-10-14T10:05:00Z",
    "ready_at": "2026-10-14T10:12:00Z",
    "served_at": null,
    "note": "No onion",
    "assignments": [
      {
        "id": "assignment-uuid",
        "staff": {"id": "staff-uuid", "full_name": "Cook"},
        "assigned_by_id": "user-uuid",
        "assigned_at": "2026-10-14T10:01:00Z",
        "started_at": "2026-10-14T10:05:00Z",
        "completed_at": "2026-10-14T10:12:00Z",
        "is_active": true,
        "note": "Prepare burger"
      }
    ],
    "status_logs": [
      {
        "id": "log-uuid",
        "previous_status": "PREPARING",
        "new_status": "READY",
        "changed_by_id": "user-uuid",
        "changed_by_email": "cook@example.com",
        "note": "Ready for pickup",
        "created_at": "2026-10-14T10:12:00Z"
      }
    ]
  }
}
```

### Kitchen Dashboard

`GET /api/kitchen-dashboard/?branch_id=branch-uuid`

Response:

```json
{
  "success": true,
  "message": "Kitchen dashboard retrieved successfully",
  "data": {
    "new_tickets": 1,
    "accepted_tickets": 0,
    "in_progress_tickets": 0,
    "ready_tickets": 0,
    "served_tickets": 0,
    "cancelled_tickets": 0,
    "delayed_tickets": 0,
    "average_prep_seconds": 0,
    "tickets_by_priority": [
      {"priority": "NORMAL", "count": 1}
    ]
  }
}
```

## Reports & Dashboard

Read-only reports for owners and managers. All endpoints use `GET`, need `Authorization: Bearer <access_token>`, and return the usual `{"success", "message", "data"}` wrapper. The examples below show the `data` object.

Every report's `data` also has `"currency": {"code": "BDT", "name": "Bangladeshi Taka", "symbol": "৳"}`, the business currency of the amounts (`null` when the user has no branches).

### Endpoint Summary

| Endpoint | Who can use it | Shows |
| -------- | -------------- | ----- |
| `/api/reports/dashboard/` | Business admin, manager | Today's snapshot for the owner. |
| `/api/reports/sales/` | Business admin, manager | Sales totals, a chart series, and splits by order type, payment status and branch. |
| `/api/reports/payments/` | Business admin, manager | Money by payment method and payment status. |
| `/api/reports/top-items/` | Business admin, manager | Best-selling items. |
| `/api/reports/inventory/` | Business admin, manager, inventory manager, warehouse incharge | Stock value, low stock, stock movements and wastage. |
| `/api/reports/purchases/` | Business admin, manager, inventory manager, warehouse incharge | Purchase totals by supplier and status. |

### Common Query Parameters

| Name | Notes |
| ---- | ----- |
| `branch_id` | Optional. Limit the report to one branch. |
| `business_id` | Super admins only, and required for them (or `branch_id`). |
| `date_from`, `date_to` | Optional, `YYYY-MM-DD`, both or neither, at most 366 days. Default: the last 30 days up to today. The dashboard always uses today. |
| `group_by` | Sales only: `day` (default), `week` or `month`. |
| `limit` | Top items, wastage and suppliers: 1–50, default 10. |
| `sort` | Top items only: `quantity` (default) or `revenue`. |

Scope and rules:

- Business admins see all branches of their business. Managers and other staff roles see only their own branch; asking for another `branch_id` returns `400`. Roles not listed above get `403`.
- Dates are local to each branch: "today" and `date_from`/`date_to` follow each branch's `effective_time_zone` (see [Time Zones](#time-zones)).
- Money values are strings with 2 decimals, quantities with 3 decimals. Amounts from branches with different currencies are added together as they are.
- Orders count by `created_at`, payments by their own `created_at`, purchases by `purchase_date`. Cancelled purchase orders and cancelled order items (in top items) are left out.

### Dashboard

`GET /api/reports/dashboard/?branch_id=branch-uuid`

```json
{
  "date_from": "2026-10-21",
  "date_to": "2026-10-21",
  "branches": [{"id": "branch-uuid", "name": "Main", "time_zone": "Asia/Dhaka"}],
  "sales_today": {
    "orders": 3, "gross_sales": "350.00", "discount": "20.00", "tax": "9.00", "service_charge": "0.00",
    "delivery_charge": "0.00", "net_sales": "339.00", "paid": "239.00", "outstanding": "100.00",
    "average_order_value": "113.00", "collected": "239.00"
  },
  "sales_yesterday": {"orders": 1, "net_sales": "80.00"},
  "open_orders": {"count": 3, "due": "220.00"},
  "tables": {"total": 3, "occupied": 1, "reserved": 1, "available": 1},
  "reservations_today": {"total": 1, "upcoming": 1, "seated": 0, "no_show": 0},
  "kitchen": {"new": 2, "accepted": 0, "in_progress": 1, "ready": 0},
  "low_stock_count": 1,
  "top_items_today": [{"item_name": "Tea", "menu_item_id": "menu-item-uuid", "combo_id": null, "quantity": 5, "revenue": "100.00", "orders": 1}]
}
```

- `sales_today.collected`: completed payments received today, for any order. `paid`: what today's orders have paid so far.
- `open_orders`: all `UNPAID`/`PARTIAL` orders of any date and what they still owe.
- `tables.reserved`: tables held by a reservation right now (see [Table Status and the Hold Window](#table-status-and-the-hold-window)).
- `kitchen`: tickets still in progress, by status.

### Sales Report

`GET /api/reports/sales/?date_from=2026-10-01&date_to=2026-10-21&group_by=day`

```json
{
  "date_from": "2026-10-01",
  "date_to": "2026-10-21",
  "summary": {
    "orders": 4, "gross_sales": "430.00", "discount": "20.00", "tax": "9.00", "service_charge": "0.00",
    "delivery_charge": "0.00", "net_sales": "419.00", "paid": "239.00", "outstanding": "180.00",
    "average_order_value": "104.75"
  },
  "series": [
    {"period": "2026-10-20", "orders": 1, "net_sales": "80.00"},
    {"period": "2026-10-21", "orders": 3, "net_sales": "339.00"}
  ],
  "by_order_type": [{"order_type": "DINE_IN", "orders": 3, "net_sales": "319.00"}],
  "by_payment_status": [{"payment_status": "PAID", "orders": 2}],
  "by_branch": [{"branch_id": "branch-uuid", "branch_name": "Main", "orders": 3, "net_sales": "369.00"}]
}
```

`gross_sales` is the sum of `subtotal`. `net_sales` is the sum of `payable_amount` (`subtotal - discount + tax + service charge + delivery charge`). `outstanding` is what `UNPAID`/`PARTIAL` orders still owe. `series` only lists periods that have orders; `period` is the first day of the day, week or month.

### Payments Report

`GET /api/reports/payments/`

```json
{
  "date_from": "2026-09-22",
  "date_to": "2026-10-21",
  "totals": {"payments": 4, "completed": "239.00", "pending": "30.00", "refunded": "10.00", "failed": "0.00"},
  "by_method": [
    {"payment_method": "CARD", "count": 2, "completed": "50.00", "pending": "30.00", "refunded": "0.00", "failed": "0.00"},
    {"payment_method": "CASH", "count": 1, "completed": "189.00", "pending": "0.00", "refunded": "0.00", "failed": "0.00"}
  ]
}
```

### Top Items

`GET /api/reports/top-items/?sort=revenue&limit=5`

```json
{
  "date_from": "2026-09-22",
  "date_to": "2026-10-21",
  "items": [
    {"item_name": "Burger - Regular", "menu_item_id": "menu-item-uuid", "combo_id": null, "quantity": 3, "revenue": "250.00", "orders": 2}
  ]
}
```

Items are grouped by the name saved on the order line, so each variant (for example `Burger - Regular` and `Burger - Large`) is listed separately. `revenue` includes addons and modifiers.

### Inventory Report

`GET /api/reports/inventory/?branch_id=branch-uuid`

```json
{
  "date_from": "2026-09-22",
  "date_to": "2026-10-21",
  "stock_value": "56.00",
  "by_warehouse": [{"warehouse_id": "warehouse-uuid", "warehouse_name": "Store", "branch_id": "branch-uuid", "branch_name": "Main", "items": 2, "stock_value": "56.00"}],
  "low_stock": [{"ingredient_id": "ingredient-uuid", "ingredient_name": "Bun", "unit": "pc", "warehouse_id": "warehouse-uuid", "warehouse_name": "Store", "branch_name": "Main", "quantity": "3.000", "reorder_level": "5.000"}],
  "movements": [{"movement_type": "PURCHASE", "count": 1, "value": "20.00"}, {"movement_type": "WASTAGE", "count": 1, "value": "-10.00"}],
  "top_wastage": [{"ingredient_id": "ingredient-uuid", "ingredient_name": "Patty", "unit": "pc", "quantity": "2.000", "value": "10.00"}]
}
```

- `stock_value`, `by_warehouse` and `low_stock` are current values, not limited by the dates. Stock value is `quantity × avg_cost`. Low stock means `quantity <= reorder_level` for ingredients with a reorder level above zero.
- `movements` and `top_wastage` cover the date range. Stock leaving a warehouse (`SALE`, `WASTAGE`, `CONSUMPTION`, `TRANSFER_OUT`) has a negative value; incoming stock is positive.

### Purchases Report

`GET /api/reports/purchases/`

```json
{
  "date_from": "2026-09-22",
  "date_to": "2026-10-21",
  "summary": {"purchase_orders": 1, "total": "100.00", "paid": "40.00", "due": "60.00"},
  "by_supplier": [{"supplier_id": "supplier-uuid", "supplier_name": "Fresh Farm", "purchase_orders": 1, "total": "100.00", "paid": "40.00", "due": "60.00"}],
  "by_status": [{"status": "ORDERED", "purchase_orders": 1, "total": "100.00"}]
}
```

`total` is the purchase payable amount (`subtotal - discount + tax + shipping`).

## Real-Time Updates

POS, kitchen display and floor-plan screens can listen for changes instead of polling.

Connect:

```
wss://stokogenrestuapi.mrshakil.com/ws/updates/?token=<access_token>
wss://stokogenrestuapi.mrshakil.com/ws/updates/?token=<access_token>&branch_id=<branch-uuid>
```

Browsers cannot send headers on a WebSocket, so the access token goes in the query string. The same rules as the REST API apply: an expired token, a token issued before a password change, an inactive user or a user who must still change their temporary password is refused. A business with an expired subscription can still listen.

| User | Receives |
| ---- | -------- |
| Business Admin | Every branch of their business, or only `branch_id`. |
| Active staff with a branch | Their own branch. |
| Super Admin | Must pass `branch_id`. |

Close codes: `4401` not signed in or bad token, `4403` no access to the branch (or a bad `branch_id`). Before the connection is accepted, the server answers the upgrade request with HTTP `403`.

After connecting the server sends:

```json
{"type": "connected", "branch_ids": ["branch-uuid"]}
```

Events say what changed; fetch the details over REST:

```json
{"type": "order.updated", "branch_id": "branch-uuid", "id": "order-uuid", "sent_at": "2026-10-22T07:40:00.123456+00:00",
 "order_number": "ORD-20261022-0001", "order_type": "DINE_IN", "payment_status": "PAID"}
```

| `type` | When | Extra fields |
| ------ | ---- | ------------ |
| `order.created`, `order.updated` | An order is created or changed, including a payment added, refunded or deleted. | `order_number`, `order_type`, `payment_status` |
| `order.deleted` | An order is deleted. | `order_number` |
| `kitchen_ticket.created`, `kitchen_ticket.updated` | A kitchen ticket is created, or it or one of its items changes status. | `ticket_number`, `order_id`, `status`, `priority` |
| `kitchen_ticket.deleted` | A ticket is deleted. | `ticket_number` |
| `reservation.created`, `reservation.updated`, `reservation.deleted` | A reservation changes (tables shown as `RESERVED` may change too). | `status`, `reservation_date`, `reservation_time` (not on delete) |

- Events are sent only after the change is saved. One request sends at most one event per record (for example, creating an order sends one `order.created`, not one per internal save).
- Send `{"type": "ping"}` to get `{"type": "pong"}` (keep-alive).
- Delivery is best effort: after reconnecting, refetch the screen's data, because events sent while disconnected are not replayed.

### Server Setup

- Run the app with an ASGI server, for example `daphne -b 0.0.0.0 -p 8000 stokogen_restaurant_backend.asgi:application`. Plain `gunicorn` with the WSGI app keeps serving HTTP but has no WebSocket. In development `python manage.py runserver` serves both.
- Set `REDIS_URL` (for example `redis://localhost:6379/0`) in production. Without it the in-memory channel layer is used, which only works when everything runs in one process.
- The reverse proxy must pass WebSocket upgrades for `/ws/` (nginx: `proxy_http_version 1.1; proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade";`).

## OpenAPI Spec

| Endpoint | What |
| -------- | ---- |
| `GET /api/schema/` | OpenAPI 3 spec (YAML; add `?format=json` for JSON). |
| `GET /api/docs/` | Swagger UI. Click **Authorize** and paste an access token to try endpoints. |
| `GET /api/redoc/` | ReDoc reference. |

The spec is generated from the code, so new endpoints and fields appear automatically. It describes paths, parameters, request bodies and serializers. Business rules, the `{"success", "message", "data"}` wrapper and error examples are in this document.

They are public when `DEBUG=True`. In production set `API_DOCS_PUBLIC=True` to serve them; otherwise these URLs return `404`. To save the spec as a file: `python manage.py spectacular --file openapi.yaml`.

## Tested Coverage

The API test files cover:

| Area                   | Tested endpoints                                                                                                                                                                                                              |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Authentication         | Super admin registration, business admin registration, login, token refresh, current user, logout blacklisting, email OTP change password and forgot password (verify, wrong-attempt lock, expiry, single-use and per-flow tokens, password validation, session sign-out), temporary password enforcement, OTP rate limit. |
| Plans                  | List, types, create, retrieve, update, delete.                                                                                                                                                                                |
| Plan limits            | List, types, create, retrieve, update, delete.                                                                                                                                                                                |
| Coupons                | List, create, retrieve, update, validate, delete.                                                                                                                                                                             |
| Businesses             | List, retrieve, change subscription.                                                                                                                                                                                          |
| Subscriptions          | List, retrieve, current, billing history.                                                                                                                                                                                     |
| Branches               | List, create, retrieve, business ownership visibility, super admin write denial.                                                                                                                                              |
| Time Zones             | Time zone list, business time zone at registration (valid, invalid, default UTC), branch override and `effective_time_zone`, reservations and the past-time check in each branch's local time, order number date in the branch's local date. |
| Tables                 | List, create, retrieve, own-branch validation, super admin write denial.                                                                                                                                                      |
| Warehouses             | List, create, retrieve, update, delete, filters, permissions, incharge validation, default warehouse constraint.                                                                                                              |
| Staff                  | List, create, retrieve, update, delete, permissions, branch scope, duplicate email, plan limits, emailed temporary password (not `12345678`), resend login details. |
| Shifts and attendance  | Shift create/update/list/delete permissions and scope, overnight shifts in branch time, overlap and break checks, bulk create all-or-nothing, clock-in linked to the current shift with lateness, double clock-in/out errors, current status, manual entry with required note, overlap/future checks, corrections, staff read-only own records, summary (absent, late, left early, worked minutes). |
| Receipts               | Receipt data in branch local time with items, addons, totals, payments and due amount; printable HTML; email to the customer or another address; missing email error; branch and business scope. |
| Real-time updates      | WebSocket token authentication (missing, invalid, must-change-password), branch access per role, order and kitchen events reaching only the branch, one event per record per request, payment updates, ping, events only after commit and none after rollback. |
| OpenAPI spec           | Schema generates with no errors and passes OpenAPI validation; JWT security scheme; UUID path ids. |
| Order Management       | Customer CRUD, reservation CRUD, order CRUD, branch scope, staff scope, multiple tables, order number sequencing, item/addon/modifier pricing, modifier group min/max/required/default rules, payment status, occupied table blocking, table release endpoint, table status sync, branch VAT calculation, offer discounts (code/id, caps, item/category restriction, minimum amount, invalid offers), recalculation on update, reservation overlap blocking, past/opening-hours checks, hold-window table status, seating a reservation, occupied tables kept on cancel, no-show, and table availability. |
| Payments               | CRUD, nested order payments, pending/completed/refunded totals, overpayment rollback, legacy balances, immutable order links, branch/staff scope, super admin write denial, authentication, filtering, and table occupancy.   |
| Kitchen Management     | Auto kitchen ticket creation from orders, ticket queue, ticket/item status actions, staff assignment tracking, status logs, dashboard counts (read-only), and super admin write denial.                                                   |
| Inventory & Purchasing | Unit, supplier, category, ingredient creation, purchase order totals, GRN stock receiving, consumption, wastage, completed branch transfer, insufficient stock rejection, super admin write denial, recipe CRUD/validation, order stock deduction/return (variants, combos, edits, kitchen cancel, delete), stock adjustments (add/remove/count, costing, permissions, immutable), stock movement history and date filters, low-stock list/filter, low-stock email alert once per drop, blocked edits/deletes of GRN, consumption, wastage and completed transfers, supplier payments against orders and on account (due/owed limits, permissions, branch scope, void), purchase order paid_amount and protection rules, supplier balance recalculation, and supplier statement with running balance. |
| Menu Management        | Category, item, variant, addon, modifier, combo, offer creation and ownership validation.                                                                                                                                     |
| Plan limits            | Product, supplier, monthly sales and monthly purchase order limits (blocked at the limit, monthly reset, deleted products freed, no plan = unlimited), plan usage endpoint and its permissions. |
| Subscription expiry    | Active and grace access, read-only `402` when expired, suspended or deactivated, account endpoints and super admins unaffected, status on login and `/me`, early renewal keeps remaining days, plan change ends the old subscription, business status filter, reminder emails command. |
| Free trial             | Super admin grants a trial (plan, days, default and maximum, zero price, granted_by, owner email), others denied, no grace after it ends (read-only and `expired` filter), blocked during an active paid subscription, conversion to paid, re-granting replaces the trial, trial reminder emails. |
| Currency               | Currency list, `USD` default, update and registration (case-insensitive, invalid code), `currency_symbol`, currency on receipts (data and printed total) and reports. |
| Old default password   | Login with `12345678` forces a password change; `flag_default_passwords` lists and flags only those accounts. |
| Business profile       | Business admin edits own business (`/me` and by id, PATCH and PUT), uniqueness and time zone validation, staff read-only, other business hidden, super admin suspend and reactivate, logo upload, replace, size limit, invalid image and removal. |
| Loyalty points         | Settings access and validation, earning when fully paid, reversal on refund, nothing while disabled, redeeming as a payment (amount from points, minimum, maximum percent, balance), refund/re-complete/delete of points payments, no earning on points, locked customer, order delete returns points, manual adjustments and history. |
| Menu availability      | Ordering blocked for unavailable, inactive or deleted items, variants, addons, modifiers and categories, time windows, combo dates and components; edits keep existing lines; nested lists hide deleted records; names and SKUs reusable after delete and SKUs unique per business; offer codes per business; trash and restore with conflict checks; staff menu read access. |
| Reports                | Dashboard (today vs yesterday, collected, open orders, tables, reservations, low stock, top items), sales totals and day/month series, payments by method/status, top items by quantity/revenue without cancelled lines, inventory value/low stock/movements/wastage, purchases without cancelled orders, role and branch scope, date validation. |
| Permissions            | Business admin is denied super-admin plan writes; super admin is denied branch/table writes.                                                                                                                                  |
