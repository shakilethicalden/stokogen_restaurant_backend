# StokoGen Mobile App: API Reference

This document is for the developers building the StokoGen mobile app (Android / iOS). It has everything needed to talk to the backend:

- **Part 1: Mobile integration.** Servers, headers, response format, login and token handling, app start-up, read-only mode, live updates over WebSocket, data formats, and an index of every endpoint grouped by app module.
- **Part 2: Endpoint reference.** Every endpoint with who may call it, its fields, and a request and response sample. All samples were recorded from the real API, so field names and shapes match what the server returns (IDs and timestamps differ on every server).

What the app should do, role by role, is in the companion file **[MOBILE_APP_FEATURES.md](MOBILE_APP_FEATURES.md)**.

```
Base URL:  https://stokogenrestuapi.mrshakil.com
REST:      https://stokogenrestuapi.mrshakil.com/api/…
WebSocket: wss://stokogenrestuapi.mrshakil.com/ws/updates/
```

## Contents

**Part 1: Mobile integration**

- [1.1 Servers and tools](#11-servers-and-tools)
- [1.2 Request headers](#12-request-headers)
- [1.3 Response envelope and pagination](#13-response-envelope-and-pagination)
- [1.4 Handling errors in the app](#14-handling-errors-in-the-app)
- [1.5 Session handling: login, tokens, logout](#15-session-handling-login-tokens-logout)
- [1.6 App start-up sequence](#16-app-start-up-sequence)
- [1.7 Read-only mode (subscription)](#17-read-only-mode-subscription)
- [1.8 Super Admin specifics](#18-super-admin-specifics)
- [1.9 WebSocket in a mobile app](#19-websocket-in-a-mobile-app)
- [1.10 Data formats and enums](#110-data-formats-and-enums)
- [1.11 Printing, files and sharing](#111-printing-files-and-sharing)
- [1.12 Endpoint index by app module](#112-endpoint-index-by-app-module)
- [1.13 Backend gaps to plan around](#113-backend-gaps-to-plan-around)

**Part 2: Endpoint reference**

- [Conventions](#conventions)
- [Common Objects](#common-objects)
- [Authentication](#authentication)
- [Reference Data](#reference-data)
- [Plans](#plans)
- [Coupons](#coupons)
- [Businesses](#businesses)
- [Subscriptions](#subscriptions)
- [Super Admin Dashboard](#super-admin-dashboard)
- [Invoices and Payments](#invoices-and-payments)
- [Business Billing](#business-billing)
- [Platform Administration](#platform-administration)
- [Announcements](#announcements)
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

---

# Part 1: Mobile integration

## 1.1 Servers and tools

| Item | Value |
|---|---|
| Production base URL | `https://stokogenrestuapi.mrshakil.com` |
| Swagger UI | `/api/docs/` (click **Authorize**, paste an access token, try endpoints) |
| OpenAPI 3 spec | `/api/schema/` (YAML; `?format=json` for JSON) |

Swagger and the spec are served only when the server has `API_DOCS_PUBLIC=True`; ask the backend team to turn it on for a staging server.

**Generate the API client from the OpenAPI spec** (`openapi-generator` for Dart/Flutter, Kotlin or Swift; `openapi-typescript` for React Native). The models then always match the server. Business rules (what is allowed when) are not in the spec: they are in this document.

Ask the backend team for one test login per role (including a Super Admin) on a staging server.

## 1.2 Request headers

```http
Authorization: Bearer <access_token>
Content-Type: application/json
X-Timezone: Asia/Dhaka
```

- `Authorization` on every request except login, token refresh, forgot password, business sign-up and the public invoice.
- `X-Timezone` = the device's IANA time zone (Flutter `flutter_timezone`; Android `TimeZone.getDefault().id`; iOS `TimeZone.current.identifier`; React Native `Intl.DateTimeFormat().resolvedOptions().timeZone`). The server uses it to set the time zone of new businesses and branches. Always send it.
- File uploads (business logo, menu item image) use `multipart/form-data` instead of JSON.

## 1.3 Response envelope and pagination

Most endpoints wrap the result:

```json
{"success": true, "message": "Created successfully", "data": {}}
```

Lists are paginated:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 25,
  "total_pages": 3,
  "current_page": 1,
  "next": "https://…/api/orders/?page=2",
  "previous": null,
  "data": []
}
```

- Query parameters: `page` (default 1), `page_size` (default 10, **max 100**); most lists also take `search` and `ordering` (field name, `-` prefix for descending) plus the filters listed for each endpoint.
- Infinite scroll: load the next page while `next` is not `null`.
- Pickers that need everything (menu, tables, categories): `page_size=100` and follow `next` until `null`.

**Not wrapped** (read the body directly): every `/api/auth/…` endpoint, `/api/plans/types/` and `/api/plan-limits/types/`. Also not JSON: `…/print/` endpoints (HTML) and `/api/admin/revenue/export/` (CSV).

## 1.4 Handling errors in the app

| Status | Meaning | What the app should do |
|---|---|---|
| `400` | Validation failed: `{"field": ["message"]}`, `{"non_field_errors": ["…"]}` or `{"detail": "…"}` | Show the message by the field, or as a snackbar. Messages are written for end users. |
| `401` | Token missing, invalid or expired | Refresh the token once and repeat the request; if the refresh fails, log out. |
| `402` | Subscription expired or business suspended: writes blocked | Switch to read-only mode ([1.7](#17-read-only-mode-subscription)) and re-fetch `/api/auth/me/`. |
| `403` | Role not allowed, or temporary password not changed | If `detail` mentions the temporary password, open the change-password screen; otherwise hide the feature for this role. |
| `404` | Not found, or belongs to another business / branch | Show "Not found", refresh the list. |
| `405` | Method not allowed | A bug in the app: the endpoint does not support this method. |
| `429` | Too many OTP requests | Show the message (it says how long to wait). |
| `5xx` / timeout | Server or network | Offer retry. **Never auto-retry a `POST`** (no idempotency, see [1.13](#113-backend-gaps-to-plan-around)). |

Turn any error body into one string:

```text
if body.detail             -> body.detail
elif body.non_field_errors -> join(body.non_field_errors)
else                       -> for each key: first message of body[key]
```

Plan limits come back as `400` with the limit code as the key, e.g. `{"sales": ["Monthly sales limit reached for the current plan."]}`.

## 1.5 Session handling: login, tokens, logout

**Access token: 4 hours. Refresh token: 7 days. Refresh tokens rotate:** every refresh returns a new pair and the old refresh token stops working.

1. **Login:** `POST /api/auth/login/` → `user` + `tokens` ([sample](#login)).
2. **Store** both tokens in secure storage (Android Keystore / EncryptedSharedPreferences, iOS Keychain, Flutter `flutter_secure_storage`). Never in plain preferences or logs.
3. **Refresh:** `POST /api/auth/token/refresh/` ([sample](#refresh-token)). **Save both** returned tokens.
4. Make refresh **single-flight**, because two parallel refreshes break the session:

   ```text
   on 401:
       if a refresh is running: wait for it
       else: refresh; on success save both tokens; on failure logout
       retry the original request once
   ```

   Optionally refresh early when the access token's `exp` claim is close.
5. **Temporary password:** if `user.must_change_password` is `true`, every endpoint except `/api/auth/me/`, `/api/auth/logout/` and the change-password endpoints returns `403` ([sample](#temporary-password-block)). Show the change-password screen first.
6. **Change password:** request OTP → verify OTP (get `verification_token`) → set new password ([samples](#change-password-request-otp)). **Afterwards all tokens are invalid**: send the user to login.
7. **Forgot password:** the same three steps under `/api/auth/password-reset/` ([samples](#forgot-password-request-otp)).
8. **Logout:** `POST /api/auth/logout/` with the refresh token ([sample](#logout)), then delete tokens and close the WebSocket, even if the call fails.

## 1.6 App start-up sequence

```text
App start
 ├─ no tokens ─────────────────────────────► Login
 └─ tokens stored
     └─ GET /api/auth/me/   (refresh on 401)
         ├─ refresh failed ────────────────► Login
         ├─ must_change_password ──────────► Change password
         ├─ role = SUPER_ADMIN ────────────► Super Admin home (income dashboard)
         └─ business user
             ├─ subscription → read-only mode? (1.7)
             ├─ GET /api/branches/  (skip for WAITER: no access)
             ├─ branch: staff → user.branch_id;
             │          business admin / multi-branch manager → picker (remember choice)
             ├─ open WebSocket for admin, manager, cashier, kitchen (1.9)
             └─ role home screen
```

`/api/auth/me/` returns `role`, `business_id`, `staff_id`, `branch_id`, `staff_role`, `must_change_password` and `subscription` ([sample](#current-user)). It has no display name: show the email, or `staff.full_name` from the attendance endpoints.

Send the selected `branch_id` on lists so multi-branch users see one branch at a time. The branch object ([Branch object](#branch-object)) gives `effective_time_zone`, `vat_tax_percentage`, opening hours and `business.currency`; get currency symbols once from `GET /api/currencies/`.

## 1.7 Read-only mode (subscription)

`user.subscription.status` is `active`, `grace`, `expired`, `suspended` or `none` (`null` for super admins). When `read_only` is `true`, every `POST/PUT/PATCH/DELETE` returns `402`, except `/api/auth/…`; an `expired` (not `suspended`) business can still use `/api/billing/…` to renew. Grey out actions up front, and still handle `402` mid-session. Details: [Current User](#current-user).

## 1.8 Super Admin specifics

- `subscription`, `business_id`, `branch_id` are `null` for super admins.
- Platform screens use `/api/admin/…`, `/api/plans/`, `/api/plan-limits/`, `/api/coupons/`, `/api/businesses/`, `/api/subscriptions/`.
- Super admins can **read** restaurant data of any business (menu, orders, kitchen, inventory, reports…) but cannot change it. Pass `business_id` or `branch_id`:
  - Reports require `business_id` or `branch_id`.
  - Loyalty settings need `?business_id=`.
  - The WebSocket requires `branch_id`.
- Platform money is INR; restaurant data uses each business's own currency.
- Revenue export returns CSV; invoice print returns HTML ([1.11](#111-printing-files-and-sharing)).
- How the billing pieces fit together: [SUPER_ADMIN_GUIDE.md](SUPER_ADMIN_GUIDE.md).

## 1.9 WebSocket in a mobile app

```
wss://stokogenrestuapi.mrshakil.com/ws/updates/?token=<access_token>&branch_id=<branch-uuid>
```

Allowed: business admin (all branches or `branch_id`), manager, cashier, kitchen (own branches), super admin (`branch_id` required). Inventory manager, warehouse incharge and waiter are refused: do not connect for them. Events, close codes and payloads: [Real-Time Updates (WebSocket)](#real-time-updates-websocket).

Events only say what changed; refetch the data on screen:

| Event | Refetch |
|---|---|
| `order.created` / `order.updated` / `order.deleted` | order list, open order, tables, dashboard |
| `kitchen_ticket.created` | kitchen board (play a sound; event has `table_numbers`, `order_type`) |
| `kitchen_ticket.updated` / `.deleted` | kitchen board, order detail (item kitchen status) |
| `reservation.created` / `.updated` / `.deleted` | reservations, tables |

Mobile connection rules:

1. Send `{"type": "ping"}` every 30–60 s; expect `{"type": "pong"}`. No pong in ~10 s → reconnect.
2. Reconnect with backoff (1, 2, 4 … max 30 s).
3. **Missed events are not replayed:** refetch the current screen after every (re)connect.
4. Close the socket when the app goes to the background; reconnect and refetch on foreground.
5. Reconnect after a token refresh (the socket keeps the old token) and after a branch switch.
6. Close code `4401` → refresh token, reconnect. `4403` → no access, do not retry.
7. Debounce refetches (300–500 ms); one action can send several events.

## 1.10 Data formats and enums

- **Money:** strings with 2 decimals (`"350.00"`); quantities 3 decimals (`"0.150"`). Use a decimal type (Dart `decimal`, `BigDecimal`, Swift `Decimal`, `decimal.js`). **Never floats.** Send amounts as strings.
- **Currency:** `branch.business.currency` (ISO code); receipts and reports include `{"code", "name", "symbol"}`.
- **Timestamps** (`created_at`, `received_at`, `clock_in`…) are UTC (`…Z`): display them in the **branch** time zone (`effective_time_zone`), not the device zone.
- **Picked dates/times** (reservation, shift, opening hours, report dates) are branch local, without zone: send and show as is. Prefer `starts_at` / `ends_at` (with offset) when a response gives them.
- **IDs:** UUID strings.
- **Images:** URL or `null`; cache them, show a placeholder.

| Field | Values |
|---|---|
| `role` | `SUPER_ADMIN`, `BUSINESS_ADMIN`, `MANAGER`, `CASHIER`, `WAITER`, `KITCHEN`, `INVENTORY_MANAGER`, `WAREHOUSE_INCHARGE` |
| `order_type` | `DINE_IN`, `TAKEAWAY`, `DELIVERY`, `ONLINE` |
| order `payment_status` | `UNPAID`, `PARTIAL`, `PAID`, `REFUNDED` |
| order `payment_method` | `CASH`, `CARD`, `MOBILE_BANKING`, `BANK_TRANSFER`, `LOYALTY_POINTS`, `OTHER` |
| order payment `status` | `COMPLETED`, `PENDING`, `FAILED`, `REFUNDED` |
| table `status` | `AVAILABLE`, `OCCUPIED`, `RESERVED` |
| reservation `status` / `source` | `PENDING`, `CONFIRMED`, `COMPLETED`, `CANCELLED`, `NO_SHOW` / `phone`, `web`, `app`, `walk_in` |
| kitchen ticket `status` | `NEW`, `ACCEPTED`, `IN_PROGRESS`, `READY`, `SERVED`, `CANCELLED` |
| ticket item / order line status | `PENDING`, `PREPARING`, `READY`, `SERVED`, `CANCELLED` |
| ticket `priority` | `LOW`, `NORMAL`, `HIGH`, `URGENT` |
| subscription `status` | `active`, `grace`, `expired`, `suspended`, `none` |
| plan `name` / `billing_cycle` | `Trail`, `Starter`, `Business`, `Enterprise` / `monthly`, `yearly` |
| coupon `discount_type` | `fixed`, `percentage` |
| invoice `status` / `kind` | `UNPAID`, `PARTIALLY_PAID`, `PAID`, `VOID`, `REFUNDED` / `SUBSCRIPTION`, `PLAN_REQUEST` |
| platform payment method | `UPI`, `BANK_TRANSFER`, `CASH`, `CARD`, `CHEQUE`, `OTHER` |
| announcement `level` / `audience` | `INFO`, `WARNING`, `CRITICAL` / `ALL`, `SELECTED` |

## 1.11 Printing, files and sharing

| Need | How |
|---|---|
| Order receipt on a Bluetooth/USB thermal printer | Build an ESC/POS ticket from `GET /api/orders/{id}/receipt/` ([sample](#get-receipt)); it is fully formatted (local times, currency symbol, items, totals, loyalty). Works before payment as a pre-bill. |
| Order receipt via system print | Load `GET /api/orders/{id}/receipt/print/` (HTML, 80 mm) in a WebView **with the `Authorization` header**, then print. |
| Send receipt to customer | `POST /api/orders/{id}/receipt/email/`, or share the order's `share_url` (public page, no login). |
| Platform invoice (Super Admin / owner) | `…/invoices/{id}/print/` returns HTML: load in a WebView with the header, print or save as PDF. |
| Revenue export (Super Admin) | `GET /api/admin/revenue/export/` returns CSV: save to a temp file and open the share sheet. |
| Upload business logo | `PATCH /api/businesses/me/` as `multipart/form-data`, field `logo` (image, max 2 MB). Compress camera photos first. |

## 1.12 Endpoint index by app module

All paths start with `/api/`. "CRUD" = `GET` list, `POST` create, `GET` / `PATCH` / `PUT` / `DELETE` on `{id}/`. Click a section in Part 2 for samples.

**Auth and reference data** ([Authentication](#authentication), [Reference Data](#reference-data), [Announcements](#announcements))

| Method | Path | Who |
|---|---|---|
| POST | `auth/login/`, `auth/token/refresh/` | Public |
| GET | `auth/me/` | Everyone |
| POST | `auth/logout/` | Everyone |
| POST | `auth/change-password/request-otp/`, `auth/change-password/verify-otp/`, `auth/change-password/` | Everyone |
| POST | `auth/password-reset/`, `auth/password-reset/verify-otp/`, `auth/password-reset/confirm/` | Public |
| POST | `auth/register/business-admin/` | Public (business sign-up) |
| GET | `time-zones/`, `currencies/` | Public |
| GET | `announcements/` | Everyone |

**Super Admin: platform** ([Plans](#plans), [Coupons](#coupons), [Businesses](#businesses), [Subscriptions](#subscriptions), [Super Admin Dashboard](#super-admin-dashboard), [Invoices and Payments](#invoices-and-payments), [Platform Administration](#platform-administration), [Announcements](#announcements))

| Method | Path | Purpose |
|---|---|---|
| GET | `admin/revenue/`, `admin/revenue/export/` | Income dashboard, CSV export |
| GET | `admin/overview/` | Customers overview |
| GET | `businesses/` (`?subscription_status=`), `businesses/{id}/` | Businesses |
| PATCH/PUT | `businesses/{id}/` | Edit a business |
| POST | `businesses/{id}/change-subscription/`, `businesses/{id}/grant-trial/` | Subscription actions |
| GET | `admin/businesses/{id}/insights/` | Business detail |
| POST | `admin/businesses/{id}/extend/`, `suspend/`, `reactivate/`, `resend-login/` | Business actions |
| GET | `subscriptions/`, `subscriptions/{id}/` | All subscriptions |
| GET | `admin/invoices/` (+ `status`, `kind`, `overdue`, `business_id`, dates, `search`), `admin/invoices/{id}/` | Invoices, plan requests inbox |
| POST | `admin/invoices/{id}/payments/`, `refunds/`, `void/`, `send/` | Invoice actions |
| GET | `admin/invoices/{id}/print/` | Printable invoice (HTML) |
| GET | `admin/payments/` | Payments ledger |
| CRUD | `plans/` + GET `plans/types/` | Plans |
| CRUD | `plan-limits/` + GET `plan-limits/types/` | Plan limits |
| CRUD | `coupons/` + POST `coupons/validate/` | Coupons |
| CRUD | `admin/announcements/` | Announcements |
| GET | `admin/audit-logs/`, `admin/audit-logs/actions/` | Audit log |
| GET/PATCH | `admin/settings/` | Platform settings |
| GET | `admin/super-admins/`; POST `admin/super-admins/{id}/deactivate/`, `reactivate/` | Super admins |
| POST | `auth/register/super-admin/` | Add a super admin |

**Business Admin: business and billing** ([Businesses](#businesses), [Subscriptions](#subscriptions), [Business Billing](#business-billing))

| Method | Path | Purpose |
|---|---|---|
| GET/PATCH/PUT | `businesses/me/` | Business profile, logo |
| GET | `subscriptions/current/`, `subscriptions/usage/`, `subscriptions/billing-history/` | Plan, usage, history |
| GET | `billing/invoices/`, `billing/invoices/{id}/`, `billing/invoices/{id}/print/` | Own invoices |
| POST | `billing/invoices/{id}/cancel/` | Cancel a plan request |
| POST | `billing/plan-requests/` | Request a plan |
| POST | `billing/coupons/validate/` | Check a coupon |
| GET | `billing/payment-info/` | How to pay |
| GET/PATCH/PUT | `loyalty-settings/` | Loyalty program |

**Branch setup** ([Branches](#branches), [Tables](#tables), [Warehouses](#warehouses))

| Method | Path |
|---|---|
| CRUD | `branches/`, `tables/`, `warehouses/` |

**Menu** ([Menu](#menu))

| Method | Path |
|---|---|
| CRUD | `menu-categories/`, `menu-items/`, `combo-meals/` (+ POST `{id}/restore/`; `?deleted=true` for trash) |
| CRUD | `menu-item-variants/`, `menu-item-addons/`, `modifier-groups/`, `modifier-options/`, `combo-items/`, `offers/` |

**Front of house** ([Customers and Loyalty](#customers-and-loyalty), [Reservations](#reservations), [Orders](#orders), [Payments](#payments))

| Method | Path | Purpose |
|---|---|---|
| CRUD | `orders/` | Orders (create with `reservation_id` to seat a reservation) |
| POST | `orders/{id}/release-table/` | Free the tables |
| GET | `orders/{id}/receipt/`, `orders/{id}/receipt/print/` | Receipt JSON / HTML |
| POST | `orders/{id}/receipt/email/`, `orders/{id}/share-token/rotate/` | Email receipt, new public link |
| GET | `public/orders/{share_token}/` | Public invoice (no login) |
| CRUD | `payments/` | Payments (refund: PATCH `status: REFUNDED`) |
| POST | `payments/split/` | Points + money |
| CRUD | `customers/` | Customers |
| GET | `customers/{id}/loyalty-transactions/` | Points history |
| POST | `customers/{id}/loyalty-adjustment/` | Adjust points |
| CRUD | `reservations/` | Reservations |
| GET | `reservations/availability/` | Free tables for a slot |
| POST | `reservations/{id}/no-show/` | Mark no-show |

**Kitchen** ([Kitchen](#kitchen))

| Method | Path |
|---|---|
| GET, PATCH | `kitchen-tickets/`, `kitchen-tickets/{id}/` (PATCH: `priority`, `notes` only) |
| POST | `kitchen-tickets/{id}/accept/`, `start/`, `mark-ready/`, `mark-served/`, `cancel/`, `assign-staff/`, `unassign-staff/` |
| GET, PATCH | `kitchen-ticket-items/`, `kitchen-ticket-items/{id}/` |
| POST | `kitchen-ticket-items/{id}/start/`, `mark-ready/`, `mark-served/`, `cancel/`, `assign-staff/`, `unassign-staff/` |
| GET | `kitchen-dashboard/` |

**Staff and attendance** ([Staff](#staff), [Shifts](#shifts), [Attendance](#attendance))

| Method | Path | Who |
|---|---|---|
| CRUD | `staff/` + POST `staff/{id}/resend-login-details/` | Admin, manager |
| CRUD | `shifts/` + POST `shifts/bulk/` | Admin, manager (staff: read own) |
| CRUD | `attendance/` + GET `attendance/summary/` | Admin, manager (staff: read own) |
| POST | `attendance/clock-in/`, `attendance/clock-out/` | Staff (self) |
| GET | `attendance/current/` | Staff (self) |

**Inventory** ([Inventory](#inventory))

| Method | Path |
|---|---|
| CRUD | `ingredient-units/`, `ingredient-categories/`, `ingredients/`, `recipe-ingredients/`, `suppliers/`, `purchase-orders/`, `branch-transfers/` |
| GET | `suppliers/{id}/statement/` |
| GET, POST | `goods-received/`, `supplier-payments/` (+ POST `{id}/void/`), `stock-adjustments/`, `inventory-consumptions/`, `kitchen-wastages/` |
| GET | `ingredient-stocks/`, `ingredient-stocks/low-stock/`, `stock-movements/` |

**Reports** ([Reports](#reports))

| Method | Path |
|---|---|
| GET | `reports/dashboard/`, `reports/sales/`, `reports/payments/`, `reports/top-items/`, `reports/inventory/`, `reports/purchases/` |

## 1.13 Backend gaps to plan around

| Missing | What to do in the app |
|---|---|
| Push notifications (FCM / APNs) | Live updates only while the app is open (WebSocket). Backend needs a device-token endpoint and push sending. |
| Idempotency keys | Disable submit buttons while a request runs; never auto-retry `POST`; after a timeout, refetch and check before resubmitting. |
| Offline sync | Cache menu, tables, customers for speed; submit orders and payments only online. |
| Price preview | Show the cart total as an estimate; display the server's amounts after creating the order. |
| Staff own-profile endpoint | Staff cannot read `/api/staff/`; use email or `staff.full_name` from attendance responses. |
| Minimum app version | Add an app-config endpoint or use Firebase Remote Config for forced updates. |
| Customer-facing API | Not available; the app is for staff, owners and super admins only. |

---

# Part 2: Endpoint reference

Every endpoint, with who may call it, fields and real request / response samples.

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
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 25,
  "total_pages": 3,
  "current_page": 1,
  "next": "https://…/api/orders/?page=2",
  "previous": null,
  "data": []
}
```

Pagination query parameters: `page` (default 1) and `page_size` (default 10, max 100). Most lists also accept `search` and `ordering` (a field name, `-` prefix for descending).

The authentication endpoints (`/api/auth/…`) return plain objects without the wrapper, as shown in their examples.

### How examples are shortened

- Lists show one item.
- Objects that appear inside many responses (branch, business, staff, plan, coupon, menu category, menu item, ingredient, warehouse) are shown once in [Common Objects](#common-objects). Inside other responses they are shortened to `{"id": "…", "name": "…", "…": "Branch object"}`; the real response contains the full object.
- Long tokens are cut with `…`.

### Errors

| Status  | When                                                                                   | Body                                                                                                  |
| ------- | -------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| `400` | Validation failed                                                                      | Field errors: `{"email": ["A user with this email already exists."]}`, or `{"detail": "…"}`      |
| `401` | Missing, invalid or expired token                                                      | `{"detail": "Authentication credentials were not provided."}`                                       |
| `402` | The business subscription has expired or the business is suspended; only `GET` works (an expired business can still use `/api/billing/` to renew) | `{"detail": "Your subscription has expired. Data is read-only until the subscription is renewed."}` |
| `403` | Not allowed for this role, or the user must still change their temporary password      | `{"detail": "You must change your temporary password before using the API."}`                       |
| `404` | Not found, or belongs to another business or branch                                    | `{"detail": "No BranchModel matches the given query."}`                                             |
| `405` | Method not allowed for this endpoint                                                   | `{"detail": "…"}`                                                                                  |
| `429` | Too many OTP requests                                                                  | `{"detail": "Request was throttled. Expected available in 3599 seconds."}`                          |

### Roles and permissions

| Role               | Value                  | Can use                                                                                                                                                                                                                                                     |
| ------------------ | ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Super admin        | `SUPER_ADMIN`        | The platform: plans, plan limits, coupons, businesses, subscriptions, trials, invoices and payments, income and customer dashboards, platform settings, announcements, audit log, other super admins. Can read restaurant data but not change it. See SUPER_ADMIN_GUIDE.md. |
| Business admin     | `BUSINESS_ADMIN`     | Everything in their business, in every branch.                                                                                                                                                                                                              |
| Manager            | `MANAGER`            | Everything in their branches (branch settings, tables, warehouses, menu, staff, shifts, attendance, orders, kitchen, inventory, reports). Not: creating or deleting branches, business profile, subscription, loyalty settings, or business admin accounts. |
| Cashier            | `CASHIER`            | Orders, payments, customers, reservations, receipts of their branch. Reads tables, menu and loyalty settings.                                                                                                                                               |
| Waiter             | `WAITER`             | No restaurant data. Only their own account, shifts and clock-in/out.                                                                                                                                                                                        |
| Kitchen            | `KITCHEN`            | Kitchen tickets and dashboard of their branch. Reads the menu.                                                                                                                                                                                              |
| Inventory manager  | `INVENTORY_MANAGER`  | All inventory and purchasing of their branch: suppliers, ingredients, recipes, purchase orders, supplier payments, stock, goods received, adjustments, consumption, wastage, transfers, inventory and purchase reports. Reads menu and warehouses.          |
| Warehouse incharge | `WAREHOUSE_INCHARGE` | Warehouse work in their branch: stock, low stock, movements, goods received, stock adjustments, consumption, wastage, transfers, inventory report. Reads warehouses, ingredients and purchase orders.                                                       |

A manager's branches are the branch they are assigned to plus any branch where they are the `branch_manager`; other staff work in their assigned branch. Staff only ever see their own branches. Inactive staff have no access. A role without access to an endpoint gets `403` `{"detail": "Your role does not have access to this."}`.

Quick matrix (R = read, W = read and write, own branches for staff):

| Area                                                                | Business admin | Manager      | Cashier     | Kitchen | Inventory mgr | Warehouse incharge | Waiter |
| ------------------------------------------------------------------- | -------------- | ------------ | ----------- | ------- | ------------- | ------------------ | ------ |
| Business profile, subscription, loyalty settings                    | W              | –           | R (loyalty) | –      | –            | –                 | –     |
| Branches                                                            | W              | W (edit own) | R           | R       | R             | R                  | –     |
| Tables                                                              | W              | W            | R           | –      | –            | –                 | –     |
| Warehouses                                                          | W              | W            | –          | –      | R             | R                  | –     |
| Menu                                                                | W              | W            | R           | R       | R             | –                 | –     |
| Staff, shifts, attendance                                           | W              | W            | own         | own     | own           | own                | own    |
| Customers, reservations, orders, payments, receipts                 | W              | W            | W           | –      | –            | –                 | –     |
| Kitchen                                                             | W              | W            | –          | W       | –            | –                 | –     |
| Suppliers, supplier payments, recipes                               | W              | W            | –          | –      | W             | –                 | –     |
| Ingredients, units, purchase orders                                 | W              | W            | –          | –      | W             | R                  | –     |
| Stock, goods received, adjustments, consumption, wastage, transfers | W              | W            | –          | –      | W             | W                  | –     |
| Sales reports                                                       | R              | R            | –          | –      | –            | –                 | –     |
| Inventory report                                                    | R              | R            | –          | –      | R             | R                  | –     |
| Purchases report                                                    | R              | R            | –          | –      | R             | –                 | –     |
| Live updates (WebSocket)                                            | yes            | yes          | yes         | yes     | –            | –                 | –     |

"own" = only their own shifts, attendance and clock-in/out.

### Dates, times, money

- Each business has a `time_zone` (IANA name, e.g. `Asia/Dhaka`); a branch can override it. Dates and times that a person picks (reservation date/time, shift times, opening hours, report dates, order and ticket numbers) are in the branch's local time. Timestamps such as `created_at` are UTC (`…Z`).
- Send the device's zone on every request as `X-Timezone: <IANA name>` (`Intl.DateTimeFormat().resolvedOptions().timeZone`). Registration without `time_zone` uses it; a business still on the default `UTC` takes it from the first request of its admin or staff; a new branch created from a device in another zone gets that zone unless `time_zone` is sent.
- Each business has a `currency` (ISO 4217, e.g. `BDT`). Amounts are strings with 2 decimals (`"350.00"`), quantities with 3 (`"0.150"`). Amounts are never converted between currencies.
- IDs are UUIDs.

## Common Objects

These objects appear inside many responses. Elsewhere in this document they are shortened to `{"id", "name", "…"}`.

### Business (short) object

Embedded in branches as `business`. The full business is in [Get Business](#get-business).

```json
{
  "id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
  "user_details": {
    "id": "2e0cffca-c05a-47b7-8274-dab4e8f3236e",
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
  "id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "name": "Gulshan Branch",
  "business": {"id": "0ef8c2f8-0222-4845-ad73-772e92045d8f", "name": "Demo Restaurant", "…": "Business object"},
  "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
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
  "created_at": "2026-10-21T22:46:22.801126Z",
  "updated_at": "2026-10-21T22:46:22.801136Z"
}
```

### Staff object

Embedded as `branch_manager`, `warehouse_incharge` and `waiter`.

```json
{
  "id": "e97a96ea-7726-4784-aa4a-dd478f7b59c7",
  "user_id": "4acaa250-e8da-46fa-aea5-0aab9201b8c8",
  "full_name": "Wasim Waiter",
  "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "email": "waiter@example.com",
  "phone": "01711111111",
  "join_date": "2026-10-22",
  "role": "WAITER",
  "status": "active",
  "created_at": "2026-10-21T22:46:24.043542Z",
  "updated_at": "2026-10-21T22:46:24.043552Z"
}
```

### Plan object

`limit_value: null` (and `is_unlimited: true`) means no limit. `price` is in the platform currency given by `currency` (Indian Rupee, set by `PLATFORM_CURRENCY`), not in the business's own currency.

```json
{
  "id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3",
  "name": "Business",
  "billing_cycle": "monthly",
  "description": "Business monthly plan",
  "price": "2499.00",
  "currency": {"code": "INR", "name": "Indian Rupee", "symbol": "₹"},
  "plan_order_id": 2,
  "limits": [
    {
      "id": "ac53903b-30e0-43fc-a3c0-8faf4286a260",
      "plan_name": "Business",
      "code": "branches",
      "label": "Branches",
      "limit_value": 5,
      "is_unlimited": false
    }
  ],
  "created_at": "2026-10-21T22:46:17.586766Z",
  "updated_at": "2026-10-21T22:46:17.586779Z"
}
```

### Coupon object

`applies_to_all_plans` is `true` when `plans` is empty.

```json
{
  "id": "7174fd06-987e-4746-990a-39fbbf872e65",
  "code": "SAVE10",
  "description": "Ten percent off",
  "discount_type": "percentage",
  "discount_value": "10.00",
  "plans": [{"id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3", "name": "Business", "…": "Plan object"}],
  "applies_to_all_plans": false,
  "valid_from": "2026-10-20T22:46:14.952970Z",
  "valid_until": "2026-12-20T22:46:14.952970Z",
  "usage_limit": 100,
  "used_count": 0,
  "is_active": true,
  "created_by": "fa819f64-4292-4521-990d-c4417df2d352",
  "created_at": "2026-10-21T22:46:17.635353Z",
  "updated_at": "2026-10-21T22:46:17.635360Z"
}
```

### Menu Category object

```json
{
  "id": "5923da60-172e-4608-b99e-915b847aa84f",
  "branch": {"id": "165e207a-a417-4943-8137-1660d4a8c85c", "name": "Gulshan Branch", "…": "Branch object"},
  "name": "Burgers",
  "slug": "burgers",
  "image": null,
  "description": "Beef and chicken burgers",
  "sort_order": 1,
  "is_active": true,
  "available_from": null,
  "available_to": null,
  "created_at": "2026-10-21T22:46:37.804178Z",
  "updated_at": "2026-10-21T22:46:37.804188Z"
}
```

### Menu Item object

`variants`, `addons` and `modifier_groups` only include records that are not deleted.

```json
{
  "id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
  "category": {"id": "5923da60-172e-4608-b99e-915b847aa84f", "name": "Burgers", "…": "Menu Category object"},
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
      "id": "a517fdc2-1be4-479d-9679-2b46841eca5a",
      "name": "Regular",
      "sku": "BRG-CLASSIC-R",
      "base_price": "350.00",
      "discount_price": null,
      "final_price": "350.00",
      "is_available": true,
      "is_default": true,
      "sort_order": 1,
      "created_at": "2026-10-21T22:46:37.850485Z",
      "updated_at": "2026-10-21T22:46:37.850497Z"
    }
  ],
  "addons": [
    {
      "id": "89a27cb4-e0f1-4143-a3d3-e973db136e9b",
      "name": "Extra Cheese",
      "price": "40.00",
      "max_quantity": 2,
      "is_available": true,
      "sort_order": 1,
      "created_at": "2026-10-21T22:46:37.860066Z",
      "updated_at": "2026-10-21T22:46:37.860078Z"
    }
  ],
  "modifier_groups": [
    {
      "id": "a5891493-1dac-4f55-9bfa-c54cd04c96e4",
      "name": "Spice level",
      "is_required": true,
      "min_select": 1,
      "max_select": 1,
      "sort_order": 1,
      "options": [
        {
          "id": "696398aa-f8c3-40ec-81a7-4f3a8cf48228",
          "name": "Medium",
          "extra_price": "0.00",
          "is_default": true,
          "is_available": true,
          "sort_order": 1,
          "created_at": "2026-10-21T22:46:37.870357Z",
          "updated_at": "2026-10-21T22:46:37.870369Z"
        }
      ],
      "created_at": "2026-10-21T22:46:37.864610Z",
      "updated_at": "2026-10-21T22:46:37.864621Z"
    }
  ],
  "created_at": "2026-10-21T22:46:37.840547Z",
  "updated_at": "2026-10-21T22:46:37.840558Z"
}
```

### Ingredient object

```json
{
  "id": "39198fba-b11e-45c0-862b-b3edfe80285f",
  "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
  "category_id": "fa758d99-aca8-480f-9004-04b8f83863ef",
  "unit": {
    "id": "0488deb3-463e-4cab-8b68-6d3e0cd67168",
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "name": "Kilogram",
    "short_name": "kg",
    "status": "active",
    "created_at": "2026-10-21T22:46:38.431074Z",
    "updated_at": "2026-10-21T22:46:38.431085Z"
  },
  "unit_id": "0488deb3-463e-4cab-8b68-6d3e0cd67168",
  "name": "Beef mince",
  "sku": "ING-BEEF",
  "cost_per_unit": "800.00",
  "reorder_level": "2.000",
  "is_perishable": true,
  "status": "active",
  "created_at": "2026-10-21T22:46:38.515101Z",
  "updated_at": "2026-10-21T22:46:38.515112Z"
}
```

### Warehouse object

```json
{
  "id": "298d716c-c469-4b43-a898-ee57bb55664a",
  "name": "Gulshan Main Store",
  "branch": {"id": "165e207a-a417-4943-8137-1660d4a8c85c", "name": "Gulshan Branch", "…": "Branch object"},
  "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
  "address": "42 Food Street, Dhaka",
  "phone_number": "01700000012",
  "warehouse_incharge": {"id": "7d41c250-26c6-456a-9843-d14e62623a37", "full_name": "Shila Store", "…": "Staff object"},
  "map_url": "https://maps.example.com/store",
  "is_default_sale_warehouse": true,
  "status": "active",
  "created_at": "2026-10-21T22:46:37.598218Z",
  "updated_at": "2026-10-21T22:46:37.598229Z"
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

| Field        | Required | Notes        |
| ------------ | -------- | ------------ |
| `email`    | Yes      | Login email. |
| `password` | Yes      |              |

**Response** `200`:

```json
{
  "message": "Login successful.",
  "user": {
    "id": "fa819f64-4292-4521-990d-c4417df2d352",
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

| `status`    | Meaning                                                                     | Access                        |
| ------------- | --------------------------------------------------------------------------- | ----------------------------- |
| `active`    | Before `end_date` (or no end date). `days_left` counts whole days left. | Full                          |
| `grace`     | Up to `grace_days` (platform setting, default 3) after `end_date` (paid plans only). Show a renew warning. | Full                          |
| `expired`   | Grace over, a free trial ended, or the subscription was deactivated.        | Read-only (`402` on writes) |
| `suspended` | A super admin suspended the business. `suspension_reason` says why (or `null`). | Read-only                     |
| `none`      | No subscription yet.                                                        | Full                          |

`read_only: true` means `POST`, `PUT`, `PATCH` and `DELETE` return `402`, except the `/api/auth/` endpoints. An `expired` business can also still use [Business Billing](#business-billing) (`/api/billing/…`) to request and pay for a plan; a `suspended` one cannot.

Every `subscription` object also has `"suspension_reason": null` (shortened out of the examples below), for example:

```json
{"status": "suspended", "plan_name": "Starter", "is_trial": false, "end_date": "2026-12-16T19:14:34.353429Z",
 "grace_ends_at": "2026-12-21T19:14:34.353429Z", "days_left": 0, "read_only": true,
 "suspension_reason": "Chargeback on invoice INV-2026-00002"}
```

**Response** `200`:

```json
{
  "user": {
    "id": "fa819f64-4292-4521-990d-c4417df2d352",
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
    "id": "83a5002f-316d-4076-88c6-0aedb54d3e5a",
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

With `plan_id`, the plan starts at once and an **unpaid invoice** is issued for it and emailed to the owner (see [Invoices and Payments](#invoices-and-payments)); a super admin records the payment when it arrives. The `Trail` plan cannot be chosen here.

Errors `400`: duplicate email, business name, business email or phone; unknown plan; the `Trail` plan; invalid coupon; `coupon_code` without `plan_id`; invalid `time_zone` or `currency`.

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
  "plan_id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3",
  "coupon_code": "SAVE10"
}
```

| Field                     | Required | Notes                                                                                |
| ------------------------- | -------- | ------------------------------------------------------------------------------------ |
| `email`                 | Yes      | Login email of the business admin. Unique.                                           |
| `business_name`         | Yes      | Unique (case-insensitive).                                                           |
| `contact_person`        | Yes      |                                                                                      |
| `business_address`      | Yes      |                                                                                      |
| `business_phone_number` | Yes      | Unique.                                                                              |
| `business_email`        | Yes      | Business contact email. Unique.                                                      |
| `business_website`      | No       | URL or `null`.                                                                     |
| `time_zone`             | No       | IANA name from [List Time Zones](#list-time-zones). Default the `X-Timezone` header, else `UTC`. |
| `currency`              | No       | ISO code from [List Currencies](#list-currencies), case-insensitive. Default `INR`. |
| `phone_country_code`    | No       | Dialling code, e.g. `880`. Default: the code of `time_zone`'s country.              |
| `plan_id`               | No       | Starts a subscription to this plan.                                                  |
| `coupon_code`           | No       | Needs `plan_id`. Must be active and valid for the plan.                            |

**Response** `201`:

```json
{
  "message": "Business admin registered successfully.",
  "user": {
    "id": "2e0cffca-c05a-47b7-8274-dab4e8f3236e",
    "username": "owner@example.com",
    "email": "owner@example.com",
    "role": "BUSINESS_ADMIN",
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "staff_id": null,
    "branch_id": null,
    "staff_role": null,
    "must_change_password": true,
    "subscription": {
      "status": "active",
      "plan_name": "Business",
      "is_trial": false,
      "end_date": "2026-11-20T22:46:18.301378Z",
      "grace_ends_at": "2026-11-23T22:46:18.301378Z",
      "days_left": 29,
      "read_only": false
    }
  },
  "business": {
    "id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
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
      "id": "03e86077-f44c-420d-a32b-45f759380723",
      "user": {
        "id": "2e0cffca-c05a-47b7-8274-dab4e8f3236e",
        "username": "owner@example.com",
        "email": "owner@example.com",
        "role": "BUSINESS_ADMIN"
      },
      "plan": {"id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3", "name": "Business", "…": "Plan object"},
      "coupon": {"id": "7174fd06-987e-4746-990a-39fbbf872e65", "code": "SAVE10", "…": "Coupon object"},
      "original_price": "79.99",
      "discount_amount": "8.00",
      "final_price": "71.99",
      "start_date": "2026-10-21T22:46:18.301641Z",
      "end_date": "2026-11-20T22:46:18.301378Z",
      "is_active": true,
      "is_trial": false,
      "granted_by": null
    },
    "subscription_status": "active",
    "joined_date": "2026-10-21T22:46:18.302473Z",
    "is_active": true,
    "created_by": {
      "id": "2e0cffca-c05a-47b7-8274-dab4e8f3236e",
      "username": "owner@example.com",
      "email": "owner@example.com",
      "role": "BUSINESS_ADMIN"
    },
    "created_at": "2026-10-21T22:46:18.302485Z",
    "updated_at": "2026-10-21T22:46:18.302491Z"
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

| Rule               | Behaviour                                                                                               |
| ------------------ | ------------------------------------------------------------------------------------------------------- |
| OTP lifetime       | 10 minutes. Requesting a new OTP cancels the previous one.                                              |
| Wrong codes        | After 5 wrong codes the OTP stops working; request a new one.                                           |
| Verification token | Valid 10 minutes, single use, only for the flow that issued it.                                         |
| Rate limits        | 5 OTP requests and 20 verifications per hour (`429` after that).                                      |
| After success      | All sessions are signed out (old tokens return `401`) and `must_change_password` becomes `false`. |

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
{"otp": "395981"}
```

**Response** `200`:

```json
{
  "message": "OTP verified. Use the verification token to set a new password.",
  "verification_token": "62Fs8N8INLowu-5NLIsp7rEpMxk2wk9QW6VsEXk-Tok"
}
```

### Change Password

`POST /api/auth/change-password/` · **Who:** Any signed-in user

Returns new tokens; store them, the old ones no longer work. Errors `400`: invalid or expired `verification_token`, passwords that do not match, a weak password, or the same as the current one. A password error does not use up the token.

**Request:**

```json
{
  "verification_token": "62Fs8N8INLowu-5NLIsp7rEpMxk2wk9QW6VsEXk-Tok",
  "new_password": "Str0ng-Pass!2026",
  "new_password_confirm": "Str0ng-Pass!2026"
}
```

**Response** `200`:

```json
{
  "message": "Password changed successfully. Other sessions have been signed out.",
  "user": {
    "id": "2e0cffca-c05a-47b7-8274-dab4e8f3236e",
    "username": "owner@example.com",
    "email": "owner@example.com",
    "role": "BUSINESS_ADMIN",
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "staff_id": null,
    "branch_id": null,
    "staff_role": null,
    "must_change_password": false,
    "subscription": {
      "status": "active",
      "plan_name": "Business",
      "is_trial": false,
      "end_date": "2026-11-20T22:46:18.301378Z",
      "grace_ends_at": "2026-11-23T22:46:18.301378Z",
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
{"email": "owner@example.com", "otp": "304956"}
```

**Response** `200`:

```json
{
  "message": "OTP verified. Use the verification token to set a new password.",
  "verification_token": "fI80VuOFfM0KIH2gDuaeu4g5U4W8Z9BXJg-_3fbUsdU"
}
```

### Forgot Password: Set New Password

`POST /api/auth/password-reset/confirm/` · **Who:** Public

Then log in with the new password. Errors `400`: invalid token, or password errors (checked only after a valid token).

**Request:**

```json
{
  "email": "owner@example.com",
  "verification_token": "fI80VuOFfM0KIH2gDuaeu4g5U4W8Z9BXJg-_3fbUsdU",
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

| Code                | Counts                                      | Checked on                     |
| ------------------- | ------------------------------------------- | ------------------------------ |
| `products`        | Menu items not deleted                      | `POST /api/menu-items/`      |
| `branches`        | Branches                                    | `POST /api/branches/`        |
| `tables`          | Tables in all branches                      | `POST /api/tables/`          |
| `staffs`          | Staff members                               | `POST /api/staff/`           |
| `customers`       | Customers in all branches                   | `POST /api/customers/`       |
| `suppliers`       | Suppliers                                   | `POST /api/suppliers/`       |
| `purchase_orders` | Purchase orders created this calendar month | `POST /api/purchase-orders/` |
| `sales`           | Orders created this calendar month          | `POST /api/orders/`          |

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

| Field             | Required | Notes                                                                                                         |
| ----------------- | -------- | ------------------------------------------------------------------------------------------------------------- |
| `name`          | Yes      | One of `Trail`, `Starter`, `Business`, `Enterprise`. Unique together with `billing_cycle`.          |
| `billing_cycle` | No       | `monthly` (30 days, default) or `yearly` (365 days).                                                      |
| `description`   | Yes      |                                                                                                               |
| `price`         | Yes      |                                                                                                               |
| `plan_order_id` | Yes      | Display order; unique.                                                                                        |
| `limits`        | No       | List of `{code, limit_value}`; `label` is set automatically. On update, sending `limits` replaces them. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3",
    "name": "Business",
    "billing_cycle": "monthly",
    "description": "Business monthly plan",
    "price": "79.99",
    "plan_order_id": 2,
    "limits": [
      {
        "id": "ac53903b-30e0-43fc-a3c0-8faf4286a260",
        "plan_name": "Business",
        "code": "branches",
        "label": "Branches",
        "limit_value": 5,
        "is_unlimited": false
      }
    ],
    "created_at": "2026-10-21T22:46:17.586766Z",
    "updated_at": "2026-10-21T22:46:17.586779Z"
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
  "data": [{"id": "b4d1a689-6abe-43ba-aad3-9a9bc1b1a9d2", "…": "same fields as the Create Plan response"}]
}
```

### Get Plan

`GET /api/plans/{id}/` · **Who:** Any signed-in user

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3", "…": "same fields as the Create Plan response"}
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
  "data": {"id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3", "price": "89.99", "…": "same fields as the Create Plan response"}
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
    "id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3",
    "name": "Business",
    "billing_cycle": "monthly",
    "description": "Business monthly plan",
    "price": "79.99",
    "plan_order_id": 2,
    "limits": [
      {
        "id": "ac53903b-30e0-43fc-a3c0-8faf4286a260",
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
{"plan_id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3", "code": "products", "limit_value": 200}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "018e8074-eff0-429e-8f4a-50f1a7559621",
    "plan_name": "Business",
    "code": "products",
    "label": "",
    "limit_value": 200,
    "is_unlimited": false
  }
}
```

### List Plan Limits

`GET /api/plan-limits/?plan_id=e0340e59-eb62-4584-b4b9-46f15d83c8a3` · **Who:** Super admin

Query parameters:

| Name         | Notes                                                                 |
| ------------ | --------------------------------------------------------------------- |
| `plan_id`  | Filter by plan.                                                       |
| `search`   | Code, label, plan name.                                               |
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
  "data": [{"id": "ac53903b-30e0-43fc-a3c0-8faf4286a260", "…": "same fields as the Create Plan Limit response"}]
}
```

### Get Plan Limit

`GET /api/plan-limits/{id}/` · **Who:** Super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "018e8074-eff0-429e-8f4a-50f1a7559621", "…": "same fields as the Create Plan Limit response"}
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
    "id": "018e8074-eff0-429e-8f4a-50f1a7559621",
    "limit_value": 300,
    "…": "same fields as the Create Plan Limit response"
  }
}
```

### Update Plan Limit (PUT)

`PUT /api/plan-limits/{id}/` · **Who:** Super admin

**Request:**

```json
{"plan_id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3", "code": "products", "limit_value": 250}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "018e8074-eff0-429e-8f4a-50f1a7559621",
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
  "plan_ids": ["e0340e59-eb62-4584-b4b9-46f15d83c8a3"],
  "valid_from": "2026-10-20T22:46:14.952970+00:00",
  "valid_until": "2026-12-20T22:46:14.952970+00:00",
  "usage_limit": 100,
  "is_active": true
}
```

| Field                           | Required | Notes                                                 |
| ------------------------------- | -------- | ----------------------------------------------------- |
| `code`                        | Yes      | Unique.                                               |
| `description`                 | No       |                                                       |
| `discount_type`               | Yes      | `percentage` (max 100) or `fixed`.                |
| `discount_value`              | Yes      | Greater than 0.                                       |
| `plan_ids`                    | No       | Plans it applies to. Empty means all plans.           |
| `valid_from`, `valid_until` | No       | `valid_from` cannot be after `valid_until`.       |
| `usage_limit`                 | No       | `null` means unlimited. `used_count` counts uses. |
| `is_active`                   | No       | Default `true`.                                     |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "7174fd06-987e-4746-990a-39fbbf872e65",
    "code": "SAVE10",
    "description": "Ten percent off",
    "discount_type": "percentage",
    "discount_value": "10.00",
    "plans": [{"id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3", "name": "Business", "…": "Plan object"}],
    "applies_to_all_plans": false,
    "valid_from": "2026-10-20T22:46:14.952970Z",
    "valid_until": "2026-12-20T22:46:14.952970Z",
    "usage_limit": 100,
    "used_count": 0,
    "is_active": true,
    "created_by": "fa819f64-4292-4521-990d-c4417df2d352",
    "created_at": "2026-10-21T22:46:17.635353Z",
    "updated_at": "2026-10-21T22:46:17.635360Z"
  }
}
```

### List Coupons

`GET /api/coupons/` · **Who:** Super admin

Query parameters:

| Name         | Notes                                                                                            |
| ------------ | ------------------------------------------------------------------------------------------------ |
| `search`   | Code, description, plan name.                                                                    |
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
  "data": [{"id": "7174fd06-987e-4746-990a-39fbbf872e65", "…": "same fields as the Create Coupon response"}]
}
```

### Get Coupon

`GET /api/coupons/{id}/` · **Who:** Super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "7174fd06-987e-4746-990a-39fbbf872e65", "…": "same fields as the Create Coupon response"}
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
    "id": "7174fd06-987e-4746-990a-39fbbf872e65",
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
  "plan_ids": ["e0340e59-eb62-4584-b4b9-46f15d83c8a3"],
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
    "id": "7174fd06-987e-4746-990a-39fbbf872e65",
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
{"code": "SAVE10", "plan_id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Coupon validated successfully",
  "data": {
    "coupon": {"id": "7174fd06-987e-4746-990a-39fbbf872e65", "code": "SAVE10", "…": "Coupon object"},
    "plan": {"id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3", "name": "Business", "…": "Plan object"},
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

Every business response also has `phone_country_code`: the international dialling code without `+` (e.g. `"880"`, `"91"`), for turning local phone numbers into WhatsApp numbers. When it was never set, the code of the business time zone's country is returned (`""` for `UTC`). The examples below were recorded before the field existed and leave it out.

### Get Business

`GET /api/businesses/{id}/` · **Who:** Super admin, business admin (own)

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {
    "id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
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
      "id": "03e86077-f44c-420d-a32b-45f759380723",
      "user": {
        "id": "2e0cffca-c05a-47b7-8274-dab4e8f3236e",
        "username": "owner@example.com",
        "email": "owner@example.com",
        "role": "BUSINESS_ADMIN"
      },
      "plan": {"id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3", "name": "Business", "…": "Plan object"},
      "coupon": {"id": "7174fd06-987e-4746-990a-39fbbf872e65", "code": "SAVE10", "…": "Coupon object"},
      "original_price": "79.99",
      "discount_amount": "8.00",
      "final_price": "71.99",
      "start_date": "2026-10-21T22:46:18.301641Z",
      "end_date": "2026-11-20T22:46:18.301378Z",
      "is_active": true,
      "is_trial": false,
      "granted_by": null
    },
    "subscription_status": "active",
    "joined_date": "2026-10-21T22:46:18.302473Z",
    "is_active": true,
    "created_by": {
      "id": "2e0cffca-c05a-47b7-8274-dab4e8f3236e",
      "username": "owner@example.com",
      "email": "owner@example.com",
      "role": "BUSINESS_ADMIN"
    },
    "created_at": "2026-10-21T22:46:18.302485Z",
    "updated_at": "2026-10-21T22:46:18.302491Z"
  }
}
```

### List Businesses

`GET /api/businesses/` · **Who:** Super admin (all), business admin (own)

Query parameters:

| Name                    | Notes                                                                        |
| ----------------------- | ---------------------------------------------------------------------------- |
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
  "data": [{"id": "e36a40bd-427f-49f1-bce7-46e57780d5fc", "…": "same fields as the Get Business response"}]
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
  "data": [{"id": "e36a40bd-427f-49f1-bce7-46e57780d5fc", "…": "same fields as the Get Business response"}]
}
```

### My Business

`GET /api/businesses/me/` · **Who:** Business admin and all staff

The signed-in user's business. Super admins get `404`.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "0ef8c2f8-0222-4845-ad73-772e92045d8f", "…": "same fields as the Get Business response"}
}
```

### Update My Business (PATCH)

`PATCH /api/businesses/me/` · **Who:** Business admin

Staff get `403`. Plan and subscription are changed only by super admins ([Change Business Subscription](#change-business-subscription)).

**Request:**

```json
{"contact_person": "Rahim Uddin", "website": "https://demo-restaurant.example.com"}
```

| Field              | Required | Notes                                                                                    |
| ------------------ | -------- | ---------------------------------------------------------------------------------------- |
| `name`           | On PUT   | Unique (case-insensitive).                                                               |
| `contact_person` | On PUT   |                                                                                          |
| `address`        | On PUT   | Max 200 characters.                                                                      |
| `phone_number`   | On PUT   | Unique.                                                                                  |
| `email`          | On PUT   | Business contact email, unique. Not the login email.                                     |
| `website`        | No       | URL or `null`.                                                                         |
| `time_zone`      | On PUT   | IANA name. Branches without their own zone follow it.                                    |
| `currency`       | No       | ISO code. Changing it does not convert existing amounts.                                 |
| `phone_country_code` | No   | Dialling code, 1–4 digits; a leading `+` is removed (`"+91"` → `"91"`). `""` = use the time zone's. |
| `logo`           | No       | Image, max 2 MB, sent as `multipart/form-data`. Send `null` (JSON) to remove it.     |
| `is_active`      | No       | Super admins only: `false` suspends the business (read-only), `true` reactivates it. |

**Response** `200`:

```json
{
  "success": true,
  "message": "Business updated successfully",
  "data": {
    "id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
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
  "data": {"id": "0ef8c2f8-0222-4845-ad73-772e92045d8f", "…": "same fields as the Get Business response"}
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
    "id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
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

Same fields as [Update My Business](#update-my-business-patch). Super admins can use `is_active` to suspend or reactivate, but [Suspend Business](#suspend-business) is preferred: it records a reason, shows it to the business and emails the owner.

**Request:**

```json
{"is_active": true}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Business updated successfully",
  "data": {"id": "0ef8c2f8-0222-4845-ad73-772e92045d8f", "is_active": true, "…": "same fields as the Get Business response"}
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
    "id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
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

Starts a new subscription for the business and ends the previous one, and issues an [invoice](#invoice-object) for it.

- Same plan, not ended yet: the new period starts at the current `end_date` (renewal keeps the remaining days).
- Another plan, or an expired subscription: the new period starts now and the old one ends now.
- A renewal removes the read-only restriction immediately. `coupon_code` is optional. The `Trail` plan is rejected (`400`); give it with [Grant Free Trial](#grant-free-trial).
- `payment` is optional. Send it when the money has already been received: it is recorded on the invoice at once (`amount` defaults to the invoice total) and the owner gets a receipt email. Without it, the invoice stays `UNPAID`, is emailed to the owner, and you record the payment later with [Record Payment](#record-payment).
- `payment.method`: `UPI`, `BANK_TRANSFER`, `CASH`, `CARD`, `CHEQUE` or `OTHER`. `reference` (UTR, cheque number…), `paid_at` and `note` are optional.

**Request:**

```json
{
  "plan_id": "417263a6-8980-4ebb-8575-8959097561e4",
  "coupon_code": "DIWALI20",
  "payment": {"method": "UPI", "reference": "UPI/431245678901"}
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Business subscription changed successfully",
  "data": {
    "business": {
      "id": "9e71fd2a-bf30-4f7f-8c37-b451e476e68f",
      "name": "Spice Route",
      "subscription": {"id": "eeb9ae5a-0e92-4942-8524-dd190eb40f2b", "…": "same as new_subscription"},
      "subscription_status": "active",
      "…": "same fields as the Get Business response"
    },
    "previous_subscription": null,
    "new_subscription": {
      "id": "eeb9ae5a-0e92-4942-8524-dd190eb40f2b",
      "user": {
        "id": "63c72af4-6f0c-47d5-a5c7-20b77244e15f",
        "username": "owner@spiceroute.in",
        "email": "owner@spiceroute.in",
        "role": "BUSINESS_ADMIN"
      },
      "plan": {"id": "417263a6-8980-4ebb-8575-8959097561e4", "name": "Starter", "…": "Plan object"},
      "coupon": {"id": "212c3027-2dc6-4668-ae4f-a0992f9354f6", "code": "DIWALI20", "…": "Coupon object"},
      "original_price": "999.00",
      "discount_amount": "199.80",
      "final_price": "799.20",
      "start_date": "2026-11-16T19:14:33.503320Z",
      "end_date": "2026-12-16T19:14:33.501530Z",
      "is_active": true,
      "is_trial": false,
      "granted_by": null
    },
    "over_limit_usages": [],
    "invoice": {
      "id": "a9bd0e54-eaab-4c34-8ee5-e9f906b34004",
      "number": "INV-2026-00001",
      "kind": "SUBSCRIPTION",
      "status": "PAID",
      "coupon_code": "DIWALI20",
      "original_amount": "999.00",
      "discount_amount": "199.80",
      "total_amount": "799.20",
      "amount_paid": "799.20",
      "balance_due": "0.00",
      "payments": [
        {
          "id": "d923c175-34fd-4fc5-a721-0472f1d2363c",
          "kind": "PAYMENT",
          "amount": "799.20",
          "method": "UPI",
          "method_display": "UPI",
          "reference": "UPI/431245678901",
          "paid_at": "2026-11-16T19:14:33.515466Z",
          "note": ""
        }
      ],
      "…": "Invoice object"
    }
  }
}
```

### Grant Free Trial

`POST /api/businesses/{id}/grant-trial/` · **Who:** Super admin

Gives the business a plan for free (`is_trial: true`, price `0.00`). Businesses cannot start a trial themselves. The owner is emailed.

- `days`: 1 to `trial_max_days` (default 90); without it, `trial_default_days` (default 14). Both are [platform settings](#platform-settings).
- Any plan can be given as a trial, including `Trail`. No invoice is created.
- Not allowed while the business has an active paid subscription (`400`).
- To add days without restarting the trial, use [Extend Subscription](#extend-subscription).
- Granting again replaces the running trial (use it to extend or shorten).
- A trial has no grace period: when it ends the business is `expired` (read-only) at once.
- Convert to paid with [Change Business Subscription](#change-business-subscription); the same plan adds the paid period after the trial.

**Request:**

```json
{"plan_id": "b4d1a689-6abe-43ba-aad3-9a9bc1b1a9d2", "days": 14}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Free trial granted until 2026-11-04",
  "data": {
    "business": {
      "id": "e36a40bd-427f-49f1-bce7-46e57780d5fc",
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
        "id": "82bc53fe-a073-42a2-84ff-e62f987fd471",
        "user": {
          "id": "a2244e2a-c47e-423e-832f-359e835e9afe",
          "username": "owner2@example.com",
          "email": "owner2@example.com",
          "role": "BUSINESS_ADMIN"
        },
        "plan": {"id": "b4d1a689-6abe-43ba-aad3-9a9bc1b1a9d2", "name": "Trail", "…": "Plan object"},
        "coupon": null,
        "original_price": "0.00",
        "discount_amount": "0.00",
        "final_price": "0.00",
        "start_date": "2026-10-21T22:46:22.753915Z",
        "end_date": "2026-11-04T22:46:22.753202Z",
        "is_active": true,
        "is_trial": true,
        "granted_by": {
          "id": "fa819f64-4292-4521-990d-c4417df2d352",
          "username": "admin@stokogen.com",
          "email": "admin@stokogen.com",
          "role": "SUPER_ADMIN"
        }
      },
      "subscription_status": "active",
      "joined_date": "2026-10-21T22:46:22.586570Z",
      "is_active": true,
      "created_by": {
        "id": "a2244e2a-c47e-423e-832f-359e835e9afe",
        "username": "owner2@example.com",
        "email": "owner2@example.com",
        "role": "BUSINESS_ADMIN"
      },
      "created_at": "2026-10-21T22:46:22.586582Z",
      "updated_at": "2026-10-21T22:46:22.754142Z"
    },
    "previous_subscription": null,
    "trial": {
      "id": "82bc53fe-a073-42a2-84ff-e62f987fd471",
      "user": {
        "id": "a2244e2a-c47e-423e-832f-359e835e9afe",
        "username": "owner2@example.com",
        "email": "owner2@example.com",
        "role": "BUSINESS_ADMIN"
      },
      "plan": {"id": "b4d1a689-6abe-43ba-aad3-9a9bc1b1a9d2", "name": "Trail", "…": "Plan object"},
      "coupon": null,
      "original_price": "0.00",
      "discount_amount": "0.00",
      "final_price": "0.00",
      "start_date": "2026-10-21T22:46:22.753915Z",
      "end_date": "2026-11-04T22:46:22.753202Z",
      "is_active": true,
      "is_trial": true,
      "granted_by": {
        "id": "fa819f64-4292-4521-990d-c4417df2d352",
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
      "id": "1e987852-a311-41cf-bee8-51ba06b36ddf",
      "user": {
        "id": "2e0cffca-c05a-47b7-8274-dab4e8f3236e",
        "username": "owner@example.com",
        "email": "owner@example.com",
        "role": "BUSINESS_ADMIN"
      },
      "plan": {"id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3", "name": "Business", "…": "Plan object"},
      "coupon": null,
      "original_price": "79.99",
      "discount_amount": "0.00",
      "final_price": "79.99",
      "start_date": "2026-10-21T22:46:22.741362Z",
      "end_date": "2026-12-20T22:46:18.301378Z",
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
  "data": {"id": "1e987852-a311-41cf-bee8-51ba06b36ddf", "…": "same fields as the List Subscriptions response"}
}
```

### Current Subscription

`GET /api/subscriptions/current/` · **Who:** Super admin, business admin

The newest active subscription. `404` when there is none.

**Response** `200`:

```json
{
  "id": "1e987852-a311-41cf-bee8-51ba06b36ddf",
  "user": {
    "id": "2e0cffca-c05a-47b7-8274-dab4e8f3236e",
    "username": "owner@example.com",
    "email": "owner@example.com",
    "role": "BUSINESS_ADMIN"
  },
  "plan": {"id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3", "name": "Business", "…": "Plan object"},
  "coupon": null,
  "original_price": "79.99",
  "discount_amount": "0.00",
  "final_price": "79.99",
  "start_date": "2026-10-21T22:46:22.741362Z",
  "end_date": "2026-12-20T22:46:18.301378Z",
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
  "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
  "plan": {"id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3", "name": "Business"},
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
      "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
      "business_name": "Demo Restaurant",
      "billing_history": [
        {
          "id": "1e987852-a311-41cf-bee8-51ba06b36ddf",
          "user": {
            "id": "2e0cffca-c05a-47b7-8274-dab4e8f3236e",
            "username": "owner@example.com",
            "email": "owner@example.com",
            "role": "BUSINESS_ADMIN"
          },
          "plan": {"id": "e0340e59-eb62-4584-b4b9-46f15d83c8a3", "name": "Business", "…": "Plan object"},
          "coupon": null,
          "original_price": "79.99",
          "discount_amount": "0.00",
          "final_price": "79.99",
          "start_date": "2026-10-21T22:46:22.741362Z",
          "end_date": "2026-12-20T22:46:18.301378Z",
          "is_active": true,
          "is_trial": false,
          "granted_by": null
        }
      ]
    }
  ]
}
```

## Super Admin Dashboard

Income and customer-health numbers for the whole platform. **Who:** Super admin only. For definitions and how to read each number, see SUPER_ADMIN_GUIDE.md.

- Money is in the platform currency (`INR`, from `PLATFORM_CURRENCY`). Each response includes `currency`.
- **Income** is money actually received: payments minus refunds, counted on the date they were received. It is not the same as subscriptions sold.
- Dates and months are in the platform time zone (`Asia/Kolkata`, from `PLATFORM_TIME_ZONE`).

Query parameters shared by these endpoints:

| Parameter                 | Default                         | Meaning                                                         |
| ------------------------- | ------------------------------- | --------------------------------------------------------------- |
| `date_from`, `date_to` | The 1st of this month to today  | `YYYY-MM-DD`; send both or neither; at most 731 days            |
| `months`                | `12`                          | Length of the monthly series (1–36), ending with `date_to`'s month |
| `renewal_days`          | `30`                          | Revenue only: how far ahead to look for renewals (1–365)       |

### Revenue

`GET /api/admin/revenue/?date_from=2026-11-01&date_to=2026-11-17` · **Who:** Super admin

| Field                  | Meaning                                                                                                   |
| ---------------------- | --------------------------------------------------------------------------------------------------------- |
| `income`             | Received in the period: `gross` payments, `refunds`, `net` = gross − refunds, `payments_count`          |
| `previous_period`    | The same for the same number of days just before; `growth_percent` compares the two (`null` if the previous `net` was 0) |
| `all_time`           | Every payment ever                                                                                        |
| `mrr`                | Monthly recurring revenue now: current paid subscriptions of active businesses that have not ended; a yearly price counts 1/12 |
| `arr`                | `mrr` × 12                                                                                                |
| `paying_businesses`, `arpa` | Businesses counted in MRR, and MRR per business                                                    |
| `outstanding`        | Open invoices: what is still owed, and how much of it is past the due date                               |
| `upcoming_renewals`  | Paid subscriptions ending within `renewal_days`, at today's plan price (first 20 in `items`)             |
| `discounts`          | Coupon discounts on invoices issued in the period, and the top 5 coupons                                  |
| `by_plan`, `by_method` | Net income in the period per plan and per payment method                                               |
| `monthly`            | Gross, refunds and net per month                                                                          |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {
    "currency": {"code": "INR", "name": "Indian Rupee", "symbol": "₹"},
    "period": {"date_from": "2026-11-01", "date_to": "2026-11-17"},
    "income": {"gross": "28288.20", "refunds": "990.00", "net": "27298.20", "payments_count": 4},
    "previous_period": {"date_from": "2026-10-15", "date_to": "2026-10-31", "gross": "0.00", "refunds": "0.00", "net": "0.00", "payments_count": 0},
    "growth_percent": null,
    "all_time": {"gross": "28288.20", "refunds": "990.00", "net": "27298.20", "payments_count": 4},
    "mrr": "3498.00",
    "arr": "41976.00",
    "paying_businesses": 2,
    "arpa": "1749.00",
    "outstanding": {"amount": "0.00", "invoices": 0, "overdue_amount": "0.00", "overdue_invoices": 0},
    "upcoming_renewals": {
      "days": 30,
      "count": 2,
      "expected_amount": "3498.00",
      "items": [
        {
          "business_id": "9e71fd2a-bf30-4f7f-8c37-b451e476e68f",
          "business_name": "Spice Route",
          "plan_name": "Business",
          "billing_cycle": "monthly",
          "end_date": "2026-12-16T19:14:34.290935Z",
          "expected_amount": "2499.00"
        }
      ]
    },
    "discounts": {"total": "199.80", "invoices": 1, "top_coupons": [{"code": "DIWALI20", "uses": 1, "discount": "199.80"}]},
    "by_plan": [
      {"plan_id": "387854d5-c1cb-42df-aa50-6f97cb745f17", "plan_name": "Business", "billing_cycle": "yearly", "net": "24000.00"}
    ],
    "by_method": [
      {"method": "BANK_TRANSFER", "method_display": "Bank transfer (NEFT/IMPS/RTGS)", "net": "24000.00"},
      {"method": "UPI", "method_display": "UPI", "net": "3298.20"}
    ],
    "monthly": [
      {"month": "2026-10", "gross": "0.00", "refunds": "0.00", "net": "0.00"},
      {"month": "2026-11", "gross": "28288.20", "refunds": "990.00", "net": "27298.20"}
    ]
  }
}
```

(`items`, `by_plan` and `monthly` are shortened; `monthly` always has `months` entries.)

### Export Payments (CSV)

`GET /api/admin/revenue/export/?date_from=2026-11-01&date_to=2026-11-30` · **Who:** Super admin

Every payment and refund received in the period as a CSV download (`Content-Type: text/csv`), oldest first, for accounting. Times are in the platform time zone. `Signed amount` is negative for refunds, so its sum is the net income.

**Response** `200`:

```text
Date,Type,Invoice,Business,Plan,Method,Reference,Amount,Signed amount,Currency,Recorded by,Note
2026-11-17 00:44,Payment,INV-2026-00001,Spice Route,Starter,UPI,UPI/431245678901,799.20,799.20,INR,admin@stokogen.com,
2026-11-17 00:44,Payment,INV-2026-00002,Tandoor House,Business,Bank transfer (NEFT/IMPS/RTGS),NEFT N123456789,10000.00,10000.00,INR,admin@stokogen.com,First instalment
2026-11-17 00:44,Refund,INV-2026-00002,Tandoor House,Business,Bank transfer (NEFT/IMPS/RTGS),NEFT R555,990.00,-990.00,INR,admin@stokogen.com,Goodwill for outage
```

### Customer Overview

`GET /api/admin/overview/?date_from=2026-11-01&date_to=2026-11-17` · **Who:** Super admin

| Field                 | Meaning                                                                                                    |
| --------------------- | ---------------------------------------------------------------------------------------------------------- |
| `businesses`        | Businesses by subscription status now; `active` is split into `active_paid` and `trial`                  |
| `signups`           | New businesses in the period, and per month                                                                |
| `trials`            | Trials started in the period: how many later became paid (`converted`), are still running, and `conversion_rate` = converted ÷ finished trials (%) |
| `churn`             | Businesses whose last paid subscription's grace period ended in the period without paying again; `churn_rate` = churned ÷ paying at the period start (%) |
| `movements`         | Paid subscriptions started in the period: `new`, `renewals` (same plan), `upgrades` / `downgrades` (higher / lower monthly value than the previous paid plan), `switches`; with the MRR gained and lost |
| `plan_distribution` | Businesses with full access now, per plan: paying and on a trial                                          |
| `at_risk`           | Paid plans ending within 7 days, businesses in grace, and active businesses with no order for `inactive_days` (14) |
| `upsell`            | Paying businesses using 80% or more of a plan limit (first 20)                                             |

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {
    "period": {"date_from": "2026-11-01", "date_to": "2026-11-17"},
    "businesses": {"total": 2, "active_paid": 2, "trial": 0, "grace": 0, "expired": 0, "suspended": 0, "no_subscription": 0},
    "signups": {"in_period": 2, "monthly": [{"month": "2026-10", "count": 0}, {"month": "2026-11", "count": 2}]},
    "trials": {"started": 0, "converted": 0, "still_running": 0, "conversion_rate": null},
    "churn": {"paying_at_start": 0, "churned": 0, "churned_mrr": "0.00", "churn_rate": null},
    "movements": {"new": 2, "renewals": 0, "upgrades": 1, "downgrades": 1, "switches": 0, "expansion_mrr": "1699.80", "contraction_mrr": "1083.50"},
    "plan_distribution": [
      {"plan_id": "417263a6-8980-4ebb-8575-8959097561e4", "plan_name": "Starter", "billing_cycle": "monthly", "paying": 1, "trial": 0},
      {"plan_id": "f2751ebe-1b67-4462-9251-f2751e45c71c", "plan_name": "Business", "billing_cycle": "monthly", "paying": 1, "trial": 0}
    ],
    "at_risk": {"expiring_soon": [], "in_grace": [], "inactive": [], "inactive_days": 14},
    "upsell": []
  }
}
```

List rows look like this:

```json
{"business_id": "9e71fd2a-bf30-4f7f-8c37-b451e476e68f", "business_name": "Spice Route", "plan_name": "Starter", "end_date": "2026-11-20T10:00:00Z"}
```

`in_grace` rows add `grace_ends_at`, `inactive` rows have `last_order_at` (or `null`), and `upsell` rows have `plan_name` and `limits`: `[{"code": "branches", "label": "Branches", "used": 2, "limit": 2}]`.

### Business Insights

`GET /api/admin/businesses/{id}/insights/` · **Who:** Super admin

Everything about one business on one screen: owner, subscription state, plan usage, billing totals, activity and the latest audit entries.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {
    "business": {
      "id": "9e71fd2a-bf30-4f7f-8c37-b451e476e68f",
      "name": "Spice Route",
      "email": "hello@spiceroute.in",
      "phone_number": "9845000001",
      "is_active": true,
      "suspension_reason": null,
      "suspended_at": null,
      "joined_date": "2026-11-16T19:14:31.939185Z",
      "currency": "INR"
    },
    "owner": {"id": "63c72af4-6f0c-47d5-a5c7-20b77244e15f", "email": "owner@spiceroute.in", "last_login": null, "must_change_password": false},
    "subscription": {
      "status": "active",
      "plan_name": "Business",
      "is_trial": false,
      "end_date": "2026-12-16T19:14:34.290935Z",
      "grace_ends_at": "2026-12-21T19:14:34.290935Z",
      "days_left": 29,
      "read_only": false,
      "suspension_reason": null,
      "plan_id": "f2751ebe-1b67-4462-9251-f2751e45c71c",
      "billing_cycle": "monthly",
      "mrr": "2499.00"
    },
    "usage": [
      {"code": "branches", "label": "Branches", "period": "total", "used": 1, "limit": null, "remaining": null, "reached": false}
    ],
    "billing": {
      "currency": {"code": "INR", "name": "Indian Rupee", "symbol": "₹"},
      "total_billed": "3298.20",
      "total_paid": "3298.20",
      "outstanding": "0.00",
      "last_payment": {"amount": "2499.00", "method": "UPI", "paid_at": "2026-11-16T19:14:34.287784Z", "invoice_number": "INV-2026-00003"},
      "trials_granted": 0,
      "recent_invoices": [
        {
          "id": "5fccf209-dda6-4833-9c1c-473a56848e1c",
          "number": "INV-2026-00003",
          "status": "PAID",
          "total_amount": "2499.00",
          "balance_due": "0.00",
          "issued_at": "2026-11-16T19:14:34.219136Z",
          "due_date": "2026-11-24"
        }
      ]
    },
    "activity": {"branches": 1, "staff": 0, "customers": 0, "orders_total": 0, "orders_last_30_days": 0, "last_order_at": null},
    "recent_activity": [
      {"action": "PAYMENT_RECORDED", "summary": "Recorded 2499.00 INR for INV-2026-00003", "actor_email": "admin@stokogen.com", "created_at": "2026-11-16T19:14:34.289012Z"}
    ]
  }
}
```

`usage` has one row per limit type, like [Plan Usage](#plan-usage). `total_billed` and `total_paid` leave out void invoices; `total_paid` is after refunds.

## Invoices and Payments

What businesses owe Stokogen and what they have paid. There is no payment gateway: businesses pay by UPI, bank transfer, cash and so on, and a super admin records each payment here. Income in the [dashboard](#super-admin-dashboard) comes only from these records.

How invoices are created:

| When                                                                              | `kind`           | Subscription                                   |
| --------------------------------------------------------------------------------- | ---------------- | ---------------------------------------------- |
| [Change Business Subscription](#change-business-subscription)                     | `SUBSCRIPTION` | Starts at once; the invoice can be paid later  |
| [Register Business Admin](#register-business-admin) with `plan_id`              | `SUBSCRIPTION` | Starts at once; the invoice can be paid later  |
| [Request a Plan](#request-a-plan) by the business                                 | `PLAN_REQUEST` | Starts **when the invoice is fully paid**      |

Free trials create no invoice. Invoices are numbered `INV-<year>-<5 digits>` across the platform. The due date is `invoice_due_days` after issue (platform setting, default 7). An invoice with a total of `0.00` (e.g. a 100% coupon) is `PAID` at once.

| `status`          | Meaning                                                                          |
| ------------------- | -------------------------------------------------------------------------------- |
| `UNPAID`          | Nothing paid yet                                                                 |
| `PARTIALLY_PAID`  | Some paid; `balance_due` is the rest                                           |
| `PAID`            | Fully paid. A partial refund keeps it `PAID` (refunds lower income, they do not create a debt) |
| `REFUNDED`        | Everything paid was refunded                                                     |
| `VOID`            | Cancelled before any payment (a mistake, or a cancelled or rejected plan request) |

Owners get emails when an invoice is issued, when a payment or refund is recorded, and as payment reminders (see `send_invoice_reminders` in SUPER_ADMIN_GUIDE.md). Super admins get an email for every new plan request.

### Invoice object

`amount_paid` and `amount_refunded` are totals of the payment rows; `net_paid` = paid − refunded; `balance_due` = total − paid (0 for `VOID` and `REFUNDED`). `is_overdue` is true for an open invoice past its `due_date`. `payments` lists payments and refunds, newest first. `period_start`/`period_end` are the billed subscription period (`null` for a plan request until it is paid).

```json
{
  "id": "0363ec7b-ae41-4caf-b207-f6962dfa0e4e",
  "number": "INV-2026-00002",
  "kind": "SUBSCRIPTION",
  "status": "PAID",
  "business": {"id": "6a79626e-d606-40e2-a965-66b287c15495", "name": "Tandoor House", "email": "hello@tandoorhouse.in", "owner_email": "owner@tandoorhouse.in"},
  "plan": {"id": "387854d5-c1cb-42df-aa50-6f97cb745f17", "name": "Business", "billing_cycle": "yearly"},
  "coupon_code": null,
  "subscription_id": "d184e260-9b39-44d8-a419-b384926552e6",
  "billing_cycle": "yearly",
  "period_start": "2026-11-16T19:14:34.028446Z",
  "period_end": "2027-11-16T19:14:34.028446Z",
  "original_amount": "24990.00",
  "discount_amount": "0.00",
  "total_amount": "24990.00",
  "amount_paid": "24990.00",
  "amount_refunded": "990.00",
  "net_paid": "24000.00",
  "balance_due": "0.00",
  "currency": "INR",
  "currency_symbol": "₹",
  "issued_at": "2026-11-16T19:14:34.030222Z",
  "due_date": "2026-11-24",
  "is_overdue": false,
  "paid_at": "2026-11-16T19:14:34.088624Z",
  "note": "",
  "void_reason": "",
  "payments": [
    {
      "id": "a1dfee2a-2a44-44f5-b7c0-9972ab4a987a",
      "kind": "REFUND",
      "amount": "990.00",
      "method": "BANK_TRANSFER",
      "method_display": "Bank transfer (NEFT/IMPS/RTGS)",
      "reference": "NEFT R555",
      "paid_at": "2026-11-16T19:14:34.115249Z",
      "note": "Goodwill for outage"
    },
    {
      "id": "dd62b109-7eb6-4fdb-bdbf-920264b8d1b5",
      "kind": "PAYMENT",
      "amount": "14990.00",
      "method": "BANK_TRANSFER",
      "method_display": "Bank transfer (NEFT/IMPS/RTGS)",
      "reference": "NEFT N123456799",
      "paid_at": "2026-11-16T19:14:34.088624Z",
      "note": ""
    },
    {
      "id": "1498431a-7052-4a4d-9879-238c716aef22",
      "kind": "PAYMENT",
      "amount": "10000.00",
      "method": "BANK_TRANSFER",
      "method_display": "Bank transfer (NEFT/IMPS/RTGS)",
      "reference": "NEFT N123456789",
      "paid_at": "2026-11-16T19:14:34.059870Z",
      "note": "First instalment"
    }
  ],
  "created_by": {"id": "9ad63775-3b7b-4ed5-8ad4-325b421d113a", "email": "admin@stokogen.com"},
  "created_at": "2026-11-16T19:14:34.032114Z",
  "updated_at": "2026-11-16T19:14:34.116479Z"
}
```

Payment methods: `UPI`, `BANK_TRANSFER` (NEFT/IMPS/RTGS), `CASH`, `CARD`, `CHEQUE`, `OTHER`.

### List Invoices

`GET /api/admin/invoices/` · **Who:** Super admin

Paginated [invoice objects](#invoice-object), newest first.

| Parameter                 | Meaning                                                                   |
| ------------------------- | ------------------------------------------------------------------------- |
| `status`                | One or more, comma-separated: `UNPAID,PARTIALLY_PAID` (`400` for unknown) |
| `kind`                  | `SUBSCRIPTION` or `PLAN_REQUEST`                                      |
| `business_id`           | One business                                                              |
| `overdue=true`          | Open invoices past their due date                                         |
| `date_from`, `date_to` | Issued in this range (platform time zone)                                 |
| `search`                | Invoice number, business name or owner email                             |
| `ordering`              | `issued_at`, `due_date`, `total_amount`, `number` (prefix `-` for descending) |

Plan requests waiting for payment: `?kind=PLAN_REQUEST&status=UNPAID`.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 5,
  "total_pages": 5,
  "current_page": 1,
  "next": "http://testserver/api/admin/invoices/?page=2&page_size=1",
  "previous": null,
  "data": [{"id": "6c19161c-ca7b-4119-9a95-6f695a6d71ed", "number": "INV-2026-00005", "…": "Invoice object"}]
}
```

### Get Invoice

`GET /api/admin/invoices/{id}/` · **Who:** Super admin

**Response** `200`: `{"success": true, "message": "Data retrieved successfully", "data": {…Invoice object…}}`

### Record Payment

`POST /api/admin/invoices/{id}/payments/` · **Who:** Super admin

Records money received for an `UNPAID` or `PARTIALLY_PAID` invoice. Several payments can make up one invoice. When a `PLAN_REQUEST` invoice becomes fully paid, its subscription starts automatically (the response then has `subscription_id` and the period). The owner gets a receipt email.

| Field         | Required | Notes                                                       |
| ------------- | -------- | ----------------------------------------------------------- |
| `method`    | Yes      | See payment methods above                                   |
| `amount`    | No       | Default: the whole `balance_due`. Cannot be more than it. |
| `reference` | No       | UTR, UPI reference, cheque number… (max 100)               |
| `paid_at`   | No       | When it was received (default now; not in the future)      |
| `note`      | No       |                                                             |

Errors `400`: amount more than the balance; the invoice is `PAID`, `VOID` or `REFUNDED`.

**Request:**

```json
{"amount": "10000.00", "method": "BANK_TRANSFER", "reference": "NEFT N123456789", "note": "First instalment"}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Payment recorded",
  "data": {
    "id": "0363ec7b-ae41-4caf-b207-f6962dfa0e4e",
    "number": "INV-2026-00002",
    "status": "PARTIALLY_PAID",
    "total_amount": "24990.00",
    "amount_paid": "10000.00",
    "balance_due": "14990.00",
    "…": "Invoice object"
  }
}
```

Paying a plan request (`{"method": "UPI", "reference": "UPI/431245679999"}`) returns:

```json
{
  "success": true,
  "message": "Payment recorded",
  "data": {
    "id": "5fccf209-dda6-4833-9c1c-473a56848e1c",
    "number": "INV-2026-00003",
    "kind": "PLAN_REQUEST",
    "status": "PAID",
    "subscription_id": "9fc25b64-7a4a-4f01-8d43-51dc0b3b4c64",
    "period_start": "2026-11-16T19:14:34.290935Z",
    "period_end": "2026-12-16T19:14:34.290935Z",
    "amount_paid": "2499.00",
    "balance_due": "0.00",
    "…": "Invoice object"
  }
}
```

### Record Refund

`POST /api/admin/invoices/{id}/refunds/` · **Who:** Super admin

Records money given back. `amount` defaults to everything paid and cannot be more. `paid_at` (when the money went back) defaults to now and can be backdated, not set in the future; income reports count the refund on that date. Refunding everything makes the invoice `REFUNDED`; a partial refund keeps it `PAID`. `end_subscription: true` also ends the invoice's subscription now (the business becomes `expired`). The owner is emailed.

**Request:**

```json
{"amount": "990.00", "method": "BANK_TRANSFER", "reference": "NEFT R555", "paid_at": "2026-11-16T12:00:00Z", "note": "Goodwill for outage", "end_subscription": false}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Refund recorded",
  "data": {"id": "0363ec7b-ae41-4caf-b207-f6962dfa0e4e", "status": "PAID", "amount_paid": "24990.00", "amount_refunded": "990.00", "net_paid": "24000.00", "…": "Invoice object"}
}
```

### Void Invoice

`POST /api/admin/invoices/{id}/void/` · **Who:** Super admin

Cancels an `UNPAID` invoice with no payments (`400` otherwise: refund the payments instead). Voiding does **not** change the subscription; to fix a wrong plan, change the subscription again. Voiding a plan request rejects it.

**Request:**

```json
{"reason": "Wrong plan selected"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Invoice voided",
  "data": {"id": "6c19161c-ca7b-4119-9a95-6f695a6d71ed", "number": "INV-2026-00005", "status": "VOID", "balance_due": "0.00", "void_reason": "Wrong plan selected", "…": "Invoice object"}
}
```

### Email Invoice

`POST /api/admin/invoices/{id}/send/` · **Who:** Super admin

Emails an open invoice to the business owner again. `400` if it is not open or the owner has no email.

**Response** `200`:

```json
{"success": true, "message": "Invoice emailed", "data": {"sent_to": "owner@spiceroute.in"}}
```

### Print Invoice

`GET /api/admin/invoices/{id}/print/` · **Who:** Super admin

A branded, printable HTML invoice (`text/html`) with the company details and payment instructions from [platform settings](#platform-settings). Open it in a new tab (fetch with the `Authorization` header, then show the HTML); it has a "Print or save as PDF" button.

### List Payments

`GET /api/admin/payments/` · **Who:** Super admin

Every payment and refund on the platform, newest first. Filters: `kind` (`PAYMENT` or `REFUND`), `method`, `business_id`, `date_from`/`date_to` (received), `search` (reference, invoice number, business name), `ordering` (`paid_at`, `amount`).

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 5,
  "total_pages": 5,
  "current_page": 1,
  "next": "http://testserver/api/admin/payments/?page=2&page_size=1",
  "previous": null,
  "data": [
    {
      "id": "311786d8-29e1-428a-a4e8-fb7006578f4e",
      "invoice_id": "5fccf209-dda6-4833-9c1c-473a56848e1c",
      "invoice_number": "INV-2026-00003",
      "business": {"id": "9e71fd2a-bf30-4f7f-8c37-b451e476e68f", "name": "Spice Route", "email": "hello@spiceroute.in", "owner_email": "owner@spiceroute.in"},
      "kind": "PAYMENT",
      "amount": "2499.00",
      "method": "UPI",
      "method_display": "UPI",
      "reference": "UPI/431245679999",
      "paid_at": "2026-11-16T19:14:34.287784Z",
      "note": "",
      "recorded_by": {"id": "9ad63775-3b7b-4ed5-8ad4-325b421d113a", "email": "admin@stokogen.com"},
      "created_at": "2026-11-16T19:14:34.287992Z"
    }
  ]
}
```

## Business Billing

The business admin's side of billing: their invoices, requesting a plan (new, renewal, upgrade or downgrade), and how to pay. **Who:** Business admin only (staff get `403`). These endpoints keep working when the business is `expired`, so it can renew; not when it is `suspended`.

Flow: the business [requests a plan](#request-a-plan) → gets an invoice by email with the payment instructions → pays by UPI or bank transfer → a super admin [records the payment](#record-payment) → the plan starts and the owner gets a confirmation email.

### My Invoices

`GET /api/billing/invoices/` · **Who:** Business admin

The business's [invoices](#invoice-object), newest first. Filter with `status` (comma-separated).

**Response** `200`: paginated, like [List Invoices](#list-invoices).

### Get My Invoice

`GET /api/billing/invoices/{id}/` · **Who:** Business admin

**Response** `200`: `{"success": true, "message": "Data retrieved successfully", "data": {…Invoice object…}}`

### Print My Invoice

`GET /api/billing/invoices/{id}/print/` · **Who:** Business admin

Same printable HTML as [Print Invoice](#print-invoice).

### Request a Plan

`POST /api/billing/plan-requests/` · **Who:** Business admin

Creates a `PLAN_REQUEST` invoice. Nothing changes until it is fully paid; then the subscription starts like [Change Business Subscription](#change-business-subscription) (same plan, not ended: added after the current end date). The owner gets the invoice by email and super admins are notified. With a 100% coupon the plan starts at once.

Errors `400`: the `Trail` plan; an open plan request already exists (pay or cancel it first); unknown or unavailable coupon.

**Request:**

```json
{"plan_id": "f2751ebe-1b67-4462-9251-f2751e45c71c", "coupon_code": ""}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Plan requested",
  "data": {
    "id": "5fccf209-dda6-4833-9c1c-473a56848e1c",
    "number": "INV-2026-00003",
    "kind": "PLAN_REQUEST",
    "status": "UNPAID",
    "total_amount": "2499.00",
    "balance_due": "2499.00",
    "due_date": "2026-11-24",
    "subscription_id": null,
    "…": "Invoice object"
  }
}
```

Second request while one is open, `400`:

```json
{"plan_id": ["You already have an open plan request. Pay or cancel it first."]}
```

### Cancel Plan Request

`POST /api/billing/invoices/{id}/cancel/` · **Who:** Business admin

Cancels an unpaid plan request (it becomes `VOID`). Other invoices cannot be cancelled here (`400`).

**Response** `200`:

```json
{
  "success": true,
  "message": "Plan request cancelled",
  "data": {"id": "46b18d17-2adf-438f-8173-717dc41d4f12", "number": "INV-2026-00004", "kind": "PLAN_REQUEST", "status": "VOID", "void_reason": "Cancelled by the business.", "…": "Invoice object"}
}
```

### Check a Coupon

`POST /api/billing/coupons/validate/` · **Who:** Business admin

Shows the discount a coupon gives on a plan before [requesting it](#request-a-plan). Works while the business is `expired`. Only the coupon's public details are returned (no usage counts or limits). Errors `400`: `{"code": ["Coupon not found."]}`, `{"code": ["Coupon is not available for this plan."]}` (expired, used up, or not for this plan), or the `Trail` plan (`plan_id`). Super admins keep using [Validate Coupon](#validate-coupon).

**Request:**

```json
{"code": "DIWALI20", "plan_id": "f2751ebe-1b67-4462-9251-f2751e45c71c"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Coupon is valid for this plan",
  "data": {
    "coupon": {"code": "DIWALI20", "description": null, "discount_type": "percentage", "discount_value": "20.00", "valid_until": null},
    "plan": {"id": "f2751ebe-1b67-4462-9251-f2751e45c71c", "name": "Business", "billing_cycle": "monthly", "price": "2499.00"},
    "currency": {"code": "INR", "name": "Indian Rupee", "symbol": "₹"},
    "discount_amount": "499.80",
    "final_price": "1999.20"
  }
}
```

### Payment Information

`GET /api/billing/payment-info/` · **Who:** Business admin

How to pay Stokogen, from [platform settings](#platform-settings). Show `payment_instructions` (keep its line breaks) next to unpaid invoices.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {
    "currency": {"code": "INR", "name": "Indian Rupee", "symbol": "₹"},
    "company_name": "Stokogen Technologies Pvt Ltd",
    "company_address": "Koramangala, Bengaluru 560034",
    "company_email": "billing@stokogen.com",
    "company_phone": "+91 80 4000 0000",
    "tax_id": "29ABCDE1234F1Z5",
    "payment_instructions": "UPI: stokogen@icici\nBank: ICICI Bank, A/C 001234567890, IFSC ICIC0000012",
    "invoice_due_days": 7
  }
}
```

## Platform Administration

Super admin tools for accounts, settings, the audit log and other super admins. **Who:** Super admin only. Every action here (and plan, coupon, trial, subscription, invoice and payment changes) is written to the [audit log](#list-audit-log).

### Extend Subscription

`POST /api/admin/businesses/{id}/extend/` · **Who:** Super admin

Adds free days to the business's current subscription or trial, e.g. to make up for an outage. No invoice. If it has already ended, the days count from now. The owner is emailed. `400` if the business has no current subscription.

**Request:**

```json
{"days": 7, "reason": "Compensation for the 10 Nov outage"}
```

`days`: 1–365. `reason` is optional and included in the email.

**Response** `200`:

```json
{
  "success": true,
  "message": "Added 7 days",
  "data": {
    "subscription_id": "9fc25b64-7a4a-4f01-8d43-51dc0b3b4c64",
    "old_end_date": "2026-12-16T19:14:34.290935Z",
    "end_date": "2026-12-23T19:14:34.290935Z",
    "days_added": 7
  }
}
```

### Suspend Business

`POST /api/admin/businesses/{id}/suspend/` · **Who:** Super admin

Makes the business read-only with a reason. The reason is shown to the business (`subscription.suspension_reason` in [Current User](#current-user) and in `402` messages) and emailed to the owner. `400` if already suspended.

**Request:**

```json
{"reason": "Chargeback on invoice INV-2026-00002"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Business suspended",
  "data": {
    "id": "6a79626e-d606-40e2-a965-66b287c15495",
    "is_active": false,
    "suspension_reason": "Chargeback on invoice INV-2026-00002",
    "suspended_at": "2026-11-16T19:14:34.567496Z"
  }
}
```

A write by the suspended business then returns `402`:

```json
{"detail": "This business is suspended. Data is read-only; contact support. Reason: Chargeback on invoice INV-2026-00002"}
```

### Reactivate Business

`POST /api/admin/businesses/{id}/reactivate/` · **Who:** Super admin

Ends a suspension and clears the reason; the owner is emailed. `400` if not suspended.

**Response** `200`:

```json
{"success": true, "message": "Business reactivated", "data": {"id": "6a79626e-d606-40e2-a965-66b287c15495", "is_active": true}}
```

### Resend Login Details

`POST /api/admin/businesses/{id}/resend-login/` · **Who:** Super admin

Gives the business owner a new temporary password and emails it (same email as at sign-up). Their old password and sessions stop working, and they must set a new password after signing in. `400` if the owner has no email.

**Response** `200`:

```json
{"success": true, "message": "Login details sent", "data": {"sent_to": "owner@tandoorhouse.in"}}
```

### Platform Settings

`GET /api/admin/settings/` · **Who:** Super admin

Each number is either set here or `null`/`""` meaning "use the server default" from `.env`. `effective` shows the values actually used.

| Field                      | Server default (`.env`)               | Used for                                                      |
| -------------------------- | --------------------------------------- | ------------------------------------------------------------- |
| `trial_default_days`     | `TRIAL_DEFAULT_DAYS` (14)             | [Grant Free Trial](#grant-free-trial) without `days`         |
| `trial_max_days`         | `TRIAL_MAX_DAYS` (90)                 | Longest trial                                                 |
| `grace_days`             | `SUBSCRIPTION_GRACE_DAYS` (3)         | Full access after a paid plan ends                            |
| `reminder_days`          | `SUBSCRIPTION_REMINDER_DAYS` (7,3,1)  | Days before the end date for subscription reminder emails     |
| `invoice_due_days`       | `INVOICE_DUE_DAYS` (7)                | Due date of new invoices                                       |
| `invoice_reminder_days`  | `INVOICE_REMINDER_DAYS` (3,0,-3,-7)   | Payment reminders: days before (+), on (0), after (−) the due date |
| `company_name`, `company_address`, `company_email`, `company_phone`, `tax_id` | — | Shown on invoices (`tax_id` as GSTIN) |
| `payment_instructions`   | —                                     | How to pay (UPI ID, bank account); on invoices, emails and [Payment Information](#payment-information) |

### Update Platform Settings

`PATCH /api/admin/settings/` · **Who:** Super admin

Send only what changes. `null` (numbers) or `""` (day lists) goes back to the server default. Day lists are comma-separated whole numbers. `400` if `trial_default_days` would be more than `trial_max_days`.

**Request:**

```json
{
  "company_name": "Stokogen Technologies Pvt Ltd",
  "company_address": "Koramangala, Bengaluru 560034",
  "company_email": "billing@stokogen.com",
  "company_phone": "+91 80 4000 0000",
  "tax_id": "29ABCDE1234F1Z5",
  "payment_instructions": "UPI: stokogen@icici\nBank: ICICI Bank, A/C 001234567890, IFSC ICIC0000012",
  "grace_days": 5,
  "invoice_reminder_days": "3,0,-3,-7"
}
```

**Response** `200` (same shape as `GET`):

```json
{
  "success": true,
  "message": "Settings updated",
  "data": {
    "trial_default_days": null,
    "trial_max_days": null,
    "grace_days": 5,
    "reminder_days": "",
    "invoice_due_days": null,
    "invoice_reminder_days": "3,0,-3,-7",
    "company_name": "Stokogen Technologies Pvt Ltd",
    "company_address": "Koramangala, Bengaluru 560034",
    "company_email": "billing@stokogen.com",
    "company_phone": "+91 80 4000 0000",
    "tax_id": "29ABCDE1234F1Z5",
    "payment_instructions": "UPI: stokogen@icici\nBank: ICICI Bank, A/C 001234567890, IFSC ICIC0000012",
    "currency": {"code": "INR", "name": "Indian Rupee", "symbol": "₹"},
    "effective": {
      "trial_default_days": 14,
      "trial_max_days": 90,
      "grace_days": 5,
      "reminder_days": [7, 3, 1],
      "invoice_due_days": 7,
      "invoice_reminder_days": [3, 0, -3, -7]
    },
    "updated_by": {"id": "9ad63775-3b7b-4ed5-8ad4-325b421d113a", "email": "admin@stokogen.com"},
    "updated_at": "2026-11-16T19:14:33.476624Z"
  }
}
```

### List Audit Log

`GET /api/admin/audit-logs/` · **Who:** Super admin

Who did what, newest first. Read-only. Filters: `action` (comma-separated codes), `business_id`, `date_from`/`date_to`, `search` (summary, actor email, business name). `details` holds extra data per action (amounts, reasons, old and new end dates…). Plan requests and cancellations are logged with the business owner as the actor; the invoice of a public sign-up has an empty `actor_email`.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "count": 21,
  "total_pages": 11,
  "current_page": 1,
  "next": "http://testserver/api/admin/audit-logs/?page=2&page_size=2",
  "previous": null,
  "data": [
    {
      "id": "17cb6853-57ff-471e-9788-5a9c4a22b133",
      "action": "ANNOUNCEMENT_DELETED",
      "action_display": "Announcement deleted",
      "summary": "Announcement deleted: Scheduled maintenance on Sunday",
      "actor_email": "admin@stokogen.com",
      "business": null,
      "target_type": "Announcement",
      "target_id": "56e8f02c-922e-40c2-817c-1c7ba52c9c45",
      "details": {},
      "created_at": "2026-11-16T19:14:35.335855Z"
    }
  ]
}
```

### Audit Log Actions

`GET /api/admin/audit-logs/actions/` · **Who:** Super admin

Every `action` code with its label, for a filter dropdown: `TRIAL_GRANTED`, `SUBSCRIPTION_CHANGED`, `SUBSCRIPTION_EXTENDED`, `BUSINESS_SUSPENDED`, `BUSINESS_REACTIVATED`, `LOGIN_DETAILS_RESENT`, `INVOICE_CREATED`, `INVOICE_VOIDED`, `PAYMENT_RECORDED`, `REFUND_RECORDED`, `PLAN_REQUESTED`, `PLAN_REQUEST_CANCELLED`, `PLAN_CREATED`, `PLAN_UPDATED`, `PLAN_DELETED`, `COUPON_CREATED`, `COUPON_UPDATED`, `COUPON_DELETED`, `SETTINGS_UPDATED`, `ANNOUNCEMENT_CREATED`, `ANNOUNCEMENT_UPDATED`, `ANNOUNCEMENT_DELETED`, `SUPER_ADMIN_CREATED`, `SUPER_ADMIN_DEACTIVATED`, `SUPER_ADMIN_REACTIVATED`.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": [{"code": "TRIAL_GRANTED", "label": "Trial granted"}, {"code": "SUBSCRIPTION_CHANGED", "label": "Subscription changed"}]
}
```

### List Super Admins

`GET /api/admin/super-admins/` · **Who:** Super admin

Add one with [Register Super Admin](#register-super-admin).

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
    {"id": "9ad63775-3b7b-4ed5-8ad4-325b421d113a", "email": "admin@stokogen.com", "is_active": true, "last_login": null, "date_joined": "2026-11-16T19:14:31.935790Z"},
    {"id": "5f2c1810-82a3-4b21-9e7e-5e7167afe1c0", "email": "ops@stokogen.com", "is_active": true, "last_login": null, "date_joined": "2026-11-16T19:14:31.937415Z"}
  ]
}
```

### Deactivate Super Admin

`POST /api/admin/super-admins/{id}/deactivate/` · **Who:** Super admin

The account can no longer sign in, and its current tokens stop working. You cannot deactivate yourself or the last active super admin (`400`).

**Response** `200`:

```json
{
  "success": true,
  "message": "Super admin deactivated",
  "data": {"id": "5f2c1810-82a3-4b21-9e7e-5e7167afe1c0", "email": "ops@stokogen.com", "is_active": false, "last_login": null, "date_joined": "2026-11-16T19:14:31.937415Z"}
}
```

Deactivating yourself, `400`:

```json
{"detail": "You cannot deactivate your own account."}
```

### Reactivate Super Admin

`POST /api/admin/super-admins/{id}/reactivate/` · **Who:** Super admin

**Response** `200`: same shape as Deactivate, with `"is_active": true` and `"message": "Super admin reactivated"`.

## Announcements

Notices from the platform to businesses: maintenance, new features, account messages. Super admins manage them; everyone signed in reads the live ones.

| Field          | Notes                                                                                     |
| -------------- | ----------------------------------------------------------------------------------------- |
| `level`      | `INFO` (default), `WARNING`, `CRITICAL`; use it for the banner colour                  |
| `audience`   | `ALL` (default) or `SELECTED` (then `business_ids` is required)                       |
| `starts_at`  | Default now. Can be in the future to schedule it                                          |
| `ends_at`    | Optional; must be after `starts_at`. After it the announcement is no longer shown        |
| `send_email` | Also email it to the owners of the active businesses in the audience, once (sent in batches of `ANNOUNCEMENT_EMAIL_BATCH_SIZE`). Turning it on later in an update sends it then. `emailed_at` records when |

### Create Announcement

`POST /api/admin/announcements/` · **Who:** Super admin

**Request:**

```json
{
  "title": "Scheduled maintenance on Sunday",
  "message": "Stokogen will be unavailable on Sunday 23 Nov from 2:00 to 3:00 AM IST.",
  "level": "WARNING",
  "audience": "ALL",
  "send_email": true
}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "56e8f02c-922e-40c2-817c-1c7ba52c9c45",
    "title": "Scheduled maintenance on Sunday",
    "message": "Stokogen will be unavailable on Sunday 23 Nov from 2:00 to 3:00 AM IST.",
    "level": "WARNING",
    "audience": "ALL",
    "business_ids": [],
    "starts_at": "2026-11-16T19:14:35.290427Z",
    "ends_at": null,
    "is_live": true,
    "send_email": true,
    "emailed_at": null,
    "created_by": {"id": "9ad63775-3b7b-4ed5-8ad4-325b421d113a", "email": "admin@stokogen.com"},
    "created_at": "2026-11-16T19:14:35.290647Z",
    "updated_at": "2026-11-16T19:14:35.290652Z"
  }
}
```

(`emailed_at` is filled in once the emails have gone out, in the background.) For selected businesses:

```json
{
  "title": "Your new branch limit",
  "message": "We raised your branch limit to 5.",
  "audience": "SELECTED",
  "business_ids": ["9e71fd2a-bf30-4f7f-8c37-b451e476e68f"],
  "ends_at": "2026-11-23T19:14:35.307344+00:00"
}
```

### List, Get, Update and Delete Announcements

`GET /api/admin/announcements/`, `GET|PUT|PATCH|DELETE /api/admin/announcements/{id}/` · **Who:** Super admin

The list is paginated, newest `starts_at` first, with `search` (title, message). Every announcement is listed, live or not; `is_live` says whether it is showing now.

`PATCH` request: `{"level": "CRITICAL"}`. Response `200` with the announcement. `DELETE` response `200`: `{"success": true, "message": "Deleted successfully", "data": []}`.

### Live Announcements

`GET /api/announcements/` · **Who:** Any signed-in user

Announcements showing now for the user's business (`ALL`, plus `SELECTED` ones that include it), newest first. Not paginated. Show them as a banner; super admins see every live one.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": [
    {
      "id": "1c5df392-0fda-4787-9c67-5e99bd413a6c",
      "title": "Your new branch limit",
      "message": "We raised your branch limit to 5.",
      "level": "INFO",
      "starts_at": "2026-11-16T19:14:35.311226Z",
      "ends_at": "2026-11-23T19:14:35.307344Z"
    },
    {
      "id": "56e8f02c-922e-40c2-817c-1c7ba52c9c45",
      "title": "Scheduled maintenance on Sunday",
      "message": "Stokogen will be unavailable on Sunday 23 Nov from 2:00 to 3:00 AM IST.",
      "level": "CRITICAL",
      "starts_at": "2026-11-16T19:14:35.290427Z",
      "ends_at": null
    }
  ]
}
```

## Branches

Business admins create and delete branches; managers can edit their own branch. All staff except waiters can read their branch. Super admins can read all.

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

| Field                                      | Required | Notes                                                                                                                    |
| ------------------------------------------ | -------- | ------------------------------------------------------------------------------------------------------------------------ |
| `name`                                   | Yes      |                                                                                                                          |
| `address`, `phone_number`, `map_url` | No       |                                                                                                                          |
| `opening_time`, `closing_time`         | No       | Branch local time. Reservations must fit inside (a branch open past midnight, e.g. 18:00–02:00, only checks the start). |
| `vat_tax_percentage`                     | No       | When set, order VAT is calculated by the server.                                                                         |
| `time_zone`                              | No       | IANA name; `""` uses the business zone.                                                                                |
| `branch_manager`                         | No       | Staff ID of an active `MANAGER` of the same business (`branch_manager_id` also works). `null` removes it.          |
| `status`                                 | No       | `active` (default) or `inactive`.                                                                                    |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "165e207a-a417-4943-8137-1660d4a8c85c",
    "name": "Gulshan Branch",
    "business": {"id": "0ef8c2f8-0222-4845-ad73-772e92045d8f", "name": "Demo Restaurant", "…": "Business object"},
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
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
    "created_at": "2026-10-21T22:46:22.801126Z",
    "updated_at": "2026-10-21T22:46:22.801136Z"
  }
}
```

### List Branches

`GET /api/branches/` · **Who:** Business admin, staff except waiters (own branch), super admin

Query parameters:

| Name         | Notes                                                 |
| ------------ | ----------------------------------------------------- |
| `search`   | Name, address, phone, business name.                  |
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
  "data": [{"id": "14b9da8b-eb92-48f6-a7a2-7c04c9cf8f4a", "…": "same fields as the Create Branch response"}]
}
```

### Get Branch

`GET /api/branches/{id}/` · **Who:** Business admin, staff except waiters (own branch), super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "165e207a-a417-4943-8137-1660d4a8c85c", "…": "same fields as the Create Branch response"}
}
```

### Update Branch (PATCH)

`PATCH /api/branches/{id}/` · **Who:** Business admin, manager (own branches)

Example: set the branch manager.

**Request:**

```json
{"branch_manager": "b4321589-4c6c-4300-975d-743911c2fd22"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "165e207a-a417-4943-8137-1660d4a8c85c",
    "branch_manager": {
      "id": "b4321589-4c6c-4300-975d-743911c2fd22",
      "user_id": "0fbfc1e6-679d-4e10-bfdb-4cc227fd0e7e",
      "full_name": "Mina Manager",
      "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
      "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
      "email": "manager@example.com",
      "phone": "01711111111",
      "join_date": "2026-10-22",
      "role": "MANAGER",
      "status": "active",
      "created_at": "2026-10-21T22:46:23.433848Z",
      "updated_at": "2026-10-21T22:46:23.433857Z"
    },
    "…": "same fields as the Create Branch response"
  }
}
```

### Update Branch (PUT)

`PUT /api/branches/{id}/` · **Who:** Business admin, manager (own branches)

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
    "id": "14b9da8b-eb92-48f6-a7a2-7c04c9cf8f4a",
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

Business admins and managers manage tables; cashiers can read them (for example to pick one for a dine-in order).

Table `status` in responses: `AVAILABLE`, `OCCUPIED` (an open dine-in order uses it) or `RESERVED` (a reservation holds it from 30 minutes before its start until its end). `RESERVED` is calculated, so it cannot be sent.

### Create Table

`POST /api/tables/` · **Who:** Business admin, manager (own branches)

Blocked by the plan `tables` limit.

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "table_number": "T1",
  "capacity": 4,
  "status": "AVAILABLE",
  "table_location": "Indoor"
}
```

| Field              | Required | Notes                                         |
| ------------------ | -------- | --------------------------------------------- |
| `branch_id`      | Yes      | A branch of your business.                    |
| `table_number`   | Yes      | Unique in the branch.                         |
| `capacity`       | Yes      |                                               |
| `status`         | No       | `AVAILABLE` (default) or `OCCUPIED`.      |
| `table_location` | No       | `Indoor` (default), `outdoor` or `VIP`. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "9f72e0be-61ba-4d3a-8958-caef095dedef",
    "branch": {"id": "165e207a-a417-4943-8137-1660d4a8c85c", "name": "Gulshan Branch", "…": "Branch object"},
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "table_number": "T1",
    "capacity": 4,
    "status": "AVAILABLE",
    "table_location": "Indoor",
    "created_at": "2026-10-21T22:46:37.526422Z",
    "updated_at": "2026-10-21T22:46:37.526432Z"
  }
}
```

### List Tables

`GET /api/tables/?branch_id=165e207a-a417-4943-8137-1660d4a8c85c` · **Who:** Business admin, manager, cashier, super admin

Query parameters:

| Name          | Notes                                                                       |
| ------------- | --------------------------------------------------------------------------- |
| `branch_id` | Filter by branch.                                                           |
| `search`    | Table number, branch, business.                                             |
| `ordering`  | `table_number`, `capacity`, `status`, `created_at`, `updated_at`. |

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
  "data": [{"id": "449fccf4-7afa-4b80-ac53-a0d5c460cf22", "…": "same fields as the Create Table response"}]
}
```

### Get Table

`GET /api/tables/{id}/` · **Who:** Business admin, manager, cashier, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "9f72e0be-61ba-4d3a-8958-caef095dedef", "…": "same fields as the Create Table response"}
}
```

### Update Table (PATCH)

`PATCH /api/tables/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{"capacity": 4}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {"id": "b116d309-3df0-4fc8-9ea9-d97eb9d509ea", "capacity": 4, "…": "same fields as the Create Table response"}
}
```

### Update Table (PUT)

`PUT /api/tables/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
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
    "id": "b116d309-3df0-4fc8-9ea9-d97eb9d509ea",
    "table_number": "T2",
    "capacity": 4,
    "status": "AVAILABLE",
    "table_location": "outdoor",
    "…": "same fields as the Create Table response"
  }
}
```

### Delete Table

`DELETE /api/tables/{id}/` · **Who:** Business admin, manager (own branches)

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Warehouses

Stores of a branch. Recipe stock for orders is taken from the branch's default sale warehouse (`is_default_sale_warehouse: true`; one per branch).

### Create Warehouse

`POST /api/warehouses/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "name": "Gulshan Main Store",
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "address": "42 Food Street, Dhaka",
  "phone_number": "01700000012",
  "warehouse_incharge_id": "7d41c250-26c6-456a-9843-d14e62623a37",
  "map_url": "https://maps.example.com/store",
  "is_default_sale_warehouse": true,
  "status": "active"
}
```

| Field                                      | Required | Notes                                                                          |
| ------------------------------------------ | -------- | ------------------------------------------------------------------------------ |
| `name`                                   | Yes      |                                                                                |
| `branch_id`                              | Yes      | A branch of your business.                                                     |
| `warehouse_incharge_id`                  | No       | An active `WAREHOUSE_INCHARGE` staff member of the same branch, or `null`. |
| `is_default_sale_warehouse`              | No       | Only one per branch.                                                           |
| `address`, `phone_number`, `map_url` | No       |                                                                                |
| `status`                                 | No       | `active` (default) or `inactive`.                                          |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "298d716c-c469-4b43-a898-ee57bb55664a",
    "name": "Gulshan Main Store",
    "branch": {"id": "165e207a-a417-4943-8137-1660d4a8c85c", "name": "Gulshan Branch", "…": "Branch object"},
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "address": "42 Food Street, Dhaka",
    "phone_number": "01700000012",
    "warehouse_incharge": {"id": "7d41c250-26c6-456a-9843-d14e62623a37", "full_name": "Shila Store", "…": "Staff object"},
    "map_url": "https://maps.example.com/store",
    "is_default_sale_warehouse": true,
    "status": "active",
    "created_at": "2026-10-21T22:46:37.598218Z",
    "updated_at": "2026-10-21T22:46:37.598229Z"
  }
}
```

### List Warehouses

`GET /api/warehouses/` · **Who:** Business admin, manager, inventory manager, warehouse incharge, super admin

Query parameters:

| Name                           | Notes                                                                                |
| ------------------------------ | ------------------------------------------------------------------------------------ |
| `branch_id`, `business_id` | Filters.                                                                             |
| `status`                     | `active` or `inactive`.                                                          |
| `is_default_sale_warehouse`  | `true` or `false`.                                                               |
| `search`                     | Name, address, phone, branch, incharge.                                              |
| `ordering`                   | `name`, `status`, `is_default_sale_warehouse`, `created_at`, `updated_at`. |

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
  "data": [{"id": "99078cb6-5dce-4c97-88e1-3d631a275ca1", "…": "same fields as the Create Warehouse response"}]
}
```

### Get Warehouse

`GET /api/warehouses/{id}/` · **Who:** Business admin, manager, inventory manager, warehouse incharge, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "298d716c-c469-4b43-a898-ee57bb55664a", "…": "same fields as the Create Warehouse response"}
}
```

### Update Warehouse (PATCH)

`PATCH /api/warehouses/{id}/` · **Who:** Business admin, manager (own branches)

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
    "id": "99078cb6-5dce-4c97-88e1-3d631a275ca1",
    "phone_number": "01700000013",
    "…": "same fields as the Create Warehouse response"
  }
}
```

### Update Warehouse (PUT)

`PUT /api/warehouses/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "name": "Airport Store",
  "branch_id": "14b9da8b-eb92-48f6-a7a2-7c04c9cf8f4a",
  "address": "Airport Road",
  "phone_number": "01700000013",
  "warehouse_incharge_id": "8d821006-904b-46af-b75e-f67b01afa4ab",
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
    "id": "99078cb6-5dce-4c97-88e1-3d631a275ca1",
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

`DELETE /api/warehouses/{id}/` · **Who:** Business admin, manager (own branches)

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Staff

Creating a staff member also creates their login (username = email, role = staff role) and emails them a temporary password.

Business admins manage all staff of the business; managers manage staff of their branches but cannot create or change business admin accounts. Super admins can read.

### Create Staff

`POST /api/staff/` · **Who:** Business admin, manager (own branches)

Blocked by the plan `staffs` limit.

**Request:**

```json
{
  "full_name": "Mina Manager",
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "email": "manager@example.com",
  "phone": "01711111111",
  "join_date": "2026-10-22",
  "role": "MANAGER",
  "status": "active"
}
```

| Field         | Required      | Notes                                                                                                                           |
| ------------- | ------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| `full_name` | Yes           |                                                                                                                                 |
| `email`     | Yes           | Unique; becomes the login.                                                                                                      |
| `branch_id` | Managers: yes | Must be a branch you manage.                                                                                                    |
| `phone`     | No            |                                                                                                                                 |
| `join_date` | Yes           | `YYYY-MM-DD`.                                                                                                                 |
| `role`      | No            | `MANAGER`, `CASHIER`, `WAITER` (default), `KITCHEN`, `INVENTORY_MANAGER`, `WAREHOUSE_INCHARGE`, `BUSINESS_ADMIN`. |
| `status`    | No            | `active` (default) or `inactive`. Inactive staff cannot log in.                                                             |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "b4321589-4c6c-4300-975d-743911c2fd22",
    "user_id": "0fbfc1e6-679d-4e10-bfdb-4cc227fd0e7e",
    "full_name": "Mina Manager",
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
    "email": "manager@example.com",
    "phone": "01711111111",
    "join_date": "2026-10-22",
    "role": "MANAGER",
    "status": "active",
    "created_at": "2026-10-21T22:46:23.433848Z",
    "updated_at": "2026-10-21T22:46:23.433857Z"
  }
}
```

### List Staff

`GET /api/staff/` · **Who:** Business admin, manager (own branches), super admin

Query parameters:

| Name                           | Notes                                                                               |
| ------------------------------ | ----------------------------------------------------------------------------------- |
| `branch_id`, `business_id` | Filters.                                                                            |
| `role`, `status`           | Filters.                                                                            |
| `search`                     | Name, email, phone, branch.                                                         |
| `ordering`                   | `full_name`, `join_date`, `role`, `status`, `created_at`, `updated_at`. |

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
  "data": [{"id": "9aaf01f3-7060-4e8d-9f84-85fbffcad629", "…": "same fields as the Create Staff response"}]
}
```

### Get Staff

`GET /api/staff/{id}/` · **Who:** Business admin, manager (own branches), super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "e97a96ea-7726-4784-aa4a-dd478f7b59c7", "…": "same fields as the Create Staff response"}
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
    "id": "9aaf01f3-7060-4e8d-9f84-85fbffcad629",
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
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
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
    "id": "9aaf01f3-7060-4e8d-9f84-85fbffcad629",
    "full_name": "Chumki Cashier",
    "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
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
  "staff_id": "e97a96ea-7726-4784-aa4a-dd478f7b59c7",
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "date": "2026-10-22",
  "start_time": "04:36",
  "end_time": "12:36",
  "break_minutes": 30,
  "note": "Lunch shift"
}
```

| Field                        | Required | Notes                                  |
| ---------------------------- | -------- | -------------------------------------- |
| `staff_id`                 | Yes      | An active staff member you manage.     |
| `branch_id`                | No       | Defaults to the staff member's branch. |
| `date`                     | Yes      | Local date.                            |
| `start_time`, `end_time` | Yes      | `HH:MM`.                             |
| `break_minutes`            | No       | Shorter than the shift.                |
| `note`                     | No       |                                        |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "d3bc4064-86fa-43fb-ad9e-918470fd3f20",
    "staff": {"id": "e97a96ea-7726-4784-aa4a-dd478f7b59c7", "full_name": "Wasim Waiter", "role": "WAITER"},
    "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
    "date": "2026-10-22",
    "start_time": "04:36:00",
    "end_time": "12:36:00",
    "break_minutes": 30,
    "note": "Lunch shift",
    "starts_at": "2026-10-22T04:36:00+06:00",
    "ends_at": "2026-10-22T12:36:00+06:00",
    "scheduled_minutes": 450,
    "created_at": "2026-10-21T22:46:37.656355Z",
    "updated_at": "2026-10-21T22:46:37.656364Z"
  }
}
```

### Create Shifts in Bulk

`POST /api/shifts/bulk/` · **Who:** Business admin, manager (own branches)

The same shift for each staff member on each date (up to 100 staff and 31 dates). All or nothing: if one fails, nothing is created and `400` lists each failure: `{"shifts": [{"staff_id": "…", "date": "…", "errors": {…}}]}`.

**Request:**

```json
{
  "staff_ids": ["e97a96ea-7726-4784-aa4a-dd478f7b59c7", "5ef78219-4a62-422c-80e3-4f2d592ca7cc"],
  "dates": ["2026-10-25", "2026-10-26"],
  "start_time": "09:00",
  "end_time": "17:00",
  "break_minutes": 60,
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c"
}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "4 shifts created",
  "data": [
    {
      "id": "96976b7a-a349-4f99-8388-9fd34f9b835c",
      "staff": {"id": "e97a96ea-7726-4784-aa4a-dd478f7b59c7", "full_name": "Wasim Waiter", "role": "WAITER"},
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

| Name                        | Notes           |
| --------------------------- | --------------- |
| `date_from`, `date_to`  | Local dates.    |
| `branch_id`, `staff_id` | Filters.        |
| `mine=true`               | Only my shifts. |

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
  "data": [{"id": "d3bc4064-86fa-43fb-ad9e-918470fd3f20", "…": "same fields as the Create Shift response"}]
}
```

### Get Shift

`GET /api/shifts/{id}/` · **Who:** Business admin, manager, staff (own), super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "d3bc4064-86fa-43fb-ad9e-918470fd3f20", "…": "same fields as the Create Shift response"}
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
    "id": "d3bc4064-86fa-43fb-ad9e-918470fd3f20",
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
  "staff_id": "5ef78219-4a62-422c-80e3-4f2d592ca7cc",
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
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
    "id": "bcb3def2-a991-4db1-a204-3eacba36711f",
    "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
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
    "id": "edc1bfa4-b2ca-49df-8e4f-05dff48f4080",
    "staff": {"id": "e97a96ea-7726-4784-aa4a-dd478f7b59c7", "full_name": "Wasim Waiter", "role": "WAITER"},
    "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
    "shift_id": "d3bc4064-86fa-43fb-ad9e-918470fd3f20",
    "clock_in": "2026-10-21T22:46:37.723724Z",
    "clock_out": null,
    "source": "SELF",
    "note": "Bus was late",
    "worked_minutes": 0,
    "late_minutes": 10,
    "left_early_minutes": 0,
    "is_open": true,
    "created_by": "waiter@example.com",
    "updated_by": "waiter@example.com",
    "created_at": "2026-10-21T22:46:37.726259Z",
    "updated_at": "2026-10-21T22:46:37.726265Z"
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
      "id": "edc1bfa4-b2ca-49df-8e4f-05dff48f4080",
      "staff": {"id": "e97a96ea-7726-4784-aa4a-dd478f7b59c7", "full_name": "Wasim Waiter", "role": "WAITER"},
      "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
      "shift_id": "d3bc4064-86fa-43fb-ad9e-918470fd3f20",
      "clock_in": "2026-10-21T22:46:37.723724Z",
      "clock_out": null,
      "source": "SELF",
      "note": "Bus was late",
      "worked_minutes": 0,
      "late_minutes": 10,
      "left_early_minutes": 0,
      "is_open": true,
      "created_by": "waiter@example.com",
      "updated_by": "waiter@example.com",
      "created_at": "2026-10-21T22:46:37.726259Z",
      "updated_at": "2026-10-21T22:46:37.726265Z"
    },
    "shift": {
      "id": "d3bc4064-86fa-43fb-ad9e-918470fd3f20",
      "staff": {"id": "e97a96ea-7726-4784-aa4a-dd478f7b59c7", "full_name": "Wasim Waiter", "role": "WAITER"},
      "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
      "date": "2026-10-22",
      "start_time": "04:36:00",
      "end_time": "12:36:00",
      "break_minutes": 30,
      "note": "Lunch shift, cover the terrace",
      "starts_at": "2026-10-22T04:36:00+06:00",
      "ends_at": "2026-10-22T12:36:00+06:00",
      "scheduled_minutes": 450,
      "created_at": "2026-10-21T22:46:37.656355Z",
      "updated_at": "2026-10-21T22:46:37.696963Z"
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
    "id": "edc1bfa4-b2ca-49df-8e4f-05dff48f4080",
    "clock_out": "2026-10-21T22:46:37.737792Z",
    "worked_minutes": 0,
    "left_early_minutes": 469,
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
  "staff_id": "5ef78219-4a62-422c-80e3-4f2d592ca7cc",
  "clock_in": "2026-10-20T22:46:14+00:00",
  "clock_out": "2026-10-21T06:46:14+00:00",
  "note": "Forgot to clock in"
}
```

| Field         | Required | Notes                                             |
| ------------- | -------- | ------------------------------------------------- |
| `staff_id`  | Yes      | A staff member you manage.                        |
| `clock_in`  | Yes      | Not in the future.                                |
| `clock_out` | No       | After `clock_in`. Empty = still on duty.        |
| `shift_id`  | No       | A shift of the same staff member.                 |
| `branch_id` | No       | Defaults to the shift's or staff member's branch. |
| `note`      | Yes      | Reason for the manual entry.                      |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "d56d86ea-483e-4ada-ab8b-f8ef831ac375",
    "source": "MANUAL",
    "clock_in": "2026-10-20T22:46:14Z",
    "clock_out": "2026-10-21T06:46:14Z",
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

| Name                        | Notes                                |
| --------------------------- | ------------------------------------ |
| `date_from` + `date_to` | Local clock-in dates, both together. |
| `branch_id`, `staff_id` | Filters.                             |
| `open=true`               | Only records still on duty.          |
| `mine=true`               | Only my records.                     |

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
  "data": [{"id": "edc1bfa4-b2ca-49df-8e4f-05dff48f4080", "…": "same fields as the Clock In response"}]
}
```

### Get Attendance

`GET /api/attendance/{id}/` · **Who:** Business admin, manager, staff (own), super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "d56d86ea-483e-4ada-ab8b-f8ef831ac375", "…": "same fields as the Clock In response"}
}
```

### Update Attendance (PATCH)

`PATCH /api/attendance/{id}/` · **Who:** Business admin, manager (own branches)

`note` is required on every change. `updated_by` shows who changed it.

**Request:**

```json
{"clock_out": "2026-10-21T07:46:14+00:00", "note": "Stayed late"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "d56d86ea-483e-4ada-ab8b-f8ef831ac375",
    "clock_out": "2026-10-21T07:46:14Z",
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
  "staff_id": "5ef78219-4a62-422c-80e3-4f2d592ca7cc",
  "clock_in": "2026-10-20T22:46:14+00:00",
  "clock_out": "2026-10-21T07:46:14+00:00",
  "note": "Stayed late"
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "d56d86ea-483e-4ada-ab8b-f8ef831ac375",
    "clock_in": "2026-10-20T22:46:14Z",
    "clock_out": "2026-10-21T07:46:14Z",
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
        "staff": {"id": "5ef78219-4a62-422c-80e3-4f2d592ca7cc", "full_name": "Kamal Cook", "role": "KITCHEN"},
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

Business admins and managers manage the menu; cashiers, kitchen staff and inventory managers can read it. Super admins can read all.

- Deletes are soft: deleted records disappear from lists and nested lists, and names/SKUs can be reused at once. Orders keep their own copy of names and prices.
- Unique (case-insensitive, only among records that are not deleted): menu item and variant `sku` per business; variant, addon and modifier group `name` per menu item; modifier option `name` per group; offer `code` per business.
- `slug` is generated from `name`; do not send it. `image` fields accept a file upload (`multipart/form-data`).
- `available_from`/`available_to` (category and item) limit when it can be ordered, in branch local time; a window like `22:00`–`02:00` crosses midnight. Only `available_from` means until midnight, only `available_to` means from midnight. Outside the window the order returns `400`, e.g. `{"items": "Burger is not served at this time. Serving hours 21:00-23:59, branch time now 17:39 (Asia/Dhaka)."}`.

### Create Menu Category

`POST /api/menu-categories/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "name": "Burgers",
  "description": "Beef and chicken burgers",
  "sort_order": 1,
  "is_active": true
}
```

| Field                                | Required | Notes                                       |
| ------------------------------------ | -------- | ------------------------------------------- |
| `branch_id`                        | Yes      |                                             |
| `name`                             | Yes      |                                             |
| `description`, `image`           | No       |                                             |
| `sort_order`                       | No       |                                             |
| `is_active`                        | No       | Inactive categories cannot be ordered from. |
| `available_from`, `available_to` | No       | `HH:MM:SS`.                               |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "5923da60-172e-4608-b99e-915b847aa84f",
    "branch": {"id": "165e207a-a417-4943-8137-1660d4a8c85c", "name": "Gulshan Branch", "…": "Branch object"},
    "name": "Burgers",
    "slug": "burgers",
    "image": null,
    "description": "Beef and chicken burgers",
    "sort_order": 1,
    "is_active": true,
    "available_from": null,
    "available_to": null,
    "created_at": "2026-10-21T22:46:37.804178Z",
    "updated_at": "2026-10-21T22:46:37.804188Z"
  }
}
```

### List Menu Categories

`GET /api/menu-categories/?branch_id=165e207a-a417-4943-8137-1660d4a8c85c` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

Query parameters:

| Name             | Notes                                                     |
| ---------------- | --------------------------------------------------------- |
| `branch_id`    | Filter.                                                   |
| `deleted=true` | Business admins and managers: deleted categories (trash). |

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
  "data": [{"id": "5923da60-172e-4608-b99e-915b847aa84f", "…": "same fields as the Create Menu Category response"}]
}
```

### Get Menu Category

`GET /api/menu-categories/{id}/` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "5923da60-172e-4608-b99e-915b847aa84f", "…": "same fields as the Create Menu Category response"}
}
```

### Update Menu Category (PATCH)

`PATCH /api/menu-categories/{id}/` · **Who:** Business admin, manager (own branches)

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
    "id": "5923da60-172e-4608-b99e-915b847aa84f",
    "description": "Grilled burgers",
    "…": "same fields as the Create Menu Category response"
  }
}
```

### Update Menu Category (PUT)

`PUT /api/menu-categories/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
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
    "id": "5923da60-172e-4608-b99e-915b847aa84f",
    "name": "Burgers",
    "description": "Grilled burgers",
    "sort_order": 1,
    "is_active": true,
    "…": "same fields as the Create Menu Category response"
  }
}
```

### Delete Menu Category

`DELETE /api/menu-categories/{id}/` · **Who:** Business admin, manager (own branches)

Its items are hidden too and come back with it.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Restore Menu Category

`POST /api/menu-categories/{id}/restore/` · **Who:** Business admin, manager (own branches)

Fails with `400` if an item's SKU has been reused since.

No request body.

**Response** `200`:

```json
{
  "success": true,
  "message": "Restored successfully",
  "data": {"id": "c53df149-ae81-4284-b7ba-a184b235601c", "…": "same fields as the Create Menu Category response"}
}
```

### Create Menu Item

`POST /api/menu-items/` · **Who:** Business admin, manager (own branches)

Blocked by the plan `products` limit. Add prices with [variants](#create-variant).

**Request:**

```json
{
  "category_id": "5923da60-172e-4608-b99e-915b847aa84f",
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

| Field                                      | Required | Notes                             |
| ------------------------------------------ | -------- | --------------------------------- |
| `category_id`                            | Yes      |                                   |
| `name`                                   | Yes      |                                   |
| `sku`                                    | Yes      | Unique in the business.           |
| `preparation_time`                       | No       | Minutes.                          |
| `description`, `image`, `sort_order` | No       |                                   |
| `is_available`                           | No       | `false` = sold out today.       |
| `is_active`                              | No       | `false` = hidden from ordering. |
| `is_featured`                            | No       |                                   |
| `available_from`, `available_to`       | No       | Ordering time window.             |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
    "category": {"id": "5923da60-172e-4608-b99e-915b847aa84f", "name": "Burgers", "…": "Menu Category object"},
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
    "created_at": "2026-10-21T22:46:37.840547Z",
    "updated_at": "2026-10-21T22:46:37.840558Z"
  }
}
```

### List Menu Items

`GET /api/menu-items/?branch_id=165e207a-a417-4943-8137-1660d4a8c85c` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

Query parameters:

| Name                           | Notes                   |
| ------------------------------ | ----------------------- |
| `branch_id`, `category_id` | Filters.                |
| `search`                     | Name, SKU, description. |
| `deleted=true`               | Business admins: trash. |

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
  "data": [{"id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5", "…": "same fields as the Create Menu Item response"}]
}
```

### Get Menu Item

`GET /api/menu-items/{id}/` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5", "…": "same fields as the Create Menu Item response"}
}
```

### Update Menu Item (PATCH)

`PATCH /api/menu-items/{id}/` · **Who:** Business admin, manager (own branches)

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
    "id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
    "preparation_time": 12,
    "…": "same fields as the Create Menu Item response"
  }
}
```

### Update Menu Item (PUT)

`PUT /api/menu-items/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "category_id": "5923da60-172e-4608-b99e-915b847aa84f",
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
    "id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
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

`DELETE /api/menu-items/{id}/` · **Who:** Business admin, manager (own branches)

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### List Deleted Menu Items (Trash)

`GET /api/menu-items/?deleted=true` · **Who:** Business admin, manager (own branches)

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
  "data": [{"id": "ab986548-d900-4dd6-9899-9d69b1238a69", "…": "same fields as the Create Menu Item response"}]
}
```

### Restore Menu Item

`POST /api/menu-items/{id}/restore/` · **Who:** Business admin, manager (own branches)

Fails with `400` when its category is deleted (`Restore the category first.`), its SKU was reused, or the `products` limit is reached.

No request body.

**Response** `200`:

```json
{
  "success": true,
  "message": "Restored successfully",
  "data": {
    "id": "ab986548-d900-4dd6-9899-9d69b1238a69",
    "name": "Mango Lassi",
    "sku": "DRK-LASSI",
    "…": "same fields as the Create Menu Item response"
  }
}
```

### Create Variant

`POST /api/menu-item-variants/` · **Who:** Business admin, manager (own branches)

A menu item is ordered as one of its variants (size, portion).

**Request:**

```json
{
  "food_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
  "name": "Regular",
  "sku": "BRG-CLASSIC-R",
  "base_price": "350.00",
  "is_available": true,
  "is_default": true,
  "sort_order": 1
}
```

| Field                            | Required | Notes                                                                |
| -------------------------------- | -------- | -------------------------------------------------------------------- |
| `food_item_id`                 | Yes      | Menu item.                                                           |
| `name`                         | Yes      |                                                                      |
| `sku`                          | Yes      | Unique in the business.                                              |
| `base_price`                   | Yes      |                                                                      |
| `discount_price`               | No       | `final_price` is `discount_price` when set, else `base_price`. |
| `is_default`                   | No       | Used when an order line has no `variant_id`.                       |
| `is_available`, `sort_order` | No       |                                                                      |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "a517fdc2-1be4-479d-9679-2b46841eca5a",
    "name": "Regular",
    "sku": "BRG-CLASSIC-R",
    "base_price": "350.00",
    "discount_price": null,
    "final_price": "350.00",
    "is_available": true,
    "is_default": true,
    "sort_order": 1,
    "created_at": "2026-10-21T22:46:37.850485Z",
    "updated_at": "2026-10-21T22:46:37.850497Z"
  }
}
```

### List Variants

`GET /api/menu-item-variants/?food_item_id=24ffede7-44d0-47a4-b91b-bb8e6e5446a5` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

Query parameters:

| Name             | Notes                |
| ---------------- | -------------------- |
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
  "data": [{"id": "a517fdc2-1be4-479d-9679-2b46841eca5a", "…": "same fields as the Create Variant response"}]
}
```

### Get Variant

`GET /api/menu-item-variants/{id}/` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "a517fdc2-1be4-479d-9679-2b46841eca5a", "…": "same fields as the Create Variant response"}
}
```

### Update Variant (PATCH)

`PATCH /api/menu-item-variants/{id}/` · **Who:** Business admin, manager (own branches)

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
    "id": "d0f957b6-588c-4bcb-b811-e6848f425fcb",
    "discount_price": "470.00",
    "…": "same fields as the Create Variant response"
  }
}
```

### Update Variant (PUT)

`PUT /api/menu-item-variants/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "food_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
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
    "id": "d0f957b6-588c-4bcb-b811-e6848f425fcb",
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

