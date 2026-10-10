# Stokogen Restaurant Backend API Documentation

Base URL: `/api/`

Authentication uses JWT bearer tokens from `djangorestframework-simplejwt`.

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
| Staff roles    | `MANAGER`, `CASHIER`, `WAITER`, `KITCHEN`, `INVENTORY_MANAGER` | Defined in the user model; no registration endpoints are currently exposed in this app.                   |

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
    "employee_id": null,
    "branch_id": null,
    "employee_role": null
  },
  "tokens": {
    "refresh": "jwt-refresh-token",
    "access": "jwt-access-token"
  }
}
```

Validation:

| Status  | Reason                                                                                                   |
| ------- | -------------------------------------------------------------------------------------------------------- |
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
    "username": "superadmin",
    "email": "superadmin@example.com",
    "role": "SUPER_ADMIN",
    "business_id": null,
    "employee_id": null,
    "branch_id": null,
    "employee_role": null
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
    "employee_id": null,
    "branch_id": null,
    "employee_role": null
  }
}
```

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
      "code": "employees",
      "limit_value": 25
    }
  ]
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

Available limit codes:

| Code                | Label           |
| ------------------- | --------------- |
| `products`        | Products        |
| `branches`        | Branches        |
| `employees`       | Employees       |
| `customers`       | Customers       |
| `suppliers`       | Suppliers       |
| `purchase_orders` | Purchase Orders |
| `sales`           | Sales           |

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
  "code": "employees",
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
The new business admin password is set automatically to `12345678`.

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
  "plan_id": "plan-uuid",
  "coupon_code": "SAVE10"
}
```

Notes:

| Field                              | Required | Notes                                                                                  |
| ---------------------------------- | -------- | -------------------------------------------------------------------------------------- |
| `email`                          | Yes      | User email; must be unique. This value is also saved as `username`.                    |
| `business_name`                  | Yes      | Must be unique.                                                                        |
| `contact_person`                 | Yes      | Main contact person for the business.                                                  |
| `business_address`               | Yes      | Business address.                                                                      |
| `business_phone_number`          | Yes      | Must be unique.                                                                        |
| `business_email`                 | Yes      | Business email; must be unique.                                                        |
| `business_website`               | No       | URL or blank/null.                                                                     |
| `plan_id`                        | No       | If present, creates the first subscription.                                            |
| `coupon_code`                    | No       | Requires `plan_id`; coupon must be active, valid for the plan, and under usage limit. |

Success: `201 Created`

```json
{
  "message": "Business admin registered successfully.",
  "user": {
    "id": "uuid",
    "username": "owner@example.com",
    "email": "owner@example.com",
    "role": "BUSINESS_ADMIN",
    "business_id": "business-uuid",
    "employee_id": null,
    "branch_id": null,
    "employee_role": null
  },
  "business": {
    "id": "business-uuid",
    "name": "Demo Restaurant",
    "contact_person": "Business Owner",
    "address": "42 Food Street",
    "phone_number": "01700000001",
    "email": "restaurant@example.com",
    "website": "https://restaurant.example.com",
    "is_active": true
  },
  "subscription": {
    "id": "subscription-uuid",
    "original_price": "29.99",
    "discount_amount": "3.00",
    "final_price": "26.99",
    "start_date": "2026-10-10T00:00:00Z",
    "end_date": "2026-11-09T00:00:00Z",
    "is_active": true
  },
  "tokens": {
    "refresh": "jwt-refresh-token",
    "access": "jwt-access-token"
  }
}
```

Validation:

| Status  | Reason                                                                                                            |
| ------- | ----------------------------------------------------------------------------------------------------------------- |
| `400` | Duplicate user/business data, invalid plan, invalid coupon, or coupon used without `plan_id`. |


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

### Get Business

`GET /api/businesses/{id}/`

Permission: Authenticated

The same ownership filtering from list applies. A business admin cannot retrieve another owner’s business.

### Change Business Subscription

`POST /api/businesses/{id}/change-subscription/`

Permission: Super Admin

Creates a new subscription for the business owner, deactivates previous active subscriptions, updates the business plan/subscription, and increments coupon usage when a coupon is applied.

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

## Subscriptions

Subscription object:

```json
{
  "id": "subscription-uuid",
  "user": {},
  "plan": {},
  "coupon": null,
  "original_price": "29.99",
  "discount_amount": "0.00",
  "final_price": "29.99",
  "start_date": "2026-10-10T00:00:00Z",
  "end_date": "2026-11-09T00:00:00Z",
  "is_active": true
}
```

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
      "business_id": "business-uuid",
      "business_name": "Demo Restaurant",
      "owner": {},
      "current_plan": {},
      "billing_history": []
    }
  ]
}
```

## Permissions Summary

| Endpoint                                                                 | Public | Authenticated                 | Super Admin |
| ------------------------------------------------------------------------ | ------ | ----------------------------- | ----------- |
| `POST /api/auth/register/super-admin/`                                 | Yes    | No                            | No          |
| `POST /api/auth/register/business-admin/`                              | Yes    | No                            | No          |
| `POST /api/auth/login/`                                                | Yes    | No                            | No          |
| `POST /api/auth/token/refresh/`                                        | Yes    | No                            | No          |
| `GET /api/auth/me/`                                                    | No     | Yes                           | No          |
| `GET /api/plans/`, `GET /api/plans/{id}/`, `GET /api/plans/types/` | No     | Yes                           | No          |
| Plan writes                                                              | No     | Yes                           | Yes         |
| Plan limit endpoints                                                     | No     | Yes                           | Yes         |
| Coupon endpoints                                                         | No     | Yes                           | Yes         |
| `GET /api/businesses/`, `GET /api/businesses/{id}/`                  | No     | Yes                           | No          |
| `POST /api/businesses/{id}/change-subscription/`                       | No     | Yes                           | Yes         |
| Subscription list/detail/current                                         | No     | Yes                           | No          |
| Billing history                                                          | No     | Super Admin or Business Admin | No          |

## Tested Coverage

The API suite in `users_auth/tests.py` covers:

| Area           | Tested endpoints                                                                           |
| -------------- | ------------------------------------------------------------------------------------------ |
| Authentication | Super admin registration, business admin registration, login, token refresh, current user. |
| Plans          | List, types, create, retrieve, update, delete.                                             |
| Plan limits    | List, types, create, retrieve, update, delete.                                             |
| Coupons        | List, create, retrieve, update, validate, delete.                                          |
| Businesses     | List, retrieve, change subscription.                                                       |
| Subscriptions  | List, retrieve, current, billing history.                                                  |
| Permissions    | Business admin is denied super-admin plan writes.                                          |

Test command used locally:

```powershell
$env:DEBUG='True'; ..\venv\Scripts\python.exe manage.py test
```

Latest result:

```text
Ran 7 tests in 10.753s
OK
```
