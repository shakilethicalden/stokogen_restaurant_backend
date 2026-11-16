# StokoGen Restaurant System — User Guide

**Portal URL:** https://stokgen-resturent-portal.vercel.app/

StokoGen is a multi-restaurant SaaS platform. One **Super Admin** runs the platform and sells subscriptions. Each subscribed restaurant (a **Business**) gets its own portal for menu, inventory, staff, orders, POS, reservations, kitchen and reports, across one or more branches.

---

## 1. Who Uses the System

| Role | Works at | In short |
|---|---|---|
| **Super Admin** | Platform | Owns the SaaS: plans, limits, coupons, business registration, platform overview |
| **Business Admin** | Whole business | The restaurant owner: full control of every branch |
| **Manager** | Assigned branch(es) | Runs a branch: setup, menu, staff, orders, kitchen, inventory |
| **Cashier** | Assigned branch | Front desk / POS: orders, payments, reservations, customers |
| **Kitchen** | Assigned branch | Prepares and serves orders from kitchen tickets |
| **Inventory Manager** | Assigned branch | Suppliers, purchasing, ingredients, recipes, stock |
| **Warehouse Incharge** | Assigned branch | Stock inside the warehouses |

Staff only see data for the branch(es) they are assigned to. The Business Admin sees all branches of their business.

---

## 2. Super Admin

The Super Admin is the main authority of the platform.

**What the Super Admin does:**

- **Subscription plans** — create plans (monthly or yearly) and set their limits:
  - Products (menu items), branches, tables, staff, customers, suppliers *(total)*
  - Purchase orders and sales *(per month)*
- **Coupons** — create discount coupons (fixed amount or percentage) for subscriptions.
- **Register businesses** — when a restaurant owner wants a subscription, the Super Admin registers the business. After registration, **login credentials are emailed automatically** to the business email.
- **Change subscriptions** — upgrade, downgrade or change any business's plan.
- **Platform overview** — see the full overview of all businesses, subscriptions and activity from the Super Admin portal (read-only access to business data).

**Login:**
- Username: `<to be added>`
- Password: `<to be added>`

---

## 3. Business Admin (Restaurant Owner)

The Business Admin logs in with the credentials received by email and manages everything in their business.

### 3.1 Branches & Tables
- Create branches (each with its own timezone and currency settings).
- Add tables per branch with capacity and location (Indoor / Outdoor / VIP).
- Table status: **Available**, **Occupied**, **Reserved**.
- Create warehouses for stock storage.

### 3.2 Menu
- Menu categories and menu items.
- Item variants (e.g. sizes), add-ons, and modifier groups/options.
- Combo meals.
- Offers / discounts applied to orders.

### 3.3 Staff
- Add staff and assign a role and branch. Staff get their own login.
- Shifts and attendance tracking.

### 3.4 Orders & POS
- Order types: **Dine In**, **Takeaway**, **Delivery**, **Online**.
- Pricing includes discounts, tax, service charge and delivery charge.
- Payment methods: Cash, Card, Mobile Banking, Bank Transfer, Loyalty Points, Other.
- Payment status: Unpaid, Partial, Paid, Refunded. Split / multiple payments per order are supported.
- Printable receipts.

### 3.5 Table Release (Important)
- When a dine-in order is placed, its table becomes **Occupied**.
- After the order is served, the table **must be released manually** from the portal.
- **Until a table is released, no new order can be placed on it.**

### 3.6 Reservations
- Book tables for a date, time and duration (default 90 minutes) and number of guests.
- Source: Phone, Web, App or Walk-in.
- Status flow: **Pending → Confirmed → Completed**, or **Cancelled / No Show**.
- A reservation can be converted into an order when the guest arrives.

### 3.7 Customers & Loyalty Points
- Customer records per branch (name, phone, email).
- **Loyalty program** (off until the business enables it):
  - Customers earn points on payments — e.g. *1 point for every 100* spent (configurable).
  - Each point has a money value when redeemed (configurable).
  - Optional minimum points to redeem and a maximum % of the bill payable with points.
  - **Partial payment with points:** a customer can pay part of the bill with points and the rest with money (cash, card, etc.).

### 3.8 Kitchen
- Every order automatically creates a **kitchen ticket**.
- Tickets can be prioritised (Normal / High / Urgent) and assigned to kitchen staff.
- See Section 5 for the kitchen flow.

### 3.9 Inventory & Purchasing
- Units, ingredient categories and ingredients.
- **Recipes** — link menu items to ingredients so stock is deducted automatically when orders are made.
- Suppliers, purchase orders, goods received, supplier payments and supplier ledger.
- Stock movements, stock adjustments, kitchen wastage.
- Transfers between branches.
- Low-stock alerts.

### 3.10 Reports
- Dashboard summary
- Sales report
- Payments report
- Top-selling items
- Inventory report
- Purchases report

### 3.11 Live Updates
Orders, kitchen tickets and reservations update in real time on cashier and kitchen screens — no page refresh needed.

### 3.12 Plan Limits
The business can only create records up to its plan's limits (e.g. number of branches or monthly sales). When a limit is reached, the Super Admin must upgrade the plan.

---

## 4. Cashier

The Cashier works at the front desk / POS of their branch.

**The Cashier can:**
- Create orders (Dine In, Takeaway, Delivery, Online) from the POS.
- Take payments, including **partial payment with loyalty points**.
- Print receipts.
- Create and manage reservations.
- Create and manage customers.
- Release tables after an order is served.

**Login:**
- Username: `lecturer1.wadp.nsda@dipti.com.bd`
- Password: `EDN@123456`

---

## 5. Kitchen

The Kitchen user prepares and serves orders.

**Ticket flow:**

```
NEW → ACCEPTED → IN PROGRESS → READY → SERVED
                                  (or CANCELLED)
```

- New orders appear on the kitchen screen automatically.
- Kitchen staff accept the ticket, update each item (Pending → Preparing → Ready → Served) and mark the order **Served**.
- After it is served, the cashier/admin releases the table (Section 3.5).

**Login:**
- Username: `<to be added>`
- Password: `<to be added>`

---

## 6. Other Staff Roles

- **Manager** — everything inside their branch(es): tables, warehouses, menu, staff, shifts, attendance, orders, kitchen and inventory.
- **Inventory Manager** — suppliers, purchase orders, ingredients, recipes and stock.
- **Warehouse Incharge** — stock inside the warehouses.

---

## 7. Typical Day-to-Day Flow

1. **Super Admin** registers the restaurant → credentials are emailed to the owner.
2. **Business Admin** sets up branches, tables, menu, staff, recipes and loyalty settings.
3. **Cashier** takes a reservation or a walk-in, and creates the order on a table.
4. **Kitchen** receives the ticket, prepares the food and marks it **Served**.
5. **Cashier** collects payment (money, points, or both) and prints the receipt.
6. **Cashier / Admin** releases the table so it can take a new order.
7. **Business Admin** reviews sales, stock and purchase reports.