`DELETE /api/menu-item-variants/{id}/` · **Who:** Business admin, manager (own branches)

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Addon

`POST /api/menu-item-addons/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "food_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
  "name": "Extra Cheese",
  "price": "40.00",
  "max_quantity": 2,
  "sort_order": 1
}
```

| Field                                              | Required | Notes |
| -------------------------------------------------- | -------- | ----- |
| `food_item_id`                                   | Yes      |       |
| `name`                                           | Yes      |       |
| `price`                                          | Yes      |       |
| `max_quantity`, `is_available`, `sort_order` | No       |       |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "89a27cb4-e0f1-4143-a3d3-e973db136e9b",
    "name": "Extra Cheese",
    "price": "40.00",
    "max_quantity": 2,
    "is_available": true,
    "sort_order": 1,
    "created_at": "2026-10-21T22:46:37.860066Z",
    "updated_at": "2026-10-21T22:46:37.860078Z"
  }
}
```

### List Addons

`GET /api/menu-item-addons/?food_item_id=24ffede7-44d0-47a4-b91b-bb8e6e5446a5` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

Query parameters:

| Name             | Notes                |
| ---------------- | -------------------- |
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
  "data": [{"id": "89a27cb4-e0f1-4143-a3d3-e973db136e9b", "…": "same fields as the Create Addon response"}]
}
```

