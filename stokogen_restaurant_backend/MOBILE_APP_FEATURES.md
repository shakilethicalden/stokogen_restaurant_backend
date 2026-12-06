# StokoGen Mobile App: System Overview and Features

This document is for the team building the StokoGen mobile app (Android / iOS). It explains **what the system is**, **who uses the app**, and **every feature the app should have, role by role**, with the business rules the screens must follow.

How to call the backend (endpoints, request and response samples, login/session handling, live updates) is in the companion file: **[MOBILE_API_REFERENCE.md](MOBILE_API_REFERENCE.md)**.

---

## Contents

1. [System overview](#1-system-overview)
2. [Who uses the app](#2-who-uses-the-app)
3. [Access by role](#3-access-by-role)
4. [Navigation per role](#4-navigation-per-role)
5. [Features every user gets](#5-features-every-user-gets)
6. [Super Admin features](#6-super-admin-features)
7. [Business Admin features](#7-business-admin-features)
8. [Manager features](#8-manager-features)
9. [Cashier features](#9-cashier-features)
10. [Kitchen features](#10-kitchen-features)
11. [Waiter features](#11-waiter-features)
12. [Inventory Manager and Warehouse Incharge features](#12-inventory-manager-and-warehouse-incharge-features)
13. [Business rules and status flows](#13-business-rules-and-status-flows)
14. [A typical day, end to end](#14-a-typical-day-end-to-end)
15. [Not in the system yet](#15-not-in-the-system-yet)
16. [Suggested release plan](#16-suggested-release-plan)
17. [QA checklist](#17-qa-checklist)

---

## 1. System overview

StokoGen is a **multi-restaurant SaaS platform** for running restaurants: menu, orders and POS, kitchen, tables and reservations, payments and loyalty, inventory and purchasing, staff and attendance, and reports.

### How the data is organised

```
Platform (run by Super Admins)
 ├─ Plans, plan limits, coupons, platform settings, announcements
 └─ Business  (one restaurant company, owned by one Business Admin)
     ├─ Subscription  (which plan, until when)  +  invoices and payments to the platform
     ├─ Loyalty settings, currency, time zone
     └─ Branch  (one outlet; can have its own time zone and VAT %)
         ├─ Tables, warehouses
         ├─ Menu (categories, items, variants, addons, modifiers, combos, offers)
         ├─ Staff (manager, cashier, waiter, kitchen, inventory manager, warehouse incharge)
         ├─ Customers, reservations, orders, payments, kitchen tickets
         └─ Ingredients stock, recipes, suppliers, purchase orders, transfers
```

- **Every business is separate.** A user only ever sees their own business. Staff only see the branch(es) they are assigned to. The Business Admin sees all branches. Super Admins see every business.
- **Subscriptions and plan limits.** Each business buys a plan (`Starter`, `Business`, `Enterprise`, monthly or yearly; `Trail` is used only for free trials). A plan can limit the number of products, branches, tables, staff, customers and suppliers, and the monthly number of purchase orders and sales. When a limit is reached, creating more is refused until the plan is upgraded.
- **Subscription state.** When a subscription ends there are a few grace days, then the business becomes **read-only** (it can still see its data but not change anything) until it renews. A Super Admin can also **suspend** a business.
- **Money.** Each business has its own currency (e.g. BDT) for menu prices, orders and reports. What the platform charges businesses for subscriptions is in Indian Rupees (INR). The two are never converted.
- **Time.** Each business has a time zone, and each branch can have its own. Order numbers, reservations, shifts and reports use the **branch local time**.
- **Live updates.** Orders, kitchen tickets and reservations update instantly on other devices (POS, kitchen screen, floor view) without refreshing.
- **Emails.** The system emails login details (temporary passwords), password OTPs, receipts, invoices, payment reminders and announcements.
- **Web portal.** The existing web portal (https://stokgen-resturent-portal.vercel.app/) uses the same backend. Everything in the web portal can be built in the app.

### What the app is not

It is an app for **people who run restaurants and the platform**, not for restaurant customers. The backend has no customer-facing ordering API (see [section 15](#15-not-in-the-system-yet)). Customers only see a **public invoice link** that staff can share with them.

---

## 2. Who uses the app

| Role | Works at | Uses the app for |
|---|---|---|
| **Super Admin** | Platform | Runs the SaaS: businesses, subscriptions, invoices and payments, plans, coupons, income dashboards, announcements, audit log. Can view any restaurant's data (read-only). |
| **Business Admin** | Whole business | The restaurant owner: everything in every branch, plus the business profile, loyalty settings and their own subscription billing. |
| **Manager** | Assigned branch(es) | Runs a branch: POS, kitchen, tables, menu, staff, shifts, inventory, reports. |
| **Cashier** | Assigned branch | Front desk / POS: orders, payments, receipts, reservations, customers, table release. |
| **Kitchen** | Assigned branch | Kitchen screen: receives and prepares orders. |
| **Waiter** | Assigned branch | Only their own shifts and clock in / clock out. |
| **Inventory Manager** | Assigned branch | Suppliers, purchase orders, ingredients, recipes, stock. |
| **Warehouse Incharge** | Assigned branch | Stock inside the warehouses: receiving, counts, wastage, transfers. |

All users log in with **email and password**. New Business Admins and staff receive a **temporary password by email** and must change it on first login.

---

## 3. Access by role

**W** = view and change, **R** = view only, **own** = only their own records, **–** = no access. Staff only see their own branch(es).

| Module | Super Admin | Business Admin | Manager | Cashier | Kitchen | Inventory Mgr | Warehouse | Waiter |
|---|---|---|---|---|---|---|---|---|
| Platform: plans, coupons, businesses, subscriptions, invoices, income, settings, announcements, audit log | W | – | – | – | – | – | – | – |
| Own subscription billing (invoices, plan requests) | – | W | – | – | – | – | – | – |
| Business profile, loyalty settings | R | W | – | R (loyalty) | – | – | – | – |
| Home dashboard | R (any business) | R | R | – | – | – | – | – |
| Branches | R | W | W (edit own) | R | R | R | R | – |
| Tables | R | W | W | R + release | – | – | – | – |
| Warehouses | R | W | W | – | – | R | R | – |
| Menu | R | W | W | R | R | R | – | – |
| Staff, shifts, attendance (manage) | R | W | W | – | – | – | – | – |
| My shifts, clock in / out | – | – | own | own | own | own | own | own |
| Customers, reservations, orders, payments, receipts | R | W | W | W | – | – | – | – |
| Kitchen tickets | R | W | W | – | W | – | – | – |
| Suppliers, supplier payments, recipes | R | W | W | – | – | W | – | – |
| Ingredients, units, purchase orders | R | W | W | – | – | W | R | – |
| Stock, goods received, adjustments, consumption, wastage, transfers | R | W | W | – | – | W | W | – |
| Sales, payments, top-items reports | R | R | R | – | – | – | – | – |
| Inventory report | R | R | R | – | – | R | R | – |
| Purchases report | R | R | R | – | – | R | – | – |
| Live updates | yes (one branch at a time) | yes | yes | yes | yes | – | – | – |

Hide any feature a role cannot use, instead of showing it and failing.

---

## 4. Navigation per role

Suggested bottom navigation. "More" opens a menu with the remaining modules for that role.

| Role | Tabs |
|---|---|
| Super Admin | Income · Businesses · Invoices · Customers overview · More (plan requests, plans, coupons, announcements, audit log, settings, super admins) |
| Business Admin | Dashboard · Orders · Tables · Reports · More (menu, staff, inventory, branches, billing, settings) |
| Manager | Dashboard · POS · Kitchen · Inventory · More |
| Cashier | POS · Orders · Tables · Reservations · More (customers, my shift) |
| Kitchen | Tickets · Kitchen dashboard · My shift |
| Inventory Manager | Stock · Purchase orders · Suppliers · Reports · My shift |
| Warehouse Incharge | Stock · Goods received · Transfers · My shift |
| Waiter | My shift |

---

## 5. Features every user gets

**Login and account**
- Login with email and password.
- **First login:** if the account has a temporary password, the app must show the change-password screen first; nothing else works until the password is changed.
- **Change password** in 3 steps: request a 6-digit code by email → enter the code → set the new password. The code is valid 10 minutes; 5 wrong tries cancels it; at most 5 codes per hour.
- **Forgot password** on the login screen, with the same 3 steps.
- After a password change, the user is signed out everywhere and must log in again.
- Stay logged in for up to 7 days of inactivity; logout from the profile screen.

**Branch switch** (Business Admin, multi-branch Manager, Super Admin viewing a business): pick the branch to work in; the app remembers it.

**Subscription banner** (all business users):

| State | What the app shows |
|---|---|
| Active | Nothing (owner may see "N days left" when close to the end) |
| Grace | Yellow banner: "Your subscription has ended. Renew within N days." |
| Expired | Red banner: "Read-only. Renew the subscription to make changes." All create/edit/delete buttons disabled. |
| Suspended | Red banner with the suspension reason. Read-only. |

**Announcements:** messages from the platform shown as a banner (colour by level: info, warning, critical). Dismissible.

**Profile:** email, role, branch, business, subscription status, change password, logout, app version.

**Offline banner:** the app needs internet for actions; show a clear banner when offline.

---

## 6. Super Admin features

The Super Admin runs the platform. Charges are in **INR**. There is **no online payment gateway**: when a business pays (UPI, bank transfer, cash, card, cheque), the Super Admin records the payment by hand.

Three records drive billing:

| Record | Answers |
|---|---|
| **Subscription** | What may this business use, and until when? |
| **Invoice** | What does the business owe the platform? |
| **Payment** | What money was actually received (or refunded)? Income = payments − refunds. |

### 6.1 Income dashboard (home)
- Income for a period: gross, refunds, net, number of payments, growth % vs the previous period, all-time totals.
- **MRR** (monthly recurring revenue), **ARR**, paying businesses, average revenue per business.
- Outstanding and overdue unpaid invoices.
- Upcoming renewals (next 30 days).
- Coupon discounts given and most used coupons.
- Income split by plan and by payment method; monthly chart for the last 12 months.
- **Export** all payments and refunds of a period as CSV (open the phone's share sheet so it can be emailed or saved).

### 6.2 Customers overview
- Businesses by status: active paid, trial, grace, expired, suspended, no subscription.
- Sign-ups per month, trial conversion rate, churn (count, rate, lost MRR).
- Plan movements: new, renewal, upgrade, downgrade, switch.
- Plan distribution.
- **At risk** list: plans ending within 7 days, businesses in grace, businesses with no orders in 14 days.
- **Upsell** list: businesses using 80%+ of a plan limit.

### 6.3 Businesses
- List and search all businesses; filter by subscription status.
- **Register a business:** owner email, business name, contact person, address, phone, email, website, time zone, currency, optional plan and coupon. The owner's login details are emailed automatically.
- **Business detail (insights):** owner and last login, subscription state, plan usage vs limits, total billed / paid / outstanding, last payment, trials given, recent invoices, activity (branches, staff, customers, orders in the last 30 days, last order), recent audit entries.
- Actions on a business:
  - **Change subscription** (new plan, upgrade, downgrade), optionally with a coupon and with the payment already received.
  - **Grant free trial** (any plan, number of days).
  - **Extend** by N days with a reason (outage, goodwill).
  - **Suspend** with a reason / **Reactivate**.
  - **Resend login details** (new temporary password emailed to the owner).
  - Edit business details.
- **View restaurant data (read-only):** a Super Admin can open any business and browse its branches, menu, orders, kitchen, inventory and reports, to help with support. They cannot change restaurant data.

### 6.4 Invoices and payments
- List invoices; filter by status, kind, overdue, business, dates; search.
- Invoice status: `UNPAID` → `PARTIALLY_PAID` → `PAID`, or `VOID`, or `REFUNDED`.
- Invoice kind: `SUBSCRIPTION` (created when a subscription is set up) or `PLAN_REQUEST` (a business asked for a plan itself).
- Actions: **record payment** (method, amount, reference such as UTR / UPI reference; part payments allowed), **record refund** (optionally end the subscription), **void** (only before any payment), **email** the invoice, **print / save as PDF**.
- **Payments ledger:** every payment and refund.

### 6.5 Plan requests inbox
- Businesses can request a plan from their billing page. Each request is an unpaid `PLAN_REQUEST` invoice.
- The plan starts automatically when the Super Admin records the **full** payment. To reject a request, void the invoice with a reason.
- Show a badge with the number of open requests.

### 6.6 Plans and plan limits
- Create and edit plans: name (`Trail`, `Starter`, `Business`, `Enterprise`), billing cycle (monthly / yearly), price.
- Set limits per plan: products, branches, tables, staff, customers, suppliers (total), purchase orders and sales (per month). No limit = unlimited.

### 6.7 Coupons
- Create discount coupons: fixed amount or percentage, for subscriptions.

### 6.8 Announcements
- Send a message to **all** businesses or **selected** ones, with a level (info, warning, critical), optional start and end time, and an optional one-time email to the owners.

### 6.9 Audit log
- Who did what and when: trials, subscription changes, extensions, suspensions, payments, refunds, voids, plan and coupon changes, settings, announcements, super admin changes. Filter by action, business and date.

### 6.10 Platform settings
- Company details printed on invoices (name, address, email, phone, GSTIN).
- Payment instructions (UPI ID, bank account, IFSC) shown on invoices and to businesses.
- Defaults: trial length, grace days, reminder days, invoice due days.

### 6.11 Super admins
- List super admins, add a new one, deactivate / reactivate (cannot deactivate yourself or the last active one).

### 6.12 Mobile-specific ideas for Super Admin
- Badge / list for new plan requests and overdue invoices on the home screen.
- Quick "Record payment" from an invoice with the reference copied from a UPI app.
- Call / email the business owner from the business detail screen.

---

## 7. Business Admin features

The restaurant owner. Has everything the Manager has (section 8), in **all branches**, plus:

**Business**
- Business profile: name, contact, address, phone, email, website, logo (photo upload, max 2 MB), time zone, currency.
- Branches: create, edit, delete; each with address, phone, opening and closing time, VAT %, time zone, map link.
- **Loyalty program settings:** turn on/off, points earned per amount spent (e.g. 1 point per 100), money value of one point, minimum points to redeem, maximum % of a bill payable with points.
- Plan usage: how much of each plan limit is used (e.g. "2 of 3 branches").

**Subscription billing** (pays the platform)
- See invoices, print them, see how to pay (UPI / bank details).
- Check a coupon, **request a plan** (new, renew, upgrade, downgrade), cancel a request before paying.
- Works even when the subscription has **expired**, so the owner can renew without calling support. Not available when **suspended**.

**Dashboard (all branches or one)**
- Sales today (orders, gross, discount, tax, net, paid, outstanding, average order value, collected), compared with yesterday.
- Open (unpaid) orders and amount due.
- Tables occupied / reserved / available.
- Reservations today, kitchen ticket counts, low-stock count, top items today.

**Reports:** sales, payments by method, top-selling items, inventory, purchases, for any date range up to a year.

A Business Admin has no staff profile, so they do not clock in / out.

---

## 8. Manager features

Everything inside their branch(es):

- **POS, orders, payments, receipts, tables, reservations, customers:** same as the Cashier (section 9).
- **Kitchen:** same as Kitchen staff (section 10), plus changing ticket priority.
- **Menu management:**
  - Categories, menu items (name, description, photo, SKU, preparation time, available hours, featured).
  - Variants (sizes, each with its own price and optional discount price), addons (extra paid items), modifier groups and options (e.g. "Spice level: Mild / Medium / Hot", required or optional, min/max choices, extra price).
  - Combo meals, offers / discount codes (percentage or fixed, minimum order amount, max discount, valid dates).
  - **Quick "Sold out" toggle** for an item (very useful on mobile).
  - Trash: restore deleted items.
- **Staff:** add staff with role and branch (login details are emailed automatically), edit, deactivate, resend login details.
- **Shifts:** create shifts (single or bulk for a week), view the roster.
- **Attendance:** see who is clocked in, edit or add records by hand, attendance summary (worked, late, left early).
- **Branch settings:** tables (number, capacity, Indoor / Outdoor / VIP), warehouses, opening hours, VAT.
- **Inventory:** everything in section 12.
- **Dashboard and reports** for their branches.
- Own clock in / out.

Managers cannot create or delete branches, change the business profile, subscription or loyalty settings.

---

## 9. Cashier features

The main POS user.

### 9.1 Take an order (POS)
- Browse the menu by category; search items. Sold-out items are shown greyed out; items outside their available hours cannot be ordered.
- Pick variant (size), addons and modifiers. Required modifier groups must be filled; default options are pre-selected.
- Combos can be added as one line.
- Quantity and a note per line ("well done", "no onion").
- **Order type:** Dine In (needs one or more **available** tables), Takeaway, Delivery, Online.
- Optional: customer (search by phone or add new), guest count, offer code, service charge, delivery charge, order note.
- Place the order. The **server calculates the final amounts** (subtotal, discount, VAT, charges, total); show those after placing.
- When an order is placed: its tables become **Occupied**, a **kitchen ticket** is created automatically and appears on the kitchen screen, and ingredient stock is deducted.

### 9.2 Manage orders
- Order list with filters: unpaid / partly paid / paid, order type, table, customer, search by order number.
- Order detail: items with live kitchen progress per item (pending, preparing, ready, served), amounts, payments.
- Edit an order (add or remove items, change customer, notes). The total cannot go below what has already been paid.
- Delete an order (returns stock and loyalty points, frees tables).

### 9.3 Payments
- Payment methods: Cash, Card, Mobile Banking, Bank Transfer, Loyalty Points, Other.
- **Split payments:** several payments for one order (e.g. part card, part cash).
- **Pay with loyalty points**, or **points + money** in one step (needs loyalty turned on and a customer on the order).
- The screen shows total, paid and due. Paying more than the due amount is not allowed; for cash, the app can show the change to give back.
- Refund a payment.
- Payment status of the order: Unpaid, Partial, Paid, Refunded.
- Customers earn loyalty points automatically when they pay.

### 9.4 Receipts
- **Pre-bill** before payment and **receipt** after, with business logo, branch, items, discount, VAT, charges, payments, loyalty points earned / used.
- Print on a **Bluetooth / USB thermal printer** (80 mm) or a normal printer.
- **Email** the receipt to the customer.
- **Share a public invoice link** (WhatsApp, SMS); the customer can open it without logging in.

### 9.5 Tables (floor view)
- All tables of the branch with colours: Available, Occupied, Reserved.
- Tap a table to see its open order.
- **Release table** after the guests leave (see [13.2](#132-table-lifecycle)).

### 9.6 Reservations
- Check **which tables are free** for a date, time, duration and number of guests.
- Create a reservation for a customer or a guest (name + phone): date, time, duration (default 90 minutes), guests, tables, source (phone, web, app, walk-in), note.
- Confirm, edit, cancel, mark **no-show**.
- When the guest arrives: **seat the reservation**, which creates the order with the reserved tables and customer.

### 9.7 Customers
- Search, add, edit customers (name, phone, email, address).
- Loyalty points balance and history; manual points adjustment.

### 9.8 My shift
- Clock in / out, see own shifts (section 11).

---

## 10. Kitchen features

Usually a tablet on the kitchen wall, always on.

- **Ticket board:** new orders appear automatically with a sound. Each ticket shows ticket number, order number, order type, table(s), guest count, waiter, priority (Low, Normal, High, Urgent), time received, notes, and items with addons, modifiers and notes.
- **Ticket actions:** Accept → Start cooking → Ready → Served, or Cancel.
- **Item actions:** start, ready, served or cancel single items (useful when items are ready at different times). Cancelling an item returns its stock.
- Assign a ticket or item to a cook.
- Item progress is shown to the cashier on the order screen.
- **Kitchen dashboard:** counts of new, accepted, in progress, ready, served, cancelled and delayed tickets, average preparation time.
- Timer per ticket; highlight late tickets; keep the screen awake.
- Own clock in / out.

Important: the cashier can release a table only after its ticket is **Served**, so the kitchen must mark tickets served.

---

## 11. Waiter features

The backend gives waiters **no access** to orders, menu or tables. In the app, a waiter can only:

- See their **current or next shift** and whether they are on duty.
- **Clock in** (with an optional note, e.g. "bus was late") and **clock out**. The app shows late minutes, worked minutes, left-early minutes.
- See their list of shifts and attendance history.

(Waiters can still be linked to an order by the cashier or manager, for reporting.)

---

## 12. Inventory Manager and Warehouse Incharge features

| Feature | Inventory Manager | Warehouse Incharge |
|---|---|---|
| Stock list per warehouse; **low-stock alerts** | W | W |
| Stock movement history | R | R |
| **Receive goods** against a purchase order (GRN) | W | W |
| Stock adjustment (after a physical count) | W | W |
| Consumption and **kitchen wastage** logging | W | W |
| **Transfers** between branches | W | W |
| Ingredients, categories, units | W | R |
| Purchase orders | W | R |
| Suppliers, supplier statement and payments | W | – |
| Recipes (which ingredients each menu item uses) | W | – |
| Inventory report | R | R |
| Purchases report | R | – |
| Own clock in / out | own | own |

How stock moves:
- **In:** goods received, transfers in, positive adjustments.
- **Out:** orders (automatically, from recipes), consumption, wastage, transfers out, negative adjustments.
- Cancelling or deleting an order (or cancelling a kitchen item) returns its stock.

Good mobile use cases: receiving goods at the door, stock counts in the store room, logging wastage in the kitchen, low-stock alerts on the home screen, barcode scanning of SKUs.

---

## 13. Business rules and status flows

### 13.1 Order lifecycle

```
Order placed ──► tables OCCUPIED, kitchen ticket NEW, stock deducted
      │
      ├─ payments added ──► payment status UNPAID → PARTIAL → PAID   (refund → REFUNDED)
      │
      ├─ kitchen ticket SERVED
      │
      └─ cashier releases table ──► tables AVAILABLE
```

- Order numbers look like `ORD-20261022-0001` (branch local date + counter).
- An order has no separate "status"; use payment status and kitchen progress.
- Totals are always calculated by the server:
  - line total = (variant price + addons + modifier extras) × quantity
  - discount from the offer, or a manual discount (not both)
  - VAT = (subtotal − discount) × branch VAT %
  - total = subtotal − discount + VAT + service charge + delivery charge
- Paid amount can never be more than the total.

### 13.2 Table lifecycle

```
AVAILABLE ──order placed──► OCCUPIED ──ticket served + release──► AVAILABLE
AVAILABLE ──reservation within 30 min──► RESERVED ──seat reservation──► OCCUPIED
```

- A dine-in order needs **Available** tables.
- **Tables stay Occupied after payment.** They must be released by hand, and only after the kitchen ticket is Served (or Cancelled).
- **Until a table is released, no new order can be placed on it.**

### 13.3 Kitchen ticket flow

```
Ticket:  NEW → ACCEPTED → IN_PROGRESS → READY → SERVED      (or CANCELLED)
Item:    PENDING → PREPARING → READY → SERVED              (or CANCELLED)
```

Ticket numbers look like `KIT-20261022-0001`. Every order gets one ticket automatically; tickets are never created by hand.

### 13.4 Reservation flow

```
PENDING → CONFIRMED → COMPLETED (guest seated, order created)
                    → CANCELLED / NO_SHOW
```

- Date and time are in branch local time; duration 15–720 minutes (default 90).
- Not more than 15 minutes in the past, inside branch opening hours.
- Reserved tables must have enough total capacity for the guests.
- A table cannot have two overlapping active reservations (back-to-back is fine).

### 13.5 Payments and loyalty
- Loyalty is off until the Business Admin turns it on.
- Points are earned on payments (e.g. 1 point per 100 spent).
- Points can pay part or all of a bill, limited by the minimum points to redeem and the maximum % of the bill.
- Refunding or deleting a points payment gives the points back.

### 13.6 Subscription and plan limits
- Active → (end date) → Grace (a few days, full access) → Expired (read-only).
- Trials end straight into Expired (no grace).
- Suspended = read-only with a reason, until a Super Admin reactivates.
- Plan limits block creating more products, branches, tables, staff, customers, suppliers, and monthly purchase orders or sales. The message tells the user which limit was reached; the owner must upgrade.

### 13.7 Platform billing (Super Admin)
- Invoice: `UNPAID` → `PARTIALLY_PAID` → `PAID`; or `VOID` (only before any payment); or `REFUNDED` (fully refunded).
- A plan request activates the plan only when fully paid. One open plan request per business at a time.
- A payment can never exceed the balance due; a refund never exceeds what was paid.
- Renewing the same plan before it ends adds the new period after the current end date.

---

## 14. A typical day, end to end

1. **Super Admin** registers the restaurant → the owner gets login details by email.
2. **Business Admin** logs in, changes the temporary password, sets up branches, tables, menu, staff, recipes and loyalty.
3. **Staff** log in (temporary password → change) and **clock in**.
4. **Cashier** takes a reservation or a walk-in and places an order on a table.
5. **Kitchen** gets the ticket instantly, cooks, marks items ready and the ticket **Served**.
6. **Cashier** takes payment (cash, card, mobile banking, points, or a mix), prints or shares the receipt.
7. **Cashier** releases the table for the next guests.
8. **Inventory Manager / Warehouse** receives goods, logs wastage, checks low stock.
9. **Staff** clock out.
10. **Business Admin / Manager** check the dashboard and reports.
11. **Super Admin** records subscription payments, handles plan requests and watches the income dashboard.

---

## 15. Not in the system yet

| Missing | Effect on the app |
|---|---|
| **Push notifications** | No alerts while the app is closed (new kitchen ticket, reservation, plan request, low stock). Live updates work only while the app is open. Needs backend work. |
| **Protection against duplicate submits** | If the network drops after "Place order" or "Pay", retrying could create a duplicate. The app must block double taps and check before resubmitting. |
| **Offline mode** | Orders and payments need internet. |
| **Customer-facing ordering** | No customer app / online ordering for diners. |
| **Price preview before placing an order** | The cart total is an estimate until the server returns the order. |
| **Staff "my profile"** | Staff cannot read their own staff record (name etc.); show email, or the name from the attendance screen. |
| **Online payment gateway for subscriptions** | Super Admin records payments by hand. |
| **Force-update / minimum app version** | Cannot force old app versions to update after an API change. |

---

## 16. Suggested release plan

**Release 1: front of house (MVP)**
- Login, first-login password change, forgot password, logout, role-based navigation, branch switch, subscription banner, announcements
- POS, order list and detail, edit order, payments (split, loyalty), receipts (thermal print, share link)
- Floor view and table release
- Kitchen screen with live updates and sound
- Clock in / out for all staff (waiter app)

**Release 2: owner and Super Admin**
- Business Admin / Manager dashboard and reports
- Super Admin: income dashboard, customers overview, businesses (detail, change subscription, trial, extend, suspend, resend login), invoices (record payment / refund / void), plan requests inbox
- Reservations, customers and loyalty history
- Menu "sold out" toggle and basic menu editing
- Inventory: stock, low stock, goods receiving, adjustments, wastage

**Release 3: full management**
- Staff, shifts, attendance management
- Purchase orders, suppliers, supplier payments, transfers, recipes
- Branch, table, warehouse settings; business profile; loyalty settings; owner billing page
- Super Admin: plans, plan limits, coupons, announcements, audit log, platform settings, super admins, read-only view of a business's restaurant data
- Push notifications (after the backend adds them)

---

## 17. QA checklist

Test on a staging server with one account per role.

**Login and roles**
- [ ] Each role sees only its own tabs; no screen shows an "access denied" error.
- [ ] First login with a temporary password forces a password change.
- [ ] After a password change, the user must log in again.
- [ ] The session survives app restarts; after 7 days of inactivity the user is logged out cleanly.
- [ ] A Business Admin with several branches can switch branch; all screens follow.

**Subscription**
- [ ] Grace shows a warning; expired and suspended are read-only with the right banner.

**POS and payments**
- [ ] Sold-out items and items outside their hours cannot be ordered; required modifiers are enforced.
- [ ] Dine-in without a table, or on an occupied/reserved table, shows a clear message.
- [ ] Totals shown after placing match the server.
- [ ] Split payment, points only and points + cash all work; overpaying is blocked.
- [ ] Double-tapping "Place order" or "Pay" creates only one record.
- [ ] Table release is refused until the ticket is served, then works.
- [ ] Receipt prints on the target thermal printer with the right currency and local times.

**Kitchen and live updates**
- [ ] A new order on one device appears on the kitchen screen within seconds, with sound.
- [ ] Kitchen progress shows on the cashier's order screen.
- [ ] After losing and regaining internet, or returning from the background, screens show the latest data.

**Super Admin**
- [ ] Register a business → owner receives login details.
- [ ] Change subscription with and without payment; record part and full payments; refund; void.
- [ ] A plan request activates the plan only after full payment.
- [ ] Suspend → the business sees the reason and is read-only; reactivate restores access.
- [ ] Revenue CSV export opens the share sheet.
- [ ] Super Admin can view a business's restaurant data but cannot change it.

**Other**
- [ ] Device in a different time zone from the branch still shows branch local times.
- [ ] Clock in twice shows the right message; late minutes shown.
- [ ] Slow network: loaders, no frozen screens, no duplicates.
