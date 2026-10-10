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
  }
}
```

Registration endpoints do not issue JWT tokens. Use `POST /api/auth/login/` after registration to get access and refresh tokens.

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
    "subscription": {
      "id": "subscription-uuid",
      "original_price": "29.99",
      "discount_amount": "3.00",
      "final_price": "26.99",
      "start_date": "2026-10-10T00:00:00Z",
      "end_date": "2026-11-09T00:00:00Z",
      "is_active": true
    },
    "is_active": true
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

## Branches

Branch endpoints are available at `/api/branches/`.

Super admins can list and retrieve branches, but cannot create, update, or delete them. Business admins can create, update, and delete branches only for their own business. The `business` is assigned automatically from the authenticated business admin.

Branch object:

```json
{
  "id": "branch-uuid",
  "name": "Main Branch",
  "business": {},
  "business_id": "business-uuid",
  "address": "42 Food Street",
  "phone_number": "01700000001",
  "branch_manager": null,
  "opening_time": "09:00:00",
  "closing_time": "22:00:00",
  "vat_tax_percentage": "5.00",
  "map_url": "https://maps.example.com/main",
  "status": "active",
  "created_at": "2026-10-10T00:00:00Z",
  "updated_at": "2026-10-10T00:00:00Z"
}
```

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
  "branch_manager":"branch-manager-id",
  "address": "42 Food Street",
  "phone_number": "01700000001",
  "opening_time": "09:00:00",
  "closing_time": "22:00:00",
  "vat_tax_percentage": "5.00",
  "map_url": "https://maps.example.com/main",
  "status": "active"
}
```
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

| User role | Result |
| --- | --- |
| Super Admin | All tables, newest first. |
| Business Admin | Only tables in the authenticated user's business. |

Query parameters:

| Name | Notes |
| --- | --- |
| `branch_id` | Optional branch UUID filter. |
| `search` | Searches table number, branch name, and business name. |
| `ordering` | One of `table_number`, `capacity`, `status`, `created_at`, `updated_at`; prefix with `-` for descending. |
| `page`, `page_size` | Pagination. |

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
| `status` | No | `AVAILABLE`, `OCCUPIED`, or `RESERVED`; defaults to `AVAILABLE`. |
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
| Branches       | List, create, retrieve, business ownership visibility, super admin write denial.           |
| Tables         | List, create, retrieve, own-branch validation, super admin write denial.                   |
| Permissions    | Business admin is denied super-admin plan writes; super admin is denied branch/table writes. |

Test command used locally:

```powershell
$env:DEBUG='True'; ..\venv\Scripts\python.exe manage.py test
```

Latest result:

```text
Ran 11 tests
OK
```