### Get Addon

`GET /api/menu-item-addons/{id}/` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "89a27cb4-e0f1-4143-a3d3-e973db136e9b", "…": "same fields as the Create Addon response"}
}
```

### Update Addon (PATCH)

`PATCH /api/menu-item-addons/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{"price": "45.00"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {"id": "89a27cb4-e0f1-4143-a3d3-e973db136e9b", "price": "45.00", "…": "same fields as the Create Addon response"}
}
```

### Update Addon (PUT)

`PUT /api/menu-item-addons/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "food_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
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
    "id": "89a27cb4-e0f1-4143-a3d3-e973db136e9b",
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

`DELETE /api/menu-item-addons/{id}/` · **Who:** Business admin, manager (own branches)

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Modifier Group

`POST /api/modifier-groups/` · **Who:** Business admin, manager (own branches)

Choices for an item, e.g. spice level.

**Request:**

```json
{
  "food_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
  "name": "Spice level",
  "is_required": true,
  "min_select": 1,
  "max_select": 1,
  "sort_order": 1
}
```

| Field                          | Required | Notes                                                                   |
| ------------------------------ | -------- | ----------------------------------------------------------------------- |
| `food_item_id`               | Yes      |                                                                         |
| `name`                       | Yes      |                                                                         |
| `is_required`                | No       | At least one option must be chosen (defaults are used if none is sent). |
| `min_select`, `max_select` | No       | `max_select: 0` = no limit. `min_select` ≤ `max_select`.         |
| `sort_order`                 | No       |                                                                         |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "a5891493-1dac-4f55-9bfa-c54cd04c96e4",
    "name": "Spice level",
    "is_required": true,
    "min_select": 1,
    "max_select": 1,
    "sort_order": 1,
    "options": [],
    "created_at": "2026-10-21T22:46:37.864610Z",
    "updated_at": "2026-10-21T22:46:37.864621Z"
  }
}
```

### List Modifier Groups

`GET /api/modifier-groups/?food_item_id=24ffede7-44d0-47a4-b91b-bb8e6e5446a5` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

Query parameters:

| Name             | Notes   |
| ---------------- | ------- |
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
  "data": [{"id": "a5891493-1dac-4f55-9bfa-c54cd04c96e4", "…": "same fields as the Create Modifier Group response"}]
}
```

### Get Modifier Group

`GET /api/modifier-groups/{id}/` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "a5891493-1dac-4f55-9bfa-c54cd04c96e4", "…": "same fields as the Create Modifier Group response"}
}
```

### Update Modifier Group (PATCH)

`PATCH /api/modifier-groups/{id}/` · **Who:** Business admin, manager (own branches)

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
    "id": "a5891493-1dac-4f55-9bfa-c54cd04c96e4",
    "sort_order": 2,
    "…": "same fields as the Create Modifier Group response"
  }
}
```

### Update Modifier Group (PUT)

`PUT /api/modifier-groups/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "food_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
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
    "id": "a5891493-1dac-4f55-9bfa-c54cd04c96e4",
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

`DELETE /api/modifier-groups/{id}/` · **Who:** Business admin, manager (own branches)

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Modifier Option

`POST /api/modifier-options/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "group_id": "a5891493-1dac-4f55-9bfa-c54cd04c96e4",
  "name": "Medium",
  "extra_price": "0.00",
  "is_default": true,
  "sort_order": 1
}
```

| Field                            | Required | Notes                                                                |
| -------------------------------- | -------- | -------------------------------------------------------------------- |
| `group_id`                     | Yes      |                                                                      |
| `name`                         | Yes      |                                                                      |
| `extra_price`                  | No       | Added to the line price.                                             |
| `is_default`                   | No       | Chosen automatically when the group is required and nothing is sent. |
| `is_available`, `sort_order` | No       |                                                                      |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "696398aa-f8c3-40ec-81a7-4f3a8cf48228",
    "name": "Medium",
    "extra_price": "0.00",
    "is_default": true,
    "is_available": true,
    "sort_order": 1,
    "created_at": "2026-10-21T22:46:37.870357Z",
    "updated_at": "2026-10-21T22:46:37.870369Z"
  }
}
```

### List Modifier Options

`GET /api/modifier-options/?group_id=a5891493-1dac-4f55-9bfa-c54cd04c96e4` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

Query parameters:

| Name         | Notes   |
| ------------ | ------- |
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
  "data": [{"id": "696398aa-f8c3-40ec-81a7-4f3a8cf48228", "…": "same fields as the Create Modifier Option response"}]
}
```

### Get Modifier Option

`GET /api/modifier-options/{id}/` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "696398aa-f8c3-40ec-81a7-4f3a8cf48228", "…": "same fields as the Create Modifier Option response"}
}
```

### Update Modifier Option (PATCH)

`PATCH /api/modifier-options/{id}/` · **Who:** Business admin, manager (own branches)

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
    "id": "86fd067f-7f09-4703-8452-7608b6d97207",
    "extra_price": "15.00",
    "…": "same fields as the Create Modifier Option response"
  }
}
```

### Update Modifier Option (PUT)

`PUT /api/modifier-options/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "group_id": "a5891493-1dac-4f55-9bfa-c54cd04c96e4",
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
    "id": "86fd067f-7f09-4703-8452-7608b6d97207",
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

`DELETE /api/modifier-options/{id}/` · **Who:** Business admin, manager (own branches)

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Combo Meal

`POST /api/combo-meals/` · **Who:** Business admin, manager (own branches)

A set of items sold for `combo_price`. Add the items with [Create Combo Item](#create-combo-item).

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "name": "Burger Meal",
  "description": "Classic burger with a cola",
  "combo_price": "380.00",
  "is_available": true,
  "is_active": true,
  "is_featured": false,
  "valid_from": "2026-10-20T22:46:14.952970+00:00",
  "valid_to": "2027-01-19T22:46:14.952970+00:00",
  "sort_order": 1
}
```

| Field                                                                                        | Required | Notes                              |
| -------------------------------------------------------------------------------------------- | -------- | ---------------------------------- |
| `branch_id`                                                                                | Yes      |                                    |
| `name`                                                                                     | Yes      |                                    |
| `combo_price`                                                                              | Yes      |                                    |
| `valid_from`, `valid_to`                                                                 | No       | Orderable only inside this window. |
| `is_available`, `is_active`, `is_featured`, `description`, `image`, `sort_order` | No       |                                    |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "7dca1ad2-976f-43d0-8475-0b2681aa8ab0",
    "branch": {"id": "165e207a-a417-4943-8137-1660d4a8c85c", "name": "Gulshan Branch", "…": "Branch object"},
    "name": "Burger Meal",
    "slug": "burger-meal",
    "description": "Classic burger with a cola",
    "image": null,
    "combo_price": "380.00",
    "is_available": true,
    "is_active": true,
    "is_featured": false,
    "valid_from": "2026-10-20T22:46:14.952970Z",
    "valid_to": "2027-01-19T22:46:14.952970Z",
    "sort_order": 1,
    "items": [],
    "created_at": "2026-10-21T22:46:38.024186Z",
    "updated_at": "2026-10-21T22:46:38.024197Z"
  }
}
```

### List Combo Meals

`GET /api/combo-meals/?branch_id=165e207a-a417-4943-8137-1660d4a8c85c` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

Query parameters:

| Name             | Notes                   |
| ---------------- | ----------------------- |
| `branch_id`    | Filter.                 |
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
  "data": [{"id": "7dca1ad2-976f-43d0-8475-0b2681aa8ab0", "…": "same fields as the Create Combo Meal response"}]
}
```

### Get Combo Meal

`GET /api/combo-meals/{id}/` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "7dca1ad2-976f-43d0-8475-0b2681aa8ab0", "…": "same fields as the Create Combo Meal response"}
}
```

### Update Combo Meal (PATCH)

`PATCH /api/combo-meals/{id}/` · **Who:** Business admin, manager (own branches)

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
    "id": "7dca1ad2-976f-43d0-8475-0b2681aa8ab0",
    "combo_price": "370.00",
    "…": "same fields as the Create Combo Meal response"
  }
}
```

### Update Combo Meal (PUT)

`PUT /api/combo-meals/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "name": "Burger Meal",
  "description": "Classic burger with a cola",
  "combo_price": "380.00",
  "is_available": true,
  "is_active": true,
  "is_featured": false,
  "valid_from": "2026-10-20T22:46:14.952970+00:00",
  "valid_to": "2027-01-19T22:46:14.952970+00:00",
  "sort_order": 1
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "7dca1ad2-976f-43d0-8475-0b2681aa8ab0",
    "name": "Burger Meal",
    "description": "Classic burger with a cola",
    "combo_price": "380.00",
    "is_available": true,
    "is_active": true,
    "is_featured": false,
    "valid_from": "2026-10-20T22:46:14.952970Z",
    "valid_to": "2027-01-19T22:46:14.952970Z",
    "sort_order": 1,
    "…": "same fields as the Create Combo Meal response"
  }
}
```

### Delete Combo Meal

`DELETE /api/combo-meals/{id}/` · **Who:** Business admin, manager (own branches)

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Restore Combo Meal

`POST /api/combo-meals/{id}/restore/` · **Who:** Business admin, manager (own branches)

No request body.

**Response** `200`:

```json
{
  "success": true,
  "message": "Restored successfully",
  "data": {"id": "4463c8a1-8b94-45fa-aef5-613438c0dafd", "…": "same fields as the Create Combo Meal response"}
}
```

### Create Combo Item

`POST /api/combo-items/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "combo_id": "7dca1ad2-976f-43d0-8475-0b2681aa8ab0",
  "menu_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
  "variant_id": "a517fdc2-1be4-479d-9679-2b46841eca5a",
  "quantity": 1
}
```

| Field            | Required | Notes                     |
| ---------------- | -------- | ------------------------- |
| `combo_id`     | Yes      |                           |
| `menu_item_id` | Yes      | Same branch as the combo. |
| `variant_id`   | No       | A variant of that item.   |
| `quantity`     | No       | Default 1.                |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "2e78257d-6f81-421b-bae5-4085f6fe53dc",
    "quantity": 1,
    "is_swappable": false,
    "sort_order": 0,
    "created_at": "2026-10-21T22:46:38.034639Z",
    "updated_at": "2026-10-21T22:46:38.034651Z"
  }
}
```

### List Combo Items

`GET /api/combo-items/?combo_id=7dca1ad2-976f-43d0-8475-0b2681aa8ab0` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

Query parameters:

| Name         | Notes   |
| ------------ | ------- |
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
      "id": "2e78257d-6f81-421b-bae5-4085f6fe53dc",
      "menu_item": {"id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5", "name": "Classic Beef Burger", "…": "Menu Item object"},
      "variant": {
        "id": "a517fdc2-1be4-479d-9679-2b46841eca5a",
        "name": "Regular",
        "sku": "BRG-CLASSIC-R",
        "base_price": "350.00",
        "discount_price": null,
        "final_price": "350.00",
        "is_available": true,
        "is_default": true,
        "sort_order": 1,
        "created_at": "2026-10-21T22:46:37.850485Z",
        "updated_at": "2026-10-21T22:46:37.850497Z"
      },
      "quantity": 1,
      "is_swappable": false,
      "sort_order": 0,
      "created_at": "2026-10-21T22:46:38.034639Z",
      "updated_at": "2026-10-21T22:46:38.034651Z"
    }
  ]
}
```

### Get Combo Item

`GET /api/combo-items/{id}/` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "2e78257d-6f81-421b-bae5-4085f6fe53dc", "…": "same fields as the List Combo Items response"}
}
```

### Update Combo Item (PATCH)

`PATCH /api/combo-items/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{"quantity": 2}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {"id": "ec6dc171-f213-44b7-8563-868f94c7b344", "quantity": 2, "…": "same fields as the Create Combo Item response"}
}
```

### Update Combo Item (PUT)

`PUT /api/combo-items/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "combo_id": "7dca1ad2-976f-43d0-8475-0b2681aa8ab0",
  "menu_item_id": "17939b30-6c4d-4caf-ae81-4436770c3e82",
  "variant_id": "8d87c529-4781-4ad3-88e2-06b2825c9a1f",
  "quantity": 1
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {"id": "ec6dc171-f213-44b7-8563-868f94c7b344", "quantity": 1, "…": "same fields as the Create Combo Item response"}
}
```

### Delete Combo Item

`DELETE /api/combo-items/{id}/` · **Who:** Business admin, manager (own branches)

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Offer

`POST /api/offers/` · **Who:** Business admin, manager (own branches)

Applied to an order with `offer_code` or `offer_id` (see [Create Order](#create-order)).

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "title": "Burger Week",
  "code": "BURGER10",
  "discount_type": "percent",
  "discount_value": "10.00",
  "min_order_amount": "300.00",
  "max_discount": "100.00",
  "applies_to_item_ids": [],
  "applies_to_category_ids": ["5923da60-172e-4608-b99e-915b847aa84f"],
  "start_at": "2026-10-20T22:46:14.952970+00:00",
  "end_at": "2026-11-20T22:46:14.952970+00:00",
  "is_active": true
}
```

| Field                                                | Required | Notes                                                    |
| ---------------------------------------------------- | -------- | -------------------------------------------------------- |
| `branch_id`                                        | Yes      |                                                          |
| `title`                                            | Yes      |                                                          |
| `code`                                             | No       | Unique in the business.                                  |
| `discount_type`                                    | Yes      | `percent` or `flat`.                                 |
| `discount_value`                                   | Yes      |                                                          |
| `min_order_amount`                                 | No       | Checked against the order subtotal.                      |
| `max_discount`                                     | No       | Cap for `percent` offers.                              |
| `applies_to_item_ids`, `applies_to_category_ids` | No       | Restrict to these items/categories. Empty = whole order. |
| `start_at`, `end_at`                             | Yes      |                                                          |
| `is_active`                                        | No       |                                                          |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "a4cafe41-0018-4d15-a28d-b1e4438daef0",
    "branch": {"id": "165e207a-a417-4943-8137-1660d4a8c85c", "name": "Gulshan Branch", "…": "Branch object"},
    "title": "Burger Week",
    "code": "BURGER10",
    "discount_type": "percent",
    "discount_value": "10.00",
    "min_order_amount": "300.00",
    "max_discount": "100.00",
    "applies_to_items": [],
    "applies_to_categories": [{"id": "5923da60-172e-4608-b99e-915b847aa84f", "name": "Burgers", "…": "Menu Category object"}],
    "start_at": "2026-10-20T22:46:14.952970Z",
    "end_at": "2026-11-20T22:46:14.952970Z",
    "is_active": true,
    "created_at": "2026-10-21T22:46:38.240596Z",
    "updated_at": "2026-10-21T22:46:38.240607Z"
  }
}
```

### List Offers

`GET /api/offers/?branch_id=165e207a-a417-4943-8137-1660d4a8c85c` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

Query parameters:

| Name          | Notes   |
| ------------- | ------- |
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
  "data": [{"id": "a4cafe41-0018-4d15-a28d-b1e4438daef0", "…": "same fields as the Create Offer response"}]
}
```

### Get Offer

`GET /api/offers/{id}/` · **Who:** Business admin, manager, cashier, kitchen, inventory manager, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "a4cafe41-0018-4d15-a28d-b1e4438daef0", "…": "same fields as the Create Offer response"}
}
```

### Update Offer (PATCH)

`PATCH /api/offers/{id}/` · **Who:** Business admin, manager (own branches)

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
    "id": "a4cafe41-0018-4d15-a28d-b1e4438daef0",
    "max_discount": "120.00",
    "…": "same fields as the Create Offer response"
  }
}
```

### Update Offer (PUT)

`PUT /api/offers/{id}/` · **Who:** Business admin, manager (own branches)

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "title": "Burger Week",
  "code": "BURGER10",
  "discount_type": "percent",
  "discount_value": "10.00",
  "min_order_amount": "300.00",
  "max_discount": "100.00",
  "applies_to_item_ids": [],
  "applies_to_category_ids": ["5923da60-172e-4608-b99e-915b847aa84f"],
  "start_at": "2026-10-20T22:46:14.952970+00:00",
  "end_at": "2026-11-20T22:46:14.952970+00:00",
  "is_active": true
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "a4cafe41-0018-4d15-a28d-b1e4438daef0",
    "title": "Burger Week",
    "code": "BURGER10",
    "discount_type": "percent",
    "discount_value": "10.00",
    "min_order_amount": "300.00",
    "max_discount": "100.00",
    "start_at": "2026-10-20T22:46:14.952970Z",
    "end_at": "2026-11-20T22:46:14.952970Z",
    "is_active": true,
    "…": "same fields as the Create Offer response"
  }
}
```

### Delete Offer

`DELETE /api/offers/{id}/` · **Who:** Business admin, manager (own branches)

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Inventory

Ingredients, purchasing and stock. Business admins, managers and inventory managers use all of it; warehouse incharges do the warehouse work (stock, goods received, adjustments, consumption, wastage, transfers) and can read ingredients and purchase orders. Staff only see their own branches. Super admins can read.

- Stock is per warehouse. Every change is recorded as a [stock movement](#list-stock-movements).
- Orders take recipe ingredients from the branch's default sale warehouse automatically (`SALE`), and give them back when items are cancelled, edited or the order is deleted (`SALE_RETURN`). If stock is short the order fails with `400` `{"items": ["Insufficient stock for: Beef mince (needs 0.300, available 0.100)."]}`.
- Goods received, consumption, wastage and stock adjustments cannot be edited or deleted; completed transfers cannot be changed. Correct mistakes with a [stock adjustment](#create-stock-adjustment).
- When stock drops to an ingredient's `reorder_level`, the owner, branch manager and warehouse incharge get one email.
- Numbers are generated per business and day: `PUR-…`, `GRN-…`, `TRF-…`, `SPY-…`.

### Create Ingredient Unit

`POST /api/ingredient-units/` · **Who:** Business admin, manager, inventory manager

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
    "id": "0488deb3-463e-4cab-8b68-6d3e0cd67168",
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "name": "Kilogram",
    "short_name": "kg",
    "status": "active",
    "created_at": "2026-10-21T22:46:38.431074Z",
    "updated_at": "2026-10-21T22:46:38.431085Z"
  }
}
```

### List Ingredient Units

`GET /api/ingredient-units/` · **Who:** Read: business admin, manager, inventory manager, warehouse incharge. Change: not warehouse incharge.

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
  "data": [{"id": "0488deb3-463e-4cab-8b68-6d3e0cd67168", "…": "same fields as the Create Ingredient Unit response"}]
}
```

### Get Ingredient Unit

`GET /api/ingredient-units/{id}/` · **Who:** Read: business admin, manager, inventory manager, warehouse incharge. Change: not warehouse incharge.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "0488deb3-463e-4cab-8b68-6d3e0cd67168", "…": "same fields as the Create Ingredient Unit response"}
}
```

### Update Ingredient Unit (PATCH)

`PATCH /api/ingredient-units/{id}/` · **Who:** Business admin, manager, inventory manager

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
    "id": "11ee5fa0-b7a6-4682-8da6-bab62dde4acf",
    "name": "Pieces",
    "…": "same fields as the Create Ingredient Unit response"
  }
}
```

### Update Ingredient Unit (PUT)

`PUT /api/ingredient-units/{id}/` · **Who:** Business admin, manager, inventory manager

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
    "id": "11ee5fa0-b7a6-4682-8da6-bab62dde4acf",
    "name": "Piece",
    "short_name": "pc",
    "status": "active",
    "…": "same fields as the Create Ingredient Unit response"
  }
}
```

### Delete Ingredient Unit

`DELETE /api/ingredient-units/{id}/` · **Who:** Business admin, manager, inventory manager

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Supplier

`POST /api/suppliers/` · **Who:** Business admin, manager, inventory manager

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
    "id": "2dd4fdf8-4ea8-473a-a43d-a761ad198589",
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "name": "Fresh Meat Co.",
    "contact_person": "Rahim",
    "email": "meat@example.com",
    "phone": "01900000001",
    "address": "Kawran Bazar, Dhaka",
    "tax_number": "BIN-123",
    "opening_balance": "0.00",
    "current_balance": "0.00",
    "status": "active",
    "created_at": "2026-10-21T22:46:38.460705Z",
    "updated_at": "2026-10-21T22:46:38.460716Z"
  }
}
```

### List Suppliers

`GET /api/suppliers/` · **Who:** Business admin, manager, inventory manager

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
  "data": [{"id": "2dd4fdf8-4ea8-473a-a43d-a761ad198589", "…": "same fields as the Create Supplier response"}]
}
```

### Get Supplier

`GET /api/suppliers/{id}/` · **Who:** Business admin, manager, inventory manager

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "2dd4fdf8-4ea8-473a-a43d-a761ad198589", "…": "same fields as the Create Supplier response"}
}
```

### Update Supplier (PATCH)

`PATCH /api/suppliers/{id}/` · **Who:** Business admin, manager, inventory manager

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
    "id": "2dd4fdf8-4ea8-473a-a43d-a761ad198589",
    "phone": "01900000002",
    "…": "same fields as the Create Supplier response"
  }
}
```

### Update Supplier (PUT)

`PUT /api/suppliers/{id}/` · **Who:** Business admin, manager, inventory manager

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
    "id": "2dd4fdf8-4ea8-473a-a43d-a761ad198589",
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

`DELETE /api/suppliers/{id}/` · **Who:** Business admin, manager, inventory manager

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
    "supplier": {"id": "2dd4fdf8-4ea8-473a-a43d-a761ad198589", "name": "Fresh Meat Co."},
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
        "purchase_order_id": "41d3bc79-5c7b-44bd-b1b7-5c2798f01d72",
        "debit": "9600.00",
        "credit": "0.00",
        "balance": "9600.00"
      }
    ]
  }
}
```

### Create Ingredient Category

`POST /api/ingredient-categories/` · **Who:** Business admin, manager, inventory manager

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
    "id": "fa758d99-aca8-480f-9004-04b8f83863ef",
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "name": "Meat",
    "description": "Fresh and frozen meat",
    "status": "active",
    "created_at": "2026-10-21T22:46:38.491102Z",
    "updated_at": "2026-10-21T22:46:38.491113Z"
  }
}
```

### List Ingredient Categories

`GET /api/ingredient-categories/` · **Who:** Read: business admin, manager, inventory manager, warehouse incharge. Change: not warehouse incharge.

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
  "data": [{"id": "fa758d99-aca8-480f-9004-04b8f83863ef", "…": "same fields as the Create Ingredient Category response"}]
}
```

### Get Ingredient Category

`GET /api/ingredient-categories/{id}/` · **Who:** Read: business admin, manager, inventory manager, warehouse incharge. Change: not warehouse incharge.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "fa758d99-aca8-480f-9004-04b8f83863ef", "…": "same fields as the Create Ingredient Category response"}
}
```

### Update Ingredient Category (PATCH)

`PATCH /api/ingredient-categories/{id}/` · **Who:** Business admin, manager, inventory manager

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
    "id": "fa758d99-aca8-480f-9004-04b8f83863ef",
    "description": "Beef and chicken",
    "…": "same fields as the Create Ingredient Category response"
  }
}
```

### Update Ingredient Category (PUT)

`PUT /api/ingredient-categories/{id}/` · **Who:** Business admin, manager, inventory manager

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
    "id": "fa758d99-aca8-480f-9004-04b8f83863ef",
    "name": "Meat",
    "description": "Beef and chicken",
    "status": "active",
    "…": "same fields as the Create Ingredient Category response"
  }
}
```

### Delete Ingredient Category

`DELETE /api/ingredient-categories/{id}/` · **Who:** Business admin, manager, inventory manager

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Ingredient

`POST /api/ingredients/` · **Who:** Business admin, manager, inventory manager

**Request:**

```json
{
  "category_id": "fa758d99-aca8-480f-9004-04b8f83863ef",
  "unit_id": "0488deb3-463e-4cab-8b68-6d3e0cd67168",
  "name": "Beef mince",
  "sku": "ING-BEEF",
  "cost_per_unit": "800.00",
  "reorder_level": "2.000",
  "is_perishable": true,
  "status": "active"
}
```

| Field                         | Required | Notes                                     |
| ----------------------------- | -------- | ----------------------------------------- |
| `category_id`, `unit_id`  | Yes      |                                           |
| `name`                      | Yes      |                                           |
| `sku`                       | Yes      | Unique in the business.                   |
| `cost_per_unit`             | No       | Used when stock is added without a price. |
| `reorder_level`             | No       | Low-stock threshold; `0` = never low.   |
| `is_perishable`, `status` | No       |                                           |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "39198fba-b11e-45c0-862b-b3edfe80285f",
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "category_id": "fa758d99-aca8-480f-9004-04b8f83863ef",
    "unit": {
      "id": "0488deb3-463e-4cab-8b68-6d3e0cd67168",
      "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
      "name": "Kilogram",
      "short_name": "kg",
      "status": "active",
      "created_at": "2026-10-21T22:46:38.431074Z",
      "updated_at": "2026-10-21T22:46:38.431085Z"
    },
    "unit_id": "0488deb3-463e-4cab-8b68-6d3e0cd67168",
    "name": "Beef mince",
    "sku": "ING-BEEF",
    "cost_per_unit": "800.00",
    "reorder_level": "2.000",
    "is_perishable": true,
    "status": "active",
    "created_at": "2026-10-21T22:46:38.515101Z",
    "updated_at": "2026-10-21T22:46:38.515112Z"
  }
}
```

### List Ingredients

`GET /api/ingredients/` · **Who:** Read: business admin, manager, inventory manager, warehouse incharge. Change: not warehouse incharge.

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
  "data": [{"id": "39198fba-b11e-45c0-862b-b3edfe80285f", "…": "same fields as the Create Ingredient response"}]
}
```

### Get Ingredient

`GET /api/ingredients/{id}/` · **Who:** Read: business admin, manager, inventory manager, warehouse incharge. Change: not warehouse incharge.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "39198fba-b11e-45c0-862b-b3edfe80285f", "…": "same fields as the Create Ingredient response"}
}
```

### Update Ingredient (PATCH)

`PATCH /api/ingredients/{id}/` · **Who:** Business admin, manager, inventory manager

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
    "id": "9bc0f57c-8338-4219-a7e5-95d2f7ec4f91",
    "reorder_level": "30.000",
    "…": "same fields as the Create Ingredient response"
  }
}
```

### Update Ingredient (PUT)

`PUT /api/ingredients/{id}/` · **Who:** Business admin, manager, inventory manager

**Request:**

```json
{
  "category_id": "fa758d99-aca8-480f-9004-04b8f83863ef",
  "unit_id": "11ee5fa0-b7a6-4682-8da6-bab62dde4acf",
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
    "id": "9bc0f57c-8338-4219-a7e5-95d2f7ec4f91",
    "category_id": "fa758d99-aca8-480f-9004-04b8f83863ef",
    "unit_id": "11ee5fa0-b7a6-4682-8da6-bab62dde4acf",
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

`DELETE /api/ingredients/{id}/` · **Who:** Business admin, manager, inventory manager

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Recipe Ingredient

`POST /api/recipe-ingredients/` · **Who:** Business admin, manager, inventory manager

How much of an ingredient one unit of a menu item uses.

**Request:**

```json
{
  "menu_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
  "variant_id": null,
  "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
  "quantity": "0.150",
  "note": "150 g patty"
}
```

| Field             | Required | Notes                                                                      |
| ----------------- | -------- | -------------------------------------------------------------------------- |
| `menu_item_id`  | Yes      |                                                                            |
| `variant_id`    | No       | Empty = all variants; set = only that variant (added to the shared lines). |
| `ingredient_id` | Yes      | Once per item/variant.                                                     |
| `quantity`      | Yes      | Greater than 0, in the ingredient's unit.                                  |
| `note`          | No       |                                                                            |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "c9962c3d-2bd3-4291-bc17-b8fb65bd2f4f",
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "menu_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
    "menu_item_name": "Classic Beef Burger",
    "variant_id": null,
    "variant_name": null,
    "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
    "ingredient": {"id": "39198fba-b11e-45c0-862b-b3edfe80285f", "name": "Beef mince", "…": "Ingredient object"},
    "quantity": "0.150",
    "note": "150 g patty",
    "created_at": "2026-10-21T22:46:38.558446Z",
    "updated_at": "2026-10-21T22:46:38.558458Z"
  }
}
```

### List Recipe Ingredients

`GET /api/recipe-ingredients/?menu_item_id=24ffede7-44d0-47a4-b91b-bb8e6e5446a5` · **Who:** Business admin, manager, inventory manager

Query parameters:

| Name                                                               | Notes    |
| ------------------------------------------------------------------ | -------- |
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
  "data": [{"id": "c9962c3d-2bd3-4291-bc17-b8fb65bd2f4f", "…": "same fields as the Create Recipe Ingredient response"}]
}
```

### Get Recipe Ingredient

`GET /api/recipe-ingredients/{id}/` · **Who:** Business admin, manager, inventory manager

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "c9962c3d-2bd3-4291-bc17-b8fb65bd2f4f", "…": "same fields as the Create Recipe Ingredient response"}
}
```

### Update Recipe Ingredient (PATCH)

`PATCH /api/recipe-ingredients/{id}/` · **Who:** Business admin, manager, inventory manager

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
    "id": "c9962c3d-2bd3-4291-bc17-b8fb65bd2f4f",
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "menu_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
    "menu_item_name": "Classic Beef Burger",
    "variant_id": null,
    "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
    "ingredient": {"id": "39198fba-b11e-45c0-862b-b3edfe80285f", "name": "Beef mince", "…": "Ingredient object"},
    "quantity": "0.150",
    "note": "One 150 g patty",
    "created_at": "2026-10-21T22:46:38.558446Z",
    "updated_at": "2026-10-21T22:46:38.583653Z"
  }
}
```

### Update Recipe Ingredient (PUT)

`PUT /api/recipe-ingredients/{id}/` · **Who:** Business admin, manager, inventory manager

**Request:**

```json
{
  "menu_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
  "variant_id": null,
  "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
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
    "id": "c9962c3d-2bd3-4291-bc17-b8fb65bd2f4f",
    "menu_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
    "variant_id": null,
    "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
    "quantity": "0.150",
    "note": "One 150 g patty",
    "…": "same fields as the Create Recipe Ingredient response"
  }
}
```

### Delete Recipe Ingredient

`DELETE /api/recipe-ingredients/{id}/` · **Who:** Business admin, manager, inventory manager

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Create Purchase Order

`POST /api/purchase-orders/` · **Who:** Business admin, manager, inventory manager

Blocked by the monthly `purchase_orders` limit.

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
  "supplier_id": "2dd4fdf8-4ea8-473a-a43d-a761ad198589",
  "purchase_date": "2026-10-22",
  "expected_delivery_date": "2026-10-23",
  "status": "ORDERED",
  "discount_amount": "0.00",
  "tax_amount": "0.00",
  "shipping_charge": "100.00",
  "notes": "Weekly meat order",
  "items": [
    {
      "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
      "quantity": "10.000",
      "unit_price": "800.00",
      "note": "Fresh"
    },
    {"ingredient_id": "9bc0f57c-8338-4219-a7e5-95d2f7ec4f91", "quantity": "100.000", "unit_price": "15.00"}
  ]
}
```

| Field                                                    | Required | Notes                                                                                                                                        |
| -------------------------------------------------------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| `branch_id`, `warehouse_id`, `supplier_id`         | Yes      | The warehouse must be in the branch.                                                                                                         |
| `status`                                               | No       | `DRAFT`, `ORDERED`, `PARTIAL_RECEIVED`, `RECEIVED`, `CANCELLED`. Only `ORDERED`/`PARTIAL_RECEIVED`/`RECEIVED` count as owed. |
| `purchase_date`, `expected_delivery_date`            | No       | Default today (business time zone).                                                                                                          |
| `discount_amount`, `tax_amount`, `shipping_charge` | No       | `payable_amount` = subtotal − discount + tax + shipping.                                                                                  |
| `paid_amount`                                          | No       | Create only: recorded as an `OTHER` supplier payment. Later payments use [supplier payments](#create-supplier-payment).                     |
| `items[]`                                              | Yes      | `ingredient_id`, `quantity`, `unit_price`, `note`.                                                                                   |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "41d3bc79-5c7b-44bd-b1b7-5c2798f01d72",
    "business": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "purchase_number": "PUR-20261022-0001",
    "branch": {
      "id": "165e207a-a417-4943-8137-1660d4a8c85c",
      "name": "Gulshan Branch",
      "address": "42 Food Street, Dhaka",
      "phone_number": "01700000010",
      "status": "active",
      "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
      "business_name": "Demo Restaurant"
    },
    "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
    "warehouse": {"id": "298d716c-c469-4b43-a898-ee57bb55664a", "name": "Gulshan Main Store", "…": "Warehouse object"},
    "warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
    "supplier": {
      "id": "2dd4fdf8-4ea8-473a-a43d-a761ad198589",
      "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
      "name": "Fresh Meat Co.",
      "contact_person": "Rahim",
      "email": "meat@example.com",
      "phone": "01900000002",
      "address": "Kawran Bazar, Dhaka",
      "tax_number": "BIN-123",
      "opening_balance": "0.00",
      "current_balance": "0.00",
      "status": "active",
      "created_at": "2026-10-21T22:46:38.460705Z",
      "updated_at": "2026-10-21T22:46:38.478532Z"
    },
    "supplier_id": "2dd4fdf8-4ea8-473a-a43d-a761ad198589",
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
        "id": "628b0ad8-9cef-4c62-9649-2ba8b8104c8a",
        "ingredient": {"id": "39198fba-b11e-45c0-862b-b3edfe80285f", "name": "Beef mince", "…": "Ingredient object"},
        "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
        "quantity": "10.000",
        "unit_price": "800.00",
        "total_price": "8000.00",
        "received_quantity": "0.000",
        "note": "Fresh",
        "created_at": "2026-10-21T22:46:38.612472Z",
        "updated_at": "2026-10-21T22:46:38.613645Z"
      }
    ],
    "created_by": {
      "id": "982feb0c-1b3e-457f-85dd-09f734c2dace",
      "username": "inventory@example.com",
      "email": "inventory@example.com",
      "role": "INVENTORY_MANAGER"
    },
    "created_at": "2026-10-21T22:46:38.612047Z",
    "updated_at": "2026-10-21T22:46:38.614961Z"
  }
}
```

### List Purchase Orders

`GET /api/purchase-orders/` · **Who:** Read: business admin, manager, inventory manager, warehouse incharge. Change: not warehouse incharge.

Query parameters:

| Name                                                         | Notes    |
| ------------------------------------------------------------ | -------- |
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
  "data": [{"id": "41d3bc79-5c7b-44bd-b1b7-5c2798f01d72", "…": "same fields as the Create Purchase Order response"}]
}
```

### Get Purchase Order

`GET /api/purchase-orders/{id}/` · **Who:** Read: business admin, manager, inventory manager, warehouse incharge. Change: not warehouse incharge.

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "41d3bc79-5c7b-44bd-b1b7-5c2798f01d72", "…": "same fields as the Create Purchase Order response"}
}
```

### Update Purchase Order (PATCH)

`PATCH /api/purchase-orders/{id}/` · **Who:** Business admin, manager, inventory manager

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
    "id": "41d3bc79-5c7b-44bd-b1b7-5c2798f01d72",
    "notes": "Weekly meat order, deliver before 10 am",
    "…": "same fields as the Create Purchase Order response"
  }
}
```

### Update Purchase Order (PUT)

`PUT /api/purchase-orders/{id}/` · **Who:** Business admin, manager, inventory manager

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
  "supplier_id": "2dd4fdf8-4ea8-473a-a43d-a761ad198589",
  "purchase_date": "2026-10-22",
  "status": "DRAFT",
  "discount_amount": "0.00",
  "tax_amount": "0.00",
  "shipping_charge": "0.00",
  "notes": "Draft for next week",
  "items": [{"ingredient_id": "9bc0f57c-8338-4219-a7e5-95d2f7ec4f91", "quantity": "60.000", "unit_price": "15.00"}]
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "82cf7bd5-7118-456d-9d12-a2376a17f5d2",
    "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
    "warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
    "supplier_id": "2dd4fdf8-4ea8-473a-a43d-a761ad198589",
    "purchase_date": "2026-10-22",
    "status": "DRAFT",
    "discount_amount": "0.00",
    "tax_amount": "0.00",
    "shipping_charge": "0.00",
    "notes": "Draft for next week",
    "items": [
      {
        "id": "65021097-47cc-4ae7-b827-d8a3863b7d41",
        "ingredient": {"id": "9bc0f57c-8338-4219-a7e5-95d2f7ec4f91", "name": "Burger bun", "…": "Ingredient object"},
        "ingredient_id": "9bc0f57c-8338-4219-a7e5-95d2f7ec4f91",
        "quantity": "60.000",
        "unit_price": "15.00",
        "total_price": "900.00",
        "received_quantity": "0.000",
        "note": null,
        "created_at": "2026-10-21T22:46:38.703108Z",
        "updated_at": "2026-10-21T22:46:38.703609Z"
      }
    ],
    "…": "same fields as the Create Purchase Order response"
  }
}
```

### Delete Purchase Order

`DELETE /api/purchase-orders/{id}/` · **Who:** Business admin, manager, inventory manager

Only without payments or received goods.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Receive Goods (GRN)

`POST /api/goods-received/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

Adds the received quantity to the purchase order's warehouse stock and updates the order status. Items must belong to `purchase_ref_id`; `received_quantity` cannot exceed what is left; cancelled orders cannot be received.

**Request:**

```json
{
  "purchase_ref_id": "41d3bc79-5c7b-44bd-b1b7-5c2798f01d72",
  "received_date": "2026-10-22",
  "notes": "Full delivery",
  "items": [
    {
      "purchase_item_id": "628b0ad8-9cef-4c62-9649-2ba8b8104c8a",
      "received_quantity": "10.000",
      "purchase_price": "800.00"
    },
    {
      "purchase_item_id": "6eb3a138-0720-44ab-9d80-79613ef549d5",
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
    "id": "dc692083-35eb-4e7d-844d-e264b6595acf",
    "business": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "grn_no": "GRN-20261022-0001",
    "purchase_ref": "41d3bc79-5c7b-44bd-b1b7-5c2798f01d72",
    "purchase_ref_id": "41d3bc79-5c7b-44bd-b1b7-5c2798f01d72",
    "branch": {
      "id": "165e207a-a417-4943-8137-1660d4a8c85c",
      "name": "Gulshan Branch",
      "address": "42 Food Street, Dhaka",
      "phone_number": "01700000010",
      "status": "active",
      "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
      "business_name": "Demo Restaurant"
    },
    "warehouse": "298d716c-c469-4b43-a898-ee57bb55664a",
    "received_date": "2026-10-22",
    "notes": "Full delivery",
    "items": [
      {
        "id": "0259204d-9e34-4264-93cf-ddca044876cc",
        "purchase_item_id": "628b0ad8-9cef-4c62-9649-2ba8b8104c8a",
        "product": {"id": "39198fba-b11e-45c0-862b-b3edfe80285f", "name": "Beef mince", "…": "Ingredient object"},
        "received_quantity": "10.000",
        "purchase_price": "800.00",
        "created_at": "2026-10-21T22:46:38.733899Z",
        "updated_at": "2026-10-21T22:46:38.733909Z"
      }
    ],
    "created_by": {
      "id": "982feb0c-1b3e-457f-85dd-09f734c2dace",
      "username": "inventory@example.com",
      "email": "inventory@example.com",
      "role": "INVENTORY_MANAGER"
    },
    "created_at": "2026-10-21T22:46:38.732876Z",
    "updated_at": "2026-10-21T22:46:38.732889Z"
  }
}
```

### List Goods Received

`GET /api/goods-received/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

Query parameters:

| Name                               | Notes    |
| ---------------------------------- | -------- |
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
  "data": [{"id": "dc692083-35eb-4e7d-844d-e264b6595acf", "…": "same fields as the Receive Goods (GRN) response"}]
}
```

### Get Goods Received

`GET /api/goods-received/{id}/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "dc692083-35eb-4e7d-844d-e264b6595acf", "…": "same fields as the Receive Goods (GRN) response"}
}
```

### Create Supplier Payment

`POST /api/supplier-payments/` · **Who:** Business admin, manager, inventory manager

Pays a purchase order, or the supplier's balance on account (`supplier_id` without `purchase_order_id`, business admins only). Amount cannot exceed what is due. Payments are never edited or deleted; [void](#void-supplier-payment) a wrong one. `payment_method`: `CASH`, `BANK_TRANSFER`, `CHEQUE`, `MOBILE_BANKING`, `CARD`, `OTHER`. `payment_date` defaults to today.

**Request:**

```json
{
  "purchase_order_id": "41d3bc79-5c7b-44bd-b1b7-5c2798f01d72",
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
    "id": "7078fc38-fb7f-4ad6-8759-7865d280ba01",
    "payment_number": "SPY-20261022-0001",
    "supplier": {"id": "2dd4fdf8-4ea8-473a-a43d-a761ad198589", "name": "Fresh Meat Co."},
    "purchase_order": {"id": "41d3bc79-5c7b-44bd-b1b7-5c2798f01d72", "purchase_number": "PUR-20261022-0001"},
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
    "created_at": "2026-10-21T22:46:38.772067Z"
  }
}
```

### List Supplier Payments

`GET /api/supplier-payments/` · **Who:** Business admin, manager, inventory manager

Query parameters:

| Name                                                                   | Notes                |
| ---------------------------------------------------------------------- | -------------------- |
| `supplier_id`, `purchase_order_id`, `status`, `payment_method` | Filters.             |
| `date_from`, `date_to`                                             | On `payment_date`. |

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
  "data": [{"id": "111180fc-4792-49c5-b370-8382d49bd5a6", "…": "same fields as the Create Supplier Payment response"}]
}
```

### Get Supplier Payment

`GET /api/supplier-payments/{id}/` · **Who:** Business admin, manager, inventory manager

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "7078fc38-fb7f-4ad6-8759-7865d280ba01", "…": "same fields as the Create Supplier Payment response"}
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
    "id": "111180fc-4792-49c5-b370-8382d49bd5a6",
    "status": "VOID",
    "voided_at": "2026-10-21T22:46:38.793280Z",
    "voided_by_email": "owner@example.com",
    "void_reason": "Entered twice",
    "…": "same fields as the Create Supplier Payment response"
  }
}
```

### List Ingredient Stock

`GET /api/ingredient-stocks/?branch_id=165e207a-a417-4943-8137-1660d4a8c85c` · **Who:** Business admin, manager, inventory manager, warehouse incharge

Read-only; changed by purchases, sales, adjustments etc.

Query parameters:

| Name                                               | Notes                                    |
| -------------------------------------------------- | ---------------------------------------- |
| `branch_id`, `warehouse_id`, `ingredient_id` | Filters.                                 |
| `low_stock=true`                                 | Only rows at or below the reorder level. |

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
      "id": "ed9c2386-a917-4763-a557-ad215b2f0b97",
      "branch": {
        "id": "165e207a-a417-4943-8137-1660d4a8c85c",
        "name": "Gulshan Branch",
        "address": "42 Food Street, Dhaka",
        "phone_number": "01700000010",
        "status": "active",
        "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
        "business_name": "Demo Restaurant"
      },
      "warehouse": {"id": "298d716c-c469-4b43-a898-ee57bb55664a", "name": "Gulshan Main Store", "…": "Warehouse object"},
      "ingredient": {"id": "39198fba-b11e-45c0-862b-b3edfe80285f", "name": "Beef mince", "…": "Ingredient object"},
      "quantity": "10.000",
      "avg_cost": "800.00",
      "last_purchase_price": "800.00",
      "is_low_stock": false,
      "created_at": "2026-10-21T22:46:38.735047Z",
      "updated_at": "2026-10-21T22:46:38.735297Z"
    }
  ]
}
```

### Get Ingredient Stock

`GET /api/ingredient-stocks/{id}/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "ed9c2386-a917-4763-a557-ad215b2f0b97", "…": "same fields as the List Ingredient Stock response"}
}
```

### List Low Stock

`GET /api/ingredient-stocks/low-stock/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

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
      "id": "655c0024-0313-47db-af8d-f1157c55653c",
      "ingredient": {
        "id": "9bc0f57c-8338-4219-a7e5-95d2f7ec4f91",
        "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
        "category_id": "fa758d99-aca8-480f-9004-04b8f83863ef",
        "unit": {
          "id": "11ee5fa0-b7a6-4682-8da6-bab62dde4acf",
          "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
          "name": "Piece",
          "short_name": "pc",
          "status": "active",
          "created_at": "2026-10-21T22:46:38.434882Z",
          "updated_at": "2026-10-21T22:46:38.449567Z"
        },
        "unit_id": "11ee5fa0-b7a6-4682-8da6-bab62dde4acf",
        "name": "Burger bun",
        "sku": "ING-BUN",
        "cost_per_unit": "15.00",
        "reorder_level": "30.000",
        "is_perishable": true,
        "status": "active",
        "created_at": "2026-10-21T22:46:38.520019Z",
        "updated_at": "2026-10-21T22:46:38.539455Z"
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
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
  "ingredient_id": "9bc0f57c-8338-4219-a7e5-95d2f7ec4f91",
  "adjustment_type": "REMOVE",
  "quantity": "75.000",
  "reason": "DAMAGED",
  "note": "Buns went stale"
}
```

| Field                                              | Required | Notes                                                                                              |
| -------------------------------------------------- | -------- | -------------------------------------------------------------------------------------------------- |
| `branch_id`, `warehouse_id`, `ingredient_id` | Yes      |                                                                                                    |
| `adjustment_type`                                | Yes      | `ADD`, `REMOVE`, or `SET` (the counted quantity).                                            |
| `quantity`                                       | Yes      | > 0 for `ADD`/`REMOVE`; ≥ 0 for `SET`.                                                      |
| `reason`                                         | Yes      | `COUNT_CORRECTION`, `OPENING_STOCK`, `DAMAGED`, `EXPIRED`, `LOST`, `FOUND`, `OTHER`. |
| `unit_cost`                                      | No       | Only for added stock; defaults to the average cost.                                                |
| `note`                                           | No       |                                                                                                    |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "8d96a85f-8fdd-41b4-a153-8252f8c3d4de",
    "branch": {"id": "165e207a-a417-4943-8137-1660d4a8c85c", "name": "Gulshan Branch"},
    "warehouse": {"id": "298d716c-c469-4b43-a898-ee57bb55664a", "name": "Gulshan Main Store"},
    "ingredient": {"id": "9bc0f57c-8338-4219-a7e5-95d2f7ec4f91", "name": "Burger bun", "sku": "ING-BUN", "unit": "pc"},
    "adjustment_type": "REMOVE",
    "reason": "DAMAGED",
    "quantity": "75.000",
    "unit_cost": "15.00",
    "previous_quantity": "100.000",
    "new_quantity": "25.000",
    "difference": "-75.000",
    "note": "Buns went stale",
    "created_by_email": "inventory@example.com",
    "created_at": "2026-10-21T22:46:38.825885Z"
  }
}
```

### List Stock Adjustments

`GET /api/stock-adjustments/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

Query parameters:

| Name                                                                                | Notes    |
| ----------------------------------------------------------------------------------- | -------- |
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
  "data": [{"id": "8d96a85f-8fdd-41b4-a153-8252f8c3d4de", "…": "same fields as the Create Stock Adjustment response"}]
}
```

### Get Stock Adjustment

`GET /api/stock-adjustments/{id}/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "8d96a85f-8fdd-41b4-a153-8252f8c3d4de", "…": "same fields as the Create Stock Adjustment response"}
}
```

### Create Consumption

`POST /api/inventory-consumptions/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

Stock used outside orders (staff meals, prep). `400` if stock is short.

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
  "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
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
    "id": "e1257c7c-beee-47f9-97e7-0931f2edc2f5",
    "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
    "warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
    "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
    "quantity": "1.000",
    "unit_cost": "800.00",
    "note": "Staff meal",
    "created_by": "982feb0c-1b3e-457f-85dd-09f734c2dace",
    "created_at": "2026-10-21T22:46:38.853279Z",
    "updated_at": "2026-10-21T22:46:38.853293Z"
  }
}
```

### List Consumptions

`GET /api/inventory-consumptions/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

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
  "data": [{"id": "e1257c7c-beee-47f9-97e7-0931f2edc2f5", "…": "same fields as the Create Consumption response"}]
}
```

### Get Consumption

`GET /api/inventory-consumptions/{id}/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "e1257c7c-beee-47f9-97e7-0931f2edc2f5", "…": "same fields as the Create Consumption response"}
}
```

### Create Wastage

`POST /api/kitchen-wastages/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

Spoiled or thrown-away stock. `400` if stock is short.

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
  "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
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
    "id": "fddebd60-237e-4a3b-87ff-c3cd9dd18801",
    "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
    "warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
    "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
    "quantity": "0.500",
    "unit_cost": "800.00",
    "reason": "Spoiled",
    "note": "Left out overnight",
    "created_by": "982feb0c-1b3e-457f-85dd-09f734c2dace",
    "created_at": "2026-10-21T22:46:38.868124Z",
    "updated_at": "2026-10-21T22:46:38.868135Z"
  }
}
```

### List Wastages

`GET /api/kitchen-wastages/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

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
  "data": [{"id": "fddebd60-237e-4a3b-87ff-c3cd9dd18801", "…": "same fields as the Create Wastage response"}]
}
```

### Get Wastage

`GET /api/kitchen-wastages/{id}/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "fddebd60-237e-4a3b-87ff-c3cd9dd18801", "…": "same fields as the Create Wastage response"}
}
```

### Create Branch Transfer

`POST /api/branch-transfers/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

Moves stock between warehouses of the business. `DRAFT` changes nothing; `COMPLETED` moves the stock at once (`400` if the source is short). Each warehouse must belong to its branch.

**Request:**

```json
{
  "from_branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "from_warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
  "to_branch_id": "14b9da8b-eb92-48f6-a7a2-7c04c9cf8f4a",
  "to_warehouse_id": "99078cb6-5dce-4c97-88e1-3d631a275ca1",
  "transfer_date": "2026-10-22",
  "status": "DRAFT",
  "notes": "Send beef to the airport branch",
  "items": [{"ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f", "quantity": "1.000"}]
}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "2a47321c-3195-4915-81d4-32d3efb66609",
    "business": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "transfer_no": "TRF-20261022-0001",
    "from_branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
    "from_warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
    "to_branch_id": "14b9da8b-eb92-48f6-a7a2-7c04c9cf8f4a",
    "to_warehouse_id": "99078cb6-5dce-4c97-88e1-3d631a275ca1",
    "transfer_date": "2026-10-22",
    "status": "DRAFT",
    "notes": "Send beef to the airport branch",
    "items": [
      {
        "id": "c1704524-2507-4ea2-9e00-889b2a568598",
        "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
        "quantity": "1.000",
        "unit_cost": "800.00",
        "created_at": "2026-10-21T22:46:38.883790Z",
        "updated_at": "2026-10-21T22:46:38.883800Z"
      }
    ],
    "created_by": {
      "id": "2e0cffca-c05a-47b7-8274-dab4e8f3236e",
      "username": "owner@example.com",
      "email": "owner@example.com",
      "role": "BUSINESS_ADMIN"
    },
    "created_at": "2026-10-21T22:46:38.883009Z",
    "updated_at": "2026-10-21T22:46:38.883020Z"
  }
}
```

### List Branch Transfers

`GET /api/branch-transfers/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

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
  "data": [{"id": "2a47321c-3195-4915-81d4-32d3efb66609", "…": "same fields as the Create Branch Transfer response"}]
}
```

### Get Branch Transfer

`GET /api/branch-transfers/{id}/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "2a47321c-3195-4915-81d4-32d3efb66609", "…": "same fields as the Create Branch Transfer response"}
}
```

### Update Branch Transfer (PUT)

`PUT /api/branch-transfers/{id}/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

Only drafts can be changed.

**Request:**

```json
{
  "from_branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "from_warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
  "to_branch_id": "14b9da8b-eb92-48f6-a7a2-7c04c9cf8f4a",
  "to_warehouse_id": "99078cb6-5dce-4c97-88e1-3d631a275ca1",
  "transfer_date": "2026-10-22",
  "status": "DRAFT",
  "notes": "Send beef to the airport branch",
  "items": [{"ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f", "quantity": "1.500"}]
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "2a47321c-3195-4915-81d4-32d3efb66609",
    "from_branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
    "from_warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
    "to_branch_id": "14b9da8b-eb92-48f6-a7a2-7c04c9cf8f4a",
    "to_warehouse_id": "99078cb6-5dce-4c97-88e1-3d631a275ca1",
    "transfer_date": "2026-10-22",
    "status": "DRAFT",
    "notes": "Send beef to the airport branch",
    "items": [
      {
        "id": "487cabbb-7951-463c-bf2c-8111c71b83a0",
        "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
        "quantity": "1.500",
        "unit_cost": "800.00",
        "created_at": "2026-10-21T22:46:38.902633Z",
        "updated_at": "2026-10-21T22:46:38.902643Z"
      }
    ],
    "…": "same fields as the Create Branch Transfer response"
  }
}
```

### Complete Branch Transfer (PATCH)

`PATCH /api/branch-transfers/{id}/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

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
    "id": "2a47321c-3195-4915-81d4-32d3efb66609",
    "transfer_no": "TRF-20261022-0001",
    "status": "COMPLETED",
    "…": "same fields as the Create Branch Transfer response"
  }
}
```

### Delete Branch Transfer

`DELETE /api/branch-transfers/{id}/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

Completed transfers cannot be deleted.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### List Stock Movements

`GET /api/stock-movements/?branch_id=165e207a-a417-4943-8137-1660d4a8c85c` · **Who:** Business admin, manager, inventory manager, warehouse incharge

Read-only history. `movement_type`: `PURCHASE`, `SALE`, `SALE_RETURN`, `CONSUMPTION`, `WASTAGE`, `TRANSFER_IN`, `TRANSFER_OUT`, `ADJUSTMENT_IN`, `ADJUSTMENT_OUT`. `quantity` and `value` are negative for stock going out.

Query parameters:

| Name                                                                  | Notes                                |
| --------------------------------------------------------------------- | ------------------------------------ |
| `branch_id`, `warehouse_id`, `ingredient_id`, `movement_type` | Filters.                             |
| `reference_type`, `reference_id`                                  | e.g. `OrderModel` and an order ID. |
| `date_from` + `date_to`                                           | Branch local dates.                  |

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
      "id": "dfc43a18-0a06-4b92-96aa-376585716df8",
      "branch": {"id": "165e207a-a417-4943-8137-1660d4a8c85c", "name": "Gulshan Branch"},
      "warehouse": {"id": "298d716c-c469-4b43-a898-ee57bb55664a", "name": "Gulshan Main Store"},
      "ingredient": {"id": "39198fba-b11e-45c0-862b-b3edfe80285f", "name": "Beef mince", "sku": "ING-BEEF", "unit": "kg"},
      "movement_type": "TRANSFER_OUT",
      "quantity": "-1.500",
      "unit_cost": "800.00",
      "value": "-1200.00",
      "reference_type": "BranchTransferModel",
      "reference_id": "2a47321c-3195-4915-81d4-32d3efb66609",
      "note": "Send beef to the airport branch",
      "created_by_email": "owner@example.com",
      "created_at": "2026-10-21T22:46:38.909730Z"
    }
  ]
}
```

### Get Stock Movement

`GET /api/stock-movements/{id}/` · **Who:** Business admin, manager, inventory manager, warehouse incharge

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "dfc43a18-0a06-4b92-96aa-376585716df8", "…": "same fields as the List Stock Movements response"}
}
```

## Customers and Loyalty

Customers belong to a branch. Business admins, managers and cashiers manage customers; super admins can read.

Loyalty is off until a business admin enables it. Customers earn points when an order is fully `PAID` (based on money paid, not on points) and spend them as a `LOYALTY_POINTS` payment ([Pay with Loyalty Points](#pay-with-loyalty-points)). Refunds reverse earned points and return redeemed ones.

### Get Loyalty Settings

`GET /api/loyalty-settings/` · **Who:** Business admin, manager, cashier; super admin with `?business_id=`

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {
    "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
    "is_enabled": false,
    "earn_points": 1,
    "earn_per_amount": "100.00",
    "point_value": "1.00",
    "min_redeem_points": 0,
    "max_redeem_percent": 100,
    "updated_at": "2026-10-21T22:46:38.934546Z"
  }
}
```

### Update Loyalty Settings (PATCH)

`PATCH /api/loyalty-settings/` · **Who:** Business admin

**Request:**

```json
{"is_enabled": true}
```

| Field                                | Required | Notes                                                                                |
| ------------------------------------ | -------- | ------------------------------------------------------------------------------------ |
| `is_enabled`                       | No       | Default `false`.                                                                   |
| `earn_points`, `earn_per_amount` | No       | Earn `earn_points` for every full `earn_per_amount` paid (default 1 per 100.00). |
| `point_value`                      | No       | Money value of one point (default 1.00).                                             |
| `min_redeem_points`                | No       | Fewest points per redemption.                                                        |
| `max_redeem_percent`               | No       | Points can pay at most this % of an order (1–100).                                  |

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

`POST /api/customers/` · **Who:** Business admin, manager, cashier

Blocked by the plan `customers` limit. `email` and `phone` are unique in the branch. `loyalty_points` is read-only.

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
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
    "id": "9225566c-fe1d-462c-a881-dbf5c1bfa5a0",
    "branch": {"id": "165e207a-a417-4943-8137-1660d4a8c85c", "name": "Gulshan Branch", "…": "Branch object"},
    "full_name": "Nadia Islam",
    "email": "nadia@example.com",
    "phone": "01555555555",
    "address": "House 5, Road 11, Banani",
    "loyalty_points": 0,
    "created_at": "2026-10-21T22:46:38.947573Z",
    "updated_at": "2026-10-21T22:46:38.947583Z"
  }
}
```

### List Customers

`GET /api/customers/` · **Who:** Business admin, manager, cashier

Query parameters:

| Name          | Notes                                                              |
| ------------- | ------------------------------------------------------------------ |
| `branch_id` | Filter.                                                            |
| `search`    | Name, email, phone, address.                                       |
| `ordering`  | `full_name`, `loyalty_points`, `created_at`, `updated_at`. |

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
  "data": [{"id": "9225566c-fe1d-462c-a881-dbf5c1bfa5a0", "…": "same fields as the Create Customer response"}]
}
```

### Get Customer

`GET /api/customers/{id}/` · **Who:** Business admin, manager, cashier

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "9225566c-fe1d-462c-a881-dbf5c1bfa5a0", "…": "same fields as the Create Customer response"}
}
```

### Update Customer (PATCH)

`PATCH /api/customers/{id}/` · **Who:** Business admin, manager, cashier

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
    "id": "9225566c-fe1d-462c-a881-dbf5c1bfa5a0",
    "address": "House 7, Road 11, Banani",
    "…": "same fields as the Create Customer response"
  }
}
```

### Update Customer (PUT)

`PUT /api/customers/{id}/` · **Who:** Business admin, manager, cashier

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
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
    "id": "9225566c-fe1d-462c-a881-dbf5c1bfa5a0",
    "full_name": "Nadia Islam",
    "email": "nadia@example.com",
    "phone": "01555555555",
    "address": "House 7, Road 11, Banani",
    "…": "same fields as the Create Customer response"
  }
}
```

### Delete Customer

`DELETE /api/customers/{id}/` · **Who:** Business admin, manager, cashier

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
    "id": "8a0de712-22d3-45fe-af1c-e6eae8a2e64d",
    "transaction_type": "ADJUSTMENT",
    "points": 50,
    "balance_after": 50,
    "order_id": null,
    "order_number": "",
    "payment_id": null,
    "note": "Welcome bonus",
    "created_by_email": "manager@example.com",
    "created_at": "2026-10-21T22:46:38.984209Z"
  }
}
```

### Customer Points History

`GET /api/customers/{id}/loyalty-transactions/` · **Who:** Business admin, manager, cashier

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
  "data": [{"id": "f66d1b5b-642b-4643-bcfa-f639a673c667", "…": "same fields as the Adjust Customer Points response"}]
}
```

## Reservations

Business admins, managers and cashiers manage reservations; super admins can read. `reservation_date`/`reservation_time` are branch local time; a booking lasts `duration_minutes` (15–720, default 90).

- A table cannot be in two `PENDING`/`CONFIRMED` reservations that overlap (back-to-back is fine): `400` `{"table_ids": ["Table VIP-1 is reserved on … from 19:30 to 21:00."]}`.
- Not more than 15 minutes in the past; inside the branch opening hours; total table capacity ≥ `number_of_guests`.
- A table shows `RESERVED` from 30 minutes before the start until the end; then new orders on it fail unless they [seat the reservation](#seat-a-reservation).

### Table Availability

`GET /api/reservations/availability/?branch_id=165e207a-a417-4943-8137-1660d4a8c85c&date=2026-10-23&time=19%3A30&duration_minutes=90&guests=6` · **Who:** Business admin, manager, cashier

Which tables are free for a time slot. `duration_minutes` and `guests` are optional.

**Response** `200`:

```json
{
  "success": true,
  "message": "Availability retrieved successfully",
  "data": {
    "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
    "time_zone": "Asia/Dhaka",
    "starts_at": "2026-10-23T19:30:00+06:00",
    "ends_at": "2026-10-23T21:00:00+06:00",
    "guests": 6,
    "available_capacity": 16,
    "enough_capacity": true,
    "tables": [
      {
        "id": "9f72e0be-61ba-4d3a-8958-caef095dedef",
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

`POST /api/reservations/` · **Who:** Business admin, manager, cashier

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "customer_id": "9225566c-fe1d-462c-a881-dbf5c1bfa5a0",
  "table_ids": ["449fccf4-7afa-4b80-ac53-a0d5c460cf22"],
  "reservation_date": "2026-10-23",
  "reservation_time": "19:30:00",
  "duration_minutes": 90,
  "number_of_guests": 6,
  "status": "CONFIRMED",
  "source": "phone",
  "note": "Birthday, window side"
}
```

| Field                                      | Required | Notes                                                                            |
| ------------------------------------------ | -------- | -------------------------------------------------------------------------------- |
| `branch_id`                              | Yes      |                                                                                  |
| `customer_id`                            | No       | Or send `guest_name` and `guest_phone`.                                      |
| `table_ids`                              | No       | Can be assigned later.                                                           |
| `reservation_date`, `reservation_time` | Yes      | Branch local.                                                                    |
| `duration_minutes`                       | No       | Default 90.                                                                      |
| `number_of_guests`                       | Yes      |                                                                                  |
| `status`                                 | No       | `PENDING` (default), `CONFIRMED`, `CANCELLED`, `COMPLETED`, `NO_SHOW`. |
| `source`                                 | No       | `phone`, `web`, `app`, `walk_in`.                                        |
| `note`                                   | No       |                                                                                  |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "c762b5d3-162c-43f0-b488-83486ef8cf3e",
    "branch": {
      "id": "165e207a-a417-4943-8137-1660d4a8c85c",
      "name": "Gulshan Branch",
      "address": "42 Food Street, Dhaka",
      "phone_number": "01700000010",
      "status": "active",
      "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
      "business_name": "Demo Restaurant"
    },
    "customer": {
      "id": "9225566c-fe1d-462c-a881-dbf5c1bfa5a0",
      "full_name": "Nadia Islam",
      "email": "nadia@example.com",
      "phone": "01555555555",
      "loyalty_points": 50,
      "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
      "branch_name": "Gulshan Branch"
    },
    "tables": [
      {
        "id": "449fccf4-7afa-4b80-ac53-a0d5c460cf22",
        "table_number": "VIP-1",
        "capacity": 8,
        "status": "AVAILABLE",
        "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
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
    "created_at": "2026-10-21T22:46:39.008624Z",
    "updated_at": "2026-10-21T22:46:39.008633Z"
  }
}
```

### List Reservations

`GET /api/reservations/?reservation_date=2026-10-23` · **Who:** Business admin, manager, cashier

Query parameters:

| Name                                                                         | Notes    |
| ---------------------------------------------------------------------------- | -------- |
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
  "data": [{"id": "c762b5d3-162c-43f0-b488-83486ef8cf3e", "…": "same fields as the Create Reservation response"}]
}
```

### Get Reservation

`GET /api/reservations/{id}/` · **Who:** Business admin, manager, cashier

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "c762b5d3-162c-43f0-b488-83486ef8cf3e", "…": "same fields as the Create Reservation response"}
}
```

### Update Reservation (PATCH)

`PATCH /api/reservations/{id}/` · **Who:** Business admin, manager, cashier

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
    "id": "c762b5d3-162c-43f0-b488-83486ef8cf3e",
    "number_of_guests": 7,
    "…": "same fields as the Create Reservation response"
  }
}
```

### Update Reservation (PUT)

`PUT /api/reservations/{id}/` · **Who:** Business admin, manager, cashier

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "customer_id": "9225566c-fe1d-462c-a881-dbf5c1bfa5a0",
  "table_ids": ["449fccf4-7afa-4b80-ac53-a0d5c460cf22"],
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
    "id": "c762b5d3-162c-43f0-b488-83486ef8cf3e",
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

`POST /api/reservations/{id}/no-show/` · **Who:** Business admin, manager, cashier

Only `PENDING`/`CONFIRMED` reservations whose start time has passed. Frees the tables.

No request body.

**Response** `200`:

```json
{
  "success": true,
  "message": "Reservation marked as no-show",
  "data": {
    "id": "2c38b2b8-6541-475f-bf3c-a8ca04463b0d",
    "status": "NO_SHOW",
    "tables": [],
    "…": "same fields as the Create Reservation response"
  }
}
```

### Delete Reservation

`DELETE /api/reservations/{id}/` · **Who:** Business admin, manager, cashier

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Orders

Business admins, managers and cashiers create and manage orders; super admins can read. Each new order also creates a [kitchen ticket](#kitchen) and takes recipe stock.

Pricing (calculated by the server):

- Line total = (variant price + addons + modifier extras) × quantity. `subtotal` = sum of lines.
- `discount_amount` comes from the offer (`offer_code` or `offer_id`); without an offer a manual discount can be sent.
- `tax_amount` = (subtotal − discount) × branch VAT %, when the branch has VAT.
- `payable_amount` = subtotal − discount + tax + service charge + delivery charge.
- `paid_amount` and `payment_status` (`UNPAID`, `PARTIAL`, `PAID`, `REFUNDED`) come from completed [payments](#payments).

Every order also has `share_token` and `share_url` (read-only) for its [public invoice link](#public-invoice-no-login); they are left out of the examples below.

Tables: dine-in orders need `table_ids`; the tables must be `AVAILABLE` and become `OCCUPIED`. They stay occupied after payment until [Release Order Table](#release-order-table).

What can be ordered (otherwise `400`, e.g. `{"items": ["Burger is not available right now."]}`): items and combos that are not deleted, active and available, inside their time windows (and combo `valid_from`–`valid_to`); variants, addons and modifier options that are not deleted and available. When editing, lines already on the order are kept even if the menu changed.

Modifiers: each option once; required groups need at least `min_select` (defaults are used when nothing is sent); at most `max_select`. Combos take no modifiers.

### Create Order

`POST /api/orders/` · **Who:** Business admin, manager, cashier

Blocked by the monthly `sales` limit.

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "customer_id": "9225566c-fe1d-462c-a881-dbf5c1bfa5a0",
  "table_ids": ["9f72e0be-61ba-4d3a-8958-caef095dedef"],
  "waiter_id": "e97a96ea-7726-4784-aa4a-dd478f7b59c7",
  "guest_count": 2,
  "order_type": "DINE_IN",
  "offer_code": "BURGER10",
  "service_charge": "0.00",
  "notes": "No onion",
  "items": [
    {
      "menu_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
      "variant_id": "a517fdc2-1be4-479d-9679-2b46841eca5a",
      "quantity": 2,
      "note": "Well done",
      "addons": [{"addon_id": "89a27cb4-e0f1-4143-a3d3-e973db136e9b"}],
      "modifiers": [{"modifier_option_id": "86fd067f-7f09-4703-8452-7608b6d97207"}]
    },
    {"combo_id": "7dca1ad2-976f-43d0-8475-0b2681aa8ab0", "quantity": 1}
  ]
}
```

| Field                                   | Required | Notes                                                                                                                                                                         |
| --------------------------------------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `branch_id`                           | Yes      |                                                                                                                                                                               |
| `order_type`                          | No       | `DINE_IN` (default), `TAKEAWAY`, `DELIVERY`, `ONLINE`.                                                                                                                |
| `table_ids`                           | Dine-in  | Available tables of the branch.                                                                                                                                               |
| `customer_id`                         | No       | Customer of the branch.                                                                                                                                                       |
| `waiter_id`                           | No       | Active `WAITER` of the branch.                                                                                                                                              |
| `guest_count`                         | No       |                                                                                                                                                                               |
| `offer_code` / `offer_id`           | No       | Active offer of the branch, within its dates and minimum amount.                                                                                                              |
| `discount_amount`                     | No       | Only without an offer; not more than the subtotal.                                                                                                                            |
| `tax_amount`                          | No       | Used only when the branch has no VAT.                                                                                                                                         |
| `service_charge`, `delivery_charge` | No       |                                                                                                                                                                               |
| `paid_amount`                         | No       | Create only: recorded as an `OTHER` payment.                                                                                                                                |
| `reservation_id`                      | No       | Seats a reservation; see [Seat a Reservation](#seat-a-reservation).                                                                                                            |
| `notes`                               | No       |                                                                                                                                                                               |
| `items[]`                             | Yes      | Each: `menu_item_id` (+ `variant_id`, else the default variant) or `combo_id`; `quantity`; `note`; `addons: [{addon_id}]`; `modifiers: [{modifier_option_id}]`. |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "70c4355f-fa86-44dc-b491-41200704ce1d",
    "order_number": "ORD-20261022-0001",
    "branch": {
      "id": "165e207a-a417-4943-8137-1660d4a8c85c",
      "name": "Gulshan Branch",
      "address": "42 Food Street, Dhaka",
      "phone_number": "01700000010",
      "status": "active",
      "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
      "business_name": "Demo Restaurant"
    },
    "customer": {
      "id": "9225566c-fe1d-462c-a881-dbf5c1bfa5a0",
      "full_name": "Nadia Islam",
      "email": "nadia@example.com",
      "phone": "01555555555",
      "loyalty_points": 50,
      "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
      "branch_name": "Gulshan Branch"
    },
    "tables": [
      {
        "id": "9f72e0be-61ba-4d3a-8958-caef095dedef",
        "table_number": "T1",
        "capacity": 4,
        "status": "OCCUPIED",
        "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
        "branch_name": "Gulshan Branch"
      }
    ],
    "waiter": {"id": "e97a96ea-7726-4784-aa4a-dd478f7b59c7", "full_name": "Wasim Waiter", "…": "Staff object"},
    "order_by": {
      "id": "ee413c46-d2df-43aa-a789-df81002434e9",
      "username": "cashier@example.com",
      "email": "cashier@example.com",
      "role": "CASHIER"
    },
    "offer": {
      "id": "a4cafe41-0018-4d15-a28d-b1e4438daef0",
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
        "id": "aa5ae810-ea60-408d-a552-1e7e9b702bae",
        "menu_item": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
        "variant": "a517fdc2-1be4-479d-9679-2b46841eca5a",
        "combo": null,
        "item_name": "Classic Beef Burger - Regular",
        "quantity": 2,
        "unit_price": "350.00",
        "total_price": "800.00",
        "kitchen_status": "PENDING",
        "note": "Well done",
        "addons": [
          {
            "id": "dcf73f9c-aa96-48cb-b963-a723c566932f",
            "addon": "89a27cb4-e0f1-4143-a3d3-e973db136e9b",
            "name": "Extra Cheese",
            "price": "40.00",
            "created_at": "2026-10-21T22:46:39.113685Z",
            "updated_at": "2026-10-21T22:46:39.113694Z"
          }
        ],
        "modifiers": [
          {
            "id": "198dd026-1dd8-41a8-8a2c-9dedc973e922",
            "modifier_option": "86fd067f-7f09-4703-8452-7608b6d97207",
            "group_name": "Spice level",
            "name": "Hot",
            "extra_price": "10.00",
            "created_at": "2026-10-21T22:46:39.113960Z",
            "updated_at": "2026-10-21T22:46:39.113968Z"
          }
        ],
        "created_at": "2026-10-21T22:46:39.113367Z",
        "updated_at": "2026-10-21T22:46:39.113378Z"
      }
    ],
    "payments": [],
    "created_at": "2026-10-21T22:46:39.111734Z",
    "updated_at": "2026-10-21T22:46:39.117356Z"
  }
}
```

### List Orders

`GET /api/orders/?branch_id=165e207a-a417-4943-8137-1660d4a8c85c` · **Who:** Business admin, manager, cashier, super admin

Query parameters:

| Name                                                                         | Notes                                                                                                                |
| ---------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| `branch_id`, `customer_id`, `table_id`, `waiter_id`, `order_by_id` | Filters.                                                                                                             |
| `order_type`, `payment_status`                                           | Filters.                                                                                                             |
| `search`                                                                   | Order number, customer, table, waiter, notes, item name.                                                             |
| `ordering`                                                                 | `order_number`, `created_at`, `updated_at`, `subtotal`, `paid_amount`, `payment_status`, `order_type`. |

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
  "data": [{"id": "70c4355f-fa86-44dc-b491-41200704ce1d", "…": "same fields as the Create Order response"}]
}
```

### Get Order

`GET /api/orders/{id}/` · **Who:** Business admin, manager, cashier, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "70c4355f-fa86-44dc-b491-41200704ce1d", "…": "same fields as the Create Order response"}
}
```

### Update Order (PATCH)

`PATCH /api/orders/{id}/` · **Who:** Business admin, manager, cashier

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
    "id": "70c4355f-fa86-44dc-b491-41200704ce1d",
    "notes": "No onion, extra napkins",
    "…": "same fields as the Create Order response"
  }
}
```

### Update Order (PUT)

`PUT /api/orders/{id}/` · **Who:** Business admin, manager, cashier

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "customer_id": "9225566c-fe1d-462c-a881-dbf5c1bfa5a0",
  "table_ids": ["9f72e0be-61ba-4d3a-8958-caef095dedef"],
  "waiter_id": "e97a96ea-7726-4784-aa4a-dd478f7b59c7",
  "guest_count": 2,
  "order_type": "DINE_IN",
  "offer_code": "BURGER10",
  "notes": "No onion, extra napkins",
  "items": [
    {
      "menu_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
      "variant_id": "a517fdc2-1be4-479d-9679-2b46841eca5a",
      "quantity": 2,
      "note": "Well done",
      "addons": [{"addon_id": "89a27cb4-e0f1-4143-a3d3-e973db136e9b"}],
      "modifiers": [{"modifier_option_id": "86fd067f-7f09-4703-8452-7608b6d97207"}]
    },
    {"combo_id": "7dca1ad2-976f-43d0-8475-0b2681aa8ab0", "quantity": 1}
  ]
}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Updated successfully",
  "data": {
    "id": "70c4355f-fa86-44dc-b491-41200704ce1d",
    "guest_count": 2,
    "order_type": "DINE_IN",
    "notes": "No onion, extra napkins",
    "items": [
      {
        "id": "488197b2-7975-4b8d-9906-c3b7f5cf413b",
        "menu_item": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
        "variant": "a517fdc2-1be4-479d-9679-2b46841eca5a",
        "combo": null,
        "item_name": "Classic Beef Burger - Regular",
        "quantity": 2,
        "unit_price": "350.00",
        "total_price": "800.00",
        "kitchen_status": "PENDING",
        "note": "Well done",
        "addons": [
          {
            "id": "e9505183-066f-4a44-947e-fff68d2e992e",
            "addon": "89a27cb4-e0f1-4143-a3d3-e973db136e9b",
            "name": "Extra Cheese",
            "price": "40.00",
            "created_at": "2026-10-21T22:46:39.223547Z",
            "updated_at": "2026-10-21T22:46:39.223556Z"
          }
        ],
        "modifiers": [
          {
            "id": "13cbab84-fa84-467f-8d20-84cdb8ef2b8b",
            "modifier_option": "86fd067f-7f09-4703-8452-7608b6d97207",
            "group_name": "Spice level",
            "name": "Hot",
            "extra_price": "10.00",
            "created_at": "2026-10-21T22:46:39.223744Z",
            "updated_at": "2026-10-21T22:46:39.223752Z"
          }
        ],
        "created_at": "2026-10-21T22:46:39.223311Z",
        "updated_at": "2026-10-21T22:46:39.223321Z"
      }
    ],
    "…": "same fields as the Create Order response"
  }
}
```

### Seat a Reservation

`POST /api/orders/` · **Who:** Business admin, manager, cashier

Create the order with `reservation_id` when the guest arrives. Tables, customer and guest count default from the reservation, which becomes `COMPLETED`. The reservation must be in the branch and `PENDING`/`CONFIRMED`.

**Request:**

```json
{
  "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
  "reservation_id": "c762b5d3-162c-43f0-b488-83486ef8cf3e",
  "order_type": "DINE_IN",
  "items": [{"menu_item_id": "17939b30-6c4d-4caf-ae81-4436770c3e82", "quantity": 6}]
}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "fd3e4799-d430-4ea1-8f16-bdc1b48749bd",
    "order_number": "ORD-20261022-0002",
    "reservation": {
      "id": "c762b5d3-162c-43f0-b488-83486ef8cf3e",
      "status": "COMPLETED",
      "guest_name": null,
      "guest_phone": null,
      "starts_at": "2026-10-23T20:00:00+06:00",
      "number_of_guests": 6
    },
    "tables": [
      {
        "id": "449fccf4-7afa-4b80-ac53-a0d5c460cf22",
        "table_number": "VIP-1",
        "capacity": 8,
        "status": "OCCUPIED",
        "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
        "branch_name": "Gulshan Branch"
      }
    ],
    "customer": {
      "id": "9225566c-fe1d-462c-a881-dbf5c1bfa5a0",
      "full_name": "Nadia Islam",
      "email": "nadia@example.com",
      "phone": "01555555555",
      "loyalty_points": 11,
      "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
      "branch_name": "Gulshan Branch"
    },
    "guest_count": 6,
    "…": "same fields as the Create Order response"
  }
}
```

### Release Order Table

`POST /api/orders/{id}/release-table/` · **Who:** Business admin, manager, cashier

Frees the order's tables after the guests leave. `400` if the order has no table, if a table is used by another open order, or while the order's kitchen ticket is not `SERVED` (or `CANCELLED`), e.g. `{"detail": "Kitchen ticket KIT-20261024-0003 for order ORD-20261024-0007 is Ready. Tables can be released after it is served."}`. Setting a table to `AVAILABLE` through Update Table has the same kitchen check.

No request body.

**Response** `200`:

```json
{
  "success": true,
  "message": "Tables released successfully",
  "data": {
    "order_id": "70c4355f-fa86-44dc-b491-41200704ce1d",
    "table_ids": ["9f72e0be-61ba-4d3a-8958-caef095dedef"],
    "table_status": "AVAILABLE"
  }
}
```

### Delete Order

`DELETE /api/orders/{id}/` · **Who:** Business admin, manager, cashier

Deletes its payments and kitchen ticket, returns stock and loyalty points, and frees its tables.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

### Get Receipt

`GET /api/orders/{id}/receipt/` · **Who:** Business admin, manager, cashier, super admin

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
    "ordered_at": "2026-10-22T04:46:39.111734+06:00",
    "printed_at": "2026-10-22T04:46:39.329978+06:00",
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
        "paid_at": "2026-10-22T04:46:39.284792+06:00"
      }
    ],
    "loyalty": {"points_earned": 11, "points_redeemed": 50, "points_balance": 11},
    "notes": "No onion, extra napkins"
  }
}
```

### Print Receipt (HTML)

`GET /api/orders/{id}/receipt/print/` · **Who:** Business admin, manager, cashier, super admin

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

`POST /api/orders/{id}/receipt/email/` · **Who:** Business admin, manager, cashier

Body `{"email": "…"}` is optional; without it the receipt goes to the customer's email (`400` if they have none). `503` if the mail server fails.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Receipt sent to nadia@example.com", "data": {"email": "nadia@example.com"}}
```

### Public Invoice Link

Each order gets a random `share_token` (24 characters) when it is created, returned on every order response with a ready `share_url`:

```json
{"id": "6e500bec-b003-48b1-808c-4c80d4fc240a", "order_number": "ORD-20261117-0001",
 "share_token": "gPrJGaHGZZjEnMWCQohJgUfd", "share_url": "https://app.example.com/r/gPrJGaHGZZjEnMWCQohJgUfd", "…": "order fields"}
```

`share_url` is built from the server setting `PUBLIC_INVOICE_URL` (e.g. `https://portal.example.com/r/{token}`); it is `null` when that is not set. Put the link in the WhatsApp message; the guest opens it without logging in and the page loads [Public Invoice (No Login)](#public-invoice-no-login).

### Rotate Invoice Link

`POST /api/orders/{id}/share-token/rotate/` · **Who:** Business admin, manager, cashier

Gives the order a new token; the old link stops working at once (e.g. it was sent to the wrong number). No request body.

**Response** `200`:

```json
{
  "success": true,
  "message": "Invoice link replaced",
  "data": {"share_token": "kfnKDEr29t1udlDfBToq29gB", "share_url": "https://app.example.com/r/kfnKDEr29t1udlDfBToq29gB"}
}
```

### Public Invoice (No Login)

`GET /api/public/orders/{share_token}/` · **Who:** Public (no token; an `Authorization` header is ignored)

Only what the guest's invoice needs: no other orders, no staff (waiter, cashier), no customer phone or email, no order notes, no payment references. Times are branch local. `404` `{"detail": "This invoice link is not valid."}` for an unknown, rotated or expired token. Rate-limited per IP (`PUBLIC_INVOICE_THROTTLE_RATE`, default 60 per minute; `429` after that). Links never expire unless `PUBLIC_INVOICE_LINK_DAYS` is set (days after the token was created or rotated).

**Response** `200`:

```json
{
  "success": true,
  "message": "Invoice retrieved successfully",
  "data": {
    "order_number": "ORD-20261117-0001",
    "ordered_at": "2026-11-17T22:56:05.942723+05:30",
    "time_zone": "Asia/Kolkata",
    "order_type": "DINE_IN",
    "order_type_display": "Dine In",
    "tables": ["T4"],
    "business": {"name": "Spice Route", "address": "12 MG Road", "phone_number": "9845000001", "logo": null},
    "branch": {"name": "Indiranagar"},
    "customer": {"name": "Asha Rao"},
    "items": [
      {
        "name": "Biryani - Full",
        "quantity": 2,
        "unit_price": "300.00",
        "total_price": "600.00",
        "addons": [],
        "modifiers": [],
        "note": "Less spicy"
      }
    ],
    "subtotal": "600.00",
    "discount_amount": "0.00",
    "vat_tax_percentage": "5.00",
    "tax_amount": "30.00",
    "service_charge": "0.00",
    "delivery_charge": "0.00",
    "payable_amount": "630.00",
    "paid_amount": "300.00",
    "balance": "330.00",
    "payment_status": "PARTIAL",
    "payments": [{"method": "CASH", "method_display": "Cash", "amount": "300.00", "paid_at": "2026-11-17T22:56:06.003492+05:30"}],
    "currency": {"code": "INR", "name": "Indian Rupee", "symbol": "₹"}
  }
}
```

`customer` is `null` without a customer; `logo` is a full URL when the business has one; `addons` are `{"name", "price"}` and `modifiers` `{"group", "name", "extra_price"}`. Only completed payments are listed.

## Payments

Money received for an order; one order can have several (split payments). Business admins, managers and cashiers manage payments; super admins can read. Only `COMPLETED` payments count toward `paid_amount`; they can never exceed `payable_amount`. Payments do not free tables.

### Create Payment

`POST /api/payments/` · **Who:** Business admin, manager, cashier

**Request:**

```json
{
  "order_id": "70c4355f-fa86-44dc-b491-41200704ce1d",
  "amount": "1005.00",
  "payment_method": "CASH",
  "status": "COMPLETED",
  "notes": "Cash at counter"
}
```

| Field                                | Required | Notes                                                                                     |
| ------------------------------------ | -------- | ----------------------------------------------------------------------------------------- |
| `order_id`                         | Yes      | Cannot change later.                                                                      |
| `amount`                           | Yes      | ≥ 0.01.                                                                                  |
| `payment_method`                   | Yes      | `CASH`, `CARD`, `MOBILE_BANKING`, `BANK_TRANSFER`, `LOYALTY_POINTS`, `OTHER`. |
| `status`                           | No       | `COMPLETED` (default), `PENDING`, `FAILED`, `REFUNDED`.                           |
| `transaction_reference`, `notes` | No       |                                                                                           |

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "a12a80e8-6d51-4608-8dc1-ddcd67af8394",
    "order_id": "70c4355f-fa86-44dc-b491-41200704ce1d",
    "order_number": "ORD-20261022-0001",
    "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
    "amount": "1005.00",
    "payment_method": "CASH",
    "loyalty_points": 0,
    "status": "COMPLETED",
    "transaction_reference": "",
    "notes": "Cash at counter",
    "received_by": "ee413c46-d2df-43aa-a789-df81002434e9",
    "created_at": "2026-10-21T22:46:39.275742Z",
    "updated_at": "2026-10-21T22:46:39.275753Z"
  }
}
```

### Pay with Loyalty Points

`POST /api/payments/` · **Who:** Business admin, manager, cashier

`amount` = `loyalty_points` × `point_value` (a sent amount is ignored). Needs loyalty enabled, a customer on the order with enough points, `min_redeem_points` and `max_redeem_percent`. Refunding or deleting it returns the points. Only `status` and `notes` can change.

**Request:**

```json
{"order_id": "70c4355f-fa86-44dc-b491-41200704ce1d", "payment_method": "LOYALTY_POINTS", "loyalty_points": 50}
```

**Response** `201`:

```json
{
  "success": true,
  "message": "Created successfully",
  "data": {
    "id": "625abd6d-5c72-4230-be5a-175f553075b9",
    "amount": "50.00",
    "loyalty_points": 50,
    "payment_method": "LOYALTY_POINTS",
    "status": "COMPLETED",
    "…": "same fields as the Create Payment response"
  }
}
```

### Pay with Points and Money

`POST /api/payments/split/` · **Who:** Business admin, manager, cashier

Loyalty points plus cash, card or another method for one order, in one request. Two payments are created: the points one first, then the money one. If either part fails, neither is saved and no points are taken. The points follow the [Pay with Loyalty Points](#pay-with-loyalty-points) rules.

**Request:**

```json
{
  "order_id": "70c4355f-fa86-44dc-b491-41200704ce1d",
  "loyalty_points": 200,
  "payment_method": "CASH",
  "amount": "300.00",
  "transaction_reference": "",
  "notes": "Counter"
}
```

| Field                              | Required | Notes                                                                         |
| ---------------------------------- | -------- | ----------------------------------------------------------------------------- |
| `order_id`                         | Yes      |                                                                               |
| `loyalty_points`                   | Yes      | ≥ 1. Paid value = points × `point_value`.                                     |
| `payment_method`                   | Yes      | `CASH`, `CARD`, `MOBILE_BANKING`, `BANK_TRANSFER`, `OTHER` (not `LOYALTY_POINTS`). |
| `amount`                           | No       | Money part. Omitted: the rest of the order after the points.                  |
| `transaction_reference`, `notes` | No       | Saved on the money payment.                                                   |

**Response** `201`:

```json
{
  "success": true,
  "message": "Payment completed",
  "data": {
    "payments": [
      {"id": "625abd6d-5c72-4230-be5a-175f553075b9", "payment_method": "LOYALTY_POINTS", "loyalty_points": 200, "amount": "200.00", "status": "COMPLETED", "…": "same fields as Create Payment"},
      {"id": "a12a80e8-6d51-4608-8dc1-ddcd67af8394", "payment_method": "CASH", "loyalty_points": 0, "amount": "300.00", "status": "COMPLETED", "…": "same fields as Create Payment"}
    ],
    "order": {
      "id": "70c4355f-fa86-44dc-b491-41200704ce1d",
      "order_number": "ORD-20261024-0001",
      "payable_amount": "500.00",
      "paid_amount": "500.00",
      "payment_status": "PAID"
    }
  }
}
```

Errors `400`: the points errors of Pay with Loyalty Points (under `loyalty_points`, `payment_method` or `order_id`); `{"amount": ["Completed payments cannot exceed the order payable amount."]}`; `{"amount": ["The points already pay the whole order; use a points payment alone."]}`.

### List Payments

`GET /api/payments/?order_id=70c4355f-fa86-44dc-b491-41200704ce1d` · **Who:** Business admin, manager, cashier, super admin

Query parameters:

| Name                                                        | Notes                           |
| ----------------------------------------------------------- | ------------------------------- |
| `order_id`, `branch_id`, `status`, `payment_method` | Filters.                        |
| `search`                                                  | Order number, reference, notes. |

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
  "data": [{"id": "ccaaba10-95bc-469f-8ed3-df23ec2ee244", "…": "same fields as the Create Payment response"}]
}
```

### Get Payment

`GET /api/payments/{id}/` · **Who:** Business admin, manager, cashier, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "a12a80e8-6d51-4608-8dc1-ddcd67af8394", "…": "same fields as the Create Payment response"}
}
```

### Update Payment (PATCH)

`PATCH /api/payments/{id}/` · **Who:** Business admin, manager, cashier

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
    "id": "ccaaba10-95bc-469f-8ed3-df23ec2ee244",
    "status": "COMPLETED",
    "…": "same fields as the Create Payment response"
  }
}
```

### Update Payment (PUT)

`PUT /api/payments/{id}/` · **Who:** Business admin, manager, cashier

**Request:**

```json
{
  "order_id": "70c4355f-fa86-44dc-b491-41200704ce1d",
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
    "id": "a12a80e8-6d51-4608-8dc1-ddcd67af8394",
    "order_id": "70c4355f-fa86-44dc-b491-41200704ce1d",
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

`DELETE /api/payments/{id}/` · **Who:** Business admin, manager, cashier

Removes the record and recalculates the order. Use `status: REFUNDED` to keep history instead.

No request body.

**Response** `200`:

```json
{"success": true, "message": "Deleted successfully", "data": []}
```

## Kitchen

Each order gets one kitchen ticket automatically, and each order line a ticket item. Status changes flow back to the order lines (`kitchen_status`). Business admins, managers and kitchen staff work the kitchen; super admins can read.

Kitchen staff cannot read orders, so every ticket response (list, detail and every action) carries what the kitchen needs from its order: `order_type` (`DINE_IN`, `TAKEAWAY`, `DELIVERY`), `tables` (`[{"id", "table_number"}]`, empty for takeaway and delivery), `guest_count` and `waiter` (`{"id", "full_name"}` or `null`).

Ticket status: `NEW` → `ACCEPTED` → `IN_PROGRESS` → `READY` → `SERVED` (or `CANCELLED`). Item status: `PENDING` → `PREPARING` → `READY` → `SERVED` (or `CANCELLED`). Action bodies take an optional `note`. Cancelling items gives their stock back.

### List Kitchen Tickets

`GET /api/kitchen-tickets/?branch_id=165e207a-a417-4943-8137-1660d4a8c85c` · **Who:** Business admin, manager, kitchen, super admin

Query parameters:

| Name                                                            | Notes                                                                         |
| --------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| `branch_id`, `status`, `priority`, `order_id`, `date` | Filters.                                                                      |
| `ordering`                                                    | `ticket_number`, `priority`, `status`, `received_at`, `created_at`. |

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
      "id": "5af63c11-95a4-40af-a180-e8a9812398d9",
      "order_id": "70c4355f-fa86-44dc-b491-41200704ce1d",
      "order_number": "ORD-20261022-0001",
      "order_type": "DINE_IN",
      "tables": [{"id": "3f0c1b8e-2d4a-4c55-9a51-6c1f2b0d7e11", "table_number": "T4"}],
      "guest_count": 2,
      "waiter": {"id": "8b2f6d3a-41c7-4e0b-a8f5-2c9d7e6b1a04", "full_name": "Karim Hasan"},
      "business": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
      "branch": {
        "id": "165e207a-a417-4943-8137-1660d4a8c85c",
        "name": "Gulshan Branch",
        "address": "42 Food Street, Dhaka",
        "phone_number": "01700000010",
        "status": "active",
        "business_id": "0ef8c2f8-0222-4845-ad73-772e92045d8f",
        "business_name": "Demo Restaurant"
      },
      "ticket_number": "KIT-20261022-0001",
      "status": "NEW",
      "priority": "NORMAL",
      "received_at": "2026-10-21T22:46:39.119833Z",
      "accepted_at": null,
      "ready_at": null,
      "served_at": null,
      "notes": null,
      "items": [
        {
          "id": "cf86895a-225e-4994-ac1a-e0e3013d92b5",
          "order_item_id": "488197b2-7975-4b8d-9906-c3b7f5cf413b",
          "item_name": "Classic Beef Burger - Regular",
          "quantity": 2,
          "status": "PENDING",
          "addons": [{"id": "e9505183-066f-4a44-947e-fff68d2e992e", "name": "Extra Cheese"}],
          "modifiers": [{"id": "13cbab84-fa84-467f-8d20-84cdb8ef2b8b", "group_name": "Spice level", "name": "Hot"}],
          "started_at": null,
          "ready_at": null,
          "served_at": null,
          "note": "Well done",
          "assignments": [],
          "status_logs": [],
          "created_at": "2026-10-21T22:46:39.229872Z",
          "updated_at": "2026-10-21T22:46:39.229883Z"
        }
      ],
      "assignments": [],
      "created_at": "2026-10-21T22:46:39.119951Z",
      "updated_at": "2026-10-21T22:46:39.232453Z"
    }
  ]
}
```

### Get Kitchen Ticket

`GET /api/kitchen-tickets/{id}/` · **Who:** Business admin, manager, kitchen, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "5af63c11-95a4-40af-a180-e8a9812398d9", "…": "same fields as the List Kitchen Tickets response"}
}
```

### Update Kitchen Ticket (PATCH)

`PATCH /api/kitchen-tickets/{id}/` · **Who:** Business admin, manager, kitchen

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
    "id": "5af63c11-95a4-40af-a180-e8a9812398d9",
    "priority": "HIGH",
    "notes": "Birthday table",
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Create Kitchen Ticket (Not Allowed)

`POST /api/kitchen-tickets/` · **Who:** Business admin, manager, kitchen

Tickets are only created by orders.

No request body.

**Response** `405`:

```json
{"detail": "Kitchen tickets are created automatically when orders are created."}
```

### Accept Kitchen Ticket

`POST /api/kitchen-tickets/{id}/accept/` · **Who:** Business admin, manager, kitchen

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
    "id": "5af63c11-95a4-40af-a180-e8a9812398d9",
    "status": "ACCEPTED",
    "accepted_at": "2026-10-21T22:46:39.412105Z",
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Start Kitchen Ticket

`POST /api/kitchen-tickets/{id}/start/` · **Who:** Business admin, manager, kitchen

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
    "id": "5af63c11-95a4-40af-a180-e8a9812398d9",
    "status": "IN_PROGRESS",
    "items": [
      {
        "id": "cf86895a-225e-4994-ac1a-e0e3013d92b5",
        "order_item_id": "488197b2-7975-4b8d-9906-c3b7f5cf413b",
        "item_name": "Classic Beef Burger - Regular",
        "quantity": 2,
        "status": "PREPARING",
        "addons": [{"id": "e9505183-066f-4a44-947e-fff68d2e992e", "name": "Extra Cheese"}],
        "modifiers": [{"id": "13cbab84-fa84-467f-8d20-84cdb8ef2b8b", "group_name": "Spice level", "name": "Hot"}],
        "started_at": "2026-10-21T22:46:39.451230Z",
        "ready_at": null,
        "served_at": null,
        "note": "Well done",
        "assignments": [],
        "status_logs": [
          {
            "id": "dd91d135-1a31-4d8d-96a2-93b0e2133441",
            "previous_status": "PENDING",
            "new_status": "PREPARING",
            "changed_by_id": "f8eb1a9c-3db9-4fed-aa67-85170c757487",
            "changed_by_email": "cook@example.com",
            "note": "Started",
            "created_at": "2026-10-21T22:46:39.452769Z"
          }
        ],
        "created_at": "2026-10-21T22:46:39.229872Z",
        "updated_at": "2026-10-21T22:46:39.451672Z"
      }
    ],
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Mark Kitchen Ticket Ready

`POST /api/kitchen-tickets/{id}/mark-ready/` · **Who:** Business admin, manager, kitchen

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
    "id": "5af63c11-95a4-40af-a180-e8a9812398d9",
    "status": "READY",
    "ready_at": "2026-10-21T22:46:39.591205Z",
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Mark Kitchen Ticket Served

`POST /api/kitchen-tickets/{id}/mark-served/` · **Who:** Business admin, manager, kitchen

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
    "id": "5af63c11-95a4-40af-a180-e8a9812398d9",
    "status": "SERVED",
    "served_at": "2026-10-21T22:46:39.618072Z",
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Cancel Kitchen Ticket

`POST /api/kitchen-tickets/{id}/cancel/` · **Who:** Business admin, manager, kitchen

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
    "id": "13d31838-0330-47f9-8bed-93b4306c6486",
    "status": "CANCELLED",
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Assign Staff to Ticket

`POST /api/kitchen-tickets/{id}/assign-staff/` · **Who:** Business admin, manager, kitchen

`staff_id`: an active `KITCHEN` or `MANAGER` staff member of the branch.

**Request:**

```json
{"staff_id": "5ef78219-4a62-422c-80e3-4f2d592ca7cc", "note": "Grill station"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen staff assigned successfully",
  "data": {
    "id": "5af63c11-95a4-40af-a180-e8a9812398d9",
    "assignments": [
      {
        "id": "86945127-fe11-4f96-8864-2cb803bbadb3",
        "staff": {"id": "5ef78219-4a62-422c-80e3-4f2d592ca7cc", "full_name": "Kamal Cook", "…": "Staff object"},
        "assigned_by_id": "0fbfc1e6-679d-4e10-bfdb-4cc227fd0e7e",
        "assigned_at": "2026-10-21T22:46:39.431708Z",
        "unassigned_at": null,
        "is_active": true,
        "note": "Grill station",
        "created_at": "2026-10-21T22:46:39.431817Z",
        "updated_at": "2026-10-21T22:46:39.431828Z"
      }
    ],
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### Unassign Staff from Ticket

`POST /api/kitchen-tickets/{id}/unassign-staff/` · **Who:** Business admin, manager, kitchen

**Request:**

```json
{"staff_id": "5ef78219-4a62-422c-80e3-4f2d592ca7cc"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen staff unassigned successfully",
  "data": {
    "id": "5af63c11-95a4-40af-a180-e8a9812398d9",
    "assignments": [
      {
        "id": "86945127-fe11-4f96-8864-2cb803bbadb3",
        "staff": {"id": "5ef78219-4a62-422c-80e3-4f2d592ca7cc", "full_name": "Kamal Cook", "…": "Staff object"},
        "assigned_by_id": "0fbfc1e6-679d-4e10-bfdb-4cc227fd0e7e",
        "assigned_at": "2026-10-21T22:46:39.431708Z",
        "unassigned_at": "2026-10-21T22:46:39.649436Z",
        "is_active": false,
        "note": "Grill station",
        "created_at": "2026-10-21T22:46:39.431817Z",
        "updated_at": "2026-10-21T22:46:39.431828Z"
      }
    ],
    "…": "same fields as the List Kitchen Tickets response"
  }
}
```

### List Kitchen Ticket Items

`GET /api/kitchen-ticket-items/?ticket_id=5af63c11-95a4-40af-a180-e8a9812398d9` · **Who:** Business admin, manager, kitchen, super admin

Query parameters:

| Name                                     | Notes    |
| ---------------------------------------- | -------- |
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
      "id": "cf86895a-225e-4994-ac1a-e0e3013d92b5",
      "order_item_id": "488197b2-7975-4b8d-9906-c3b7f5cf413b",
      "item_name": "Classic Beef Burger - Regular",
      "quantity": 2,
      "status": "PREPARING",
      "addons": [{"id": "e9505183-066f-4a44-947e-fff68d2e992e", "name": "Extra Cheese"}],
      "modifiers": [{"id": "13cbab84-fa84-467f-8d20-84cdb8ef2b8b", "group_name": "Spice level", "name": "Hot"}],
      "started_at": "2026-10-21T22:46:39.451230Z",
      "ready_at": null,
      "served_at": null,
      "note": "Well done",
      "assignments": [],
      "status_logs": [
        {
          "id": "dd91d135-1a31-4d8d-96a2-93b0e2133441",
          "previous_status": "PENDING",
          "new_status": "PREPARING",
          "changed_by_id": "f8eb1a9c-3db9-4fed-aa67-85170c757487",
          "changed_by_email": "cook@example.com",
          "note": "Started",
          "created_at": "2026-10-21T22:46:39.452769Z"
        }
      ],
      "created_at": "2026-10-21T22:46:39.229872Z",
      "updated_at": "2026-10-21T22:46:39.451672Z"
    }
  ]
}
```

### Get Kitchen Ticket Item

`GET /api/kitchen-ticket-items/{id}/` · **Who:** Business admin, manager, kitchen, super admin

**Response** `200`:

```json
{
  "success": true,
  "message": "Data retrieved successfully",
  "data": {"id": "cf86895a-225e-4994-ac1a-e0e3013d92b5", "…": "same fields as the List Kitchen Ticket Items response"}
}
```

### Update Kitchen Ticket Item (PATCH)

`PATCH /api/kitchen-ticket-items/{id}/` · **Who:** Business admin, manager, kitchen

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
    "id": "cf86895a-225e-4994-ac1a-e0e3013d92b5",
    "note": "Medium well",
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Create Kitchen Ticket Item (Not Allowed)

`POST /api/kitchen-ticket-items/` · **Who:** Business admin, manager, kitchen

No request body.

**Response** `405`:

```json
{"detail": "Kitchen ticket items are created automatically from order items."}
```

### Start Kitchen Ticket Item

`POST /api/kitchen-ticket-items/{id}/start/` · **Who:** Business admin, manager, kitchen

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
    "id": "cf86895a-225e-4994-ac1a-e0e3013d92b5",
    "status": "PREPARING",
    "started_at": "2026-10-21T22:46:39.451230Z",
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Mark Kitchen Ticket Item Ready

`POST /api/kitchen-ticket-items/{id}/mark-ready/` · **Who:** Business admin, manager, kitchen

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
    "id": "cf86895a-225e-4994-ac1a-e0e3013d92b5",
    "status": "READY",
    "ready_at": "2026-10-21T22:46:39.539045Z",
    "status_logs": [
      {
        "id": "3211d631-bcbb-413a-b85c-c178a210669d",
        "previous_status": "PREPARING",
        "new_status": "READY",
        "changed_by_id": "f8eb1a9c-3db9-4fed-aa67-85170c757487",
        "changed_by_email": "cook@example.com",
        "note": "Ready for pickup",
        "created_at": "2026-10-21T22:46:39.540459Z"
      }
    ],
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Mark Kitchen Ticket Item Served

`POST /api/kitchen-ticket-items/{id}/mark-served/` · **Who:** Business admin, manager, kitchen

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
    "id": "cf86895a-225e-4994-ac1a-e0e3013d92b5",
    "status": "SERVED",
    "served_at": "2026-10-21T22:46:39.558085Z",
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Cancel Kitchen Ticket Item

`POST /api/kitchen-ticket-items/{id}/cancel/` · **Who:** Business admin, manager, kitchen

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
    "id": "fe976edd-3b3a-4d2a-9c75-8e426fea997c",
    "status": "CANCELLED",
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Assign Staff to Ticket Item

`POST /api/kitchen-ticket-items/{id}/assign-staff/` · **Who:** Business admin, manager, kitchen

**Request:**

```json
{"staff_id": "5ef78219-4a62-422c-80e3-4f2d592ca7cc", "note": "Patties"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen staff assigned successfully",
  "data": {
    "id": "cf86895a-225e-4994-ac1a-e0e3013d92b5",
    "assignments": [
      {
        "id": "3697f4cf-02fa-4bc7-9f39-a920f3755856",
        "staff": {"id": "5ef78219-4a62-422c-80e3-4f2d592ca7cc", "full_name": "Kamal Cook", "…": "Staff object"},
        "assigned_by_id": "0fbfc1e6-679d-4e10-bfdb-4cc227fd0e7e",
        "assigned_at": "2026-10-21T22:46:39.507310Z",
        "started_at": null,
        "completed_at": null,
        "is_active": true,
        "note": "Patties",
        "created_at": "2026-10-21T22:46:39.507428Z",
        "updated_at": "2026-10-21T22:46:39.507440Z"
      }
    ],
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Unassign Staff from Ticket Item

`POST /api/kitchen-ticket-items/{id}/unassign-staff/` · **Who:** Business admin, manager, kitchen

**Request:**

```json
{"staff_id": "5ef78219-4a62-422c-80e3-4f2d592ca7cc"}
```

**Response** `200`:

```json
{
  "success": true,
  "message": "Kitchen staff unassigned successfully",
  "data": {
    "id": "cf86895a-225e-4994-ac1a-e0e3013d92b5",
    "assignments": [
      {
        "id": "3697f4cf-02fa-4bc7-9f39-a920f3755856",
        "staff": {"id": "5ef78219-4a62-422c-80e3-4f2d592ca7cc", "full_name": "Kamal Cook", "…": "Staff object"},
        "assigned_by_id": "0fbfc1e6-679d-4e10-bfdb-4cc227fd0e7e",
        "assigned_at": "2026-10-21T22:46:39.507310Z",
        "started_at": "2026-10-21T22:46:39.522958Z",
        "completed_at": "2026-10-21T22:46:39.539045Z",
        "is_active": false,
        "note": "Patties",
        "created_at": "2026-10-21T22:46:39.507428Z",
        "updated_at": "2026-10-21T22:46:39.507440Z"
      }
    ],
    "…": "same fields as the List Kitchen Ticket Items response"
  }
}
```

### Kitchen Dashboard

`GET /api/kitchen-dashboard/?branch_id=165e207a-a417-4943-8137-1660d4a8c85c` · **Who:** Business admin, manager, kitchen, super admin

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

Read-only reports. Business admins see all branches (or one with `branch_id`); managers, inventory managers and warehouse incharges see their own branches. Super admins must pass `business_id` or `branch_id`. Every report includes the business `currency`.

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
    "branches": [{"id": "14b9da8b-eb92-48f6-a7a2-7c04c9cf8f4a", "name": "Airport Branch", "time_zone": "Asia/Dhaka"}],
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
        "menu_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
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
        "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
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
        "menu_item_id": "24ffede7-44d0-47a4-b91b-bb8e6e5446a5",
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

`GET /api/reports/inventory/?branch_id=165e207a-a417-4943-8137-1660d4a8c85c` · **Who:** Business admin, manager, inventory manager, warehouse incharge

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
        "warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
        "warehouse_name": "Gulshan Main Store",
        "branch_id": "165e207a-a417-4943-8137-1660d4a8c85c",
        "branch_name": "Gulshan Branch",
        "items": 2,
        "stock_value": "5570.00"
      }
    ],
    "low_stock": [
      {
        "ingredient_id": "9bc0f57c-8338-4219-a7e5-95d2f7ec4f91",
        "ingredient_name": "Burger bun",
        "unit": "pc",
        "warehouse_id": "298d716c-c469-4b43-a898-ee57bb55664a",
        "warehouse_name": "Gulshan Main Store",
        "branch_name": "Gulshan Branch",
        "quantity": "22.000",
        "reorder_level": "30.000"
      }
    ],
    "movements": [{"movement_type": "ADJUSTMENT_OUT", "count": 1, "value": "-1125.00"}],
    "top_wastage": [
      {
        "ingredient_id": "39198fba-b11e-45c0-862b-b3edfe80285f",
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

`GET /api/reports/purchases/` · **Who:** Business admin, manager, inventory manager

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
        "supplier_id": "2dd4fdf8-4ea8-473a-a43d-a761ad198589",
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

| User                      | Receives                                                |
| ------------------------- | ------------------------------------------------------- |
| Business admin            | All branches of the business, or only `branch_id`.    |
| Manager, cashier, kitchen | Their own branches. Other roles are refused (`4403`). |
| Super admin               | Must pass `branch_id`.                                |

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

| `type`                                                                  | When                                                                           | Extra fields                                              |
| ------------------------------------------------------------------------- | ------------------------------------------------------------------------------ | --------------------------------------------------------- |
| `order.created`, `order.updated`                                      | An order is created or changed, including payments added, refunded or deleted. | `order_number`, `order_type`, `payment_status`      |
| `order.deleted`                                                         | An order is deleted.                                                           | `order_number`                                          |
| `kitchen_ticket.created`, `kitchen_ticket.updated`                    | A ticket is created, or it or one of its items changes.                        | `ticket_number`, `order_id`, `status`, `priority`; `created` also has `order_type` and `table_numbers` (e.g. `["T4"]`) |
| `kitchen_ticket.deleted`                                                | A ticket is deleted.                                                           | `ticket_number`                                         |
| `reservation.created`, `reservation.updated`, `reservation.deleted` | A reservation changes (table `RESERVED` status may change).                  | `status`, `reservation_date`, `reservation_time`    |

- Events are sent after the change is saved, at most one per record per request.
- Send `{"type": "ping"}` every 30–60 seconds; the server answers `{"type": "pong"}`.
- Events missed while disconnected are not replayed: refetch the screen's data after reconnecting.

## OpenAPI and Swagger

| URL              | What                                                                               |
| ---------------- | ---------------------------------------------------------------------------------- |
| `/api/docs/`   | Swagger UI. Click **Authorize** and paste an access token to try endpoints.  |
| `/api/redoc/`  | ReDoc reference.                                                                   |
| `/api/schema/` | OpenAPI 3 spec (YAML; `?format=json` for JSON), e.g. to generate a typed client. |

The spec is generated from the code and lists every endpoint, parameter and field. Business rules and examples are in this document. On production these URLs need `API_DOCS_PUBLIC=True` on the server; otherwise they return `404`.
