# Super Admin Guide: Billing, Income and Platform Control

For the frontend team building the super admin panel and the business billing screens, and for the people who run Stokogen's billing day to day. Request and response details are in [API_DOCUMENTATION.md](API_DOCUMENTATION.md); this guide explains how the pieces fit, what each number means, and which screen uses which endpoint.

## Contents

- [The model in one minute](#the-model-in-one-minute)
- [First-time setup](#first-time-setup)
- [Everyday tasks](#everyday-tasks)
- [What businesses see and do](#what-businesses-see-and-do)
- [Dashboard numbers explained](#dashboard-numbers-explained)
- [Emails](#emails)
- [Scheduled jobs](#scheduled-jobs)
- [Screens and endpoints](#screens-and-endpoints)
- [Rules worth knowing](#rules-worth-knowing)
- [Not included yet](#not-included-yet)

## The model in one minute

Three records, three questions:

| Record           | Answers                              | Created by                                                       |
| ---------------- | ------------------------------------ | ---------------------------------------------------------------- |
| **Subscription** | What may this business use, until when? | Change subscription, sign-up with a plan, a paid plan request, a free trial |
| **Invoice**      | What does the business owe us?       | Every paid subscription, and every plan request                  |
| **Payment**      | What money did we actually receive (or give back)? | A super admin, by hand: there is no payment gateway   |

**Income = payments − refunds.** Every income number in the dashboard comes from payment records, by the date the money arrived. A subscription with an unpaid invoice is access you gave; it is not income until you record the payment.

- **Currency:** everything Stokogen charges is in Indian Rupees (`INR`, ₹). This is separate from each restaurant's own currency for its menu and orders.
- **Time zone:** reports group days and months in India time (`Asia/Kolkata`).
- **Methods:** UPI, bank transfer (NEFT/IMPS/RTGS), cash, card, cheque, other. Always fill in the reference (UTR or UPI reference): it is how you match a payment to a bank statement later.
- **History:** every subscription that existed before billing was switched on gets an invoice marked as paid on its start date (reference `BACKFILL`), so past income shows up in the reports. On the server this is done by `python manage.py backfill_existing_data` after `migrate` (see DEPLOYMENT.md).

## First-time setup

Do this once, in **Settings** (`PATCH /api/admin/settings/`):

1. **Company details:** name, address, email, phone and GSTIN (`tax_id`). They are printed on every invoice.
2. **Payment instructions:** your UPI ID and bank account (account number, IFSC). They appear on invoices, in invoice and reminder emails, and on the business's billing page. Use line breaks; they are kept.
3. Check the **defaults:** trial length, grace period, reminder days, invoice due days. Leave a value empty to use the server default; the response's `effective` block shows what is in force.

Then ask the server admin to add the daily `send_invoice_reminders` cron job (see [DEPLOYMENT.md](DEPLOYMENT.md), section 9).

## Everyday tasks

**A business paid for a plan (you set it up)**
Change subscription with the plan and a `payment` block (`method`, `reference`). The plan starts, the invoice is created already paid, and the owner gets a receipt.

**You set up a plan before the money arrives**
Change subscription without `payment`. The plan starts and the invoice is emailed to the owner as unpaid with your payment instructions. When the money arrives: **Invoices → the invoice → Record payment**.

**A business requested a plan itself**
You get an email "Plan request from …". It is an invoice with `kind = PLAN_REQUEST`; find open ones with `?kind=PLAN_REQUEST&status=UNPAID`. Nothing changes for the business until you record the full payment; then the plan starts on its own and the owner gets a confirmation. To reject it, void the invoice with a reason.

**Part payment (instalments)**
Record each payment with its amount. The invoice shows `PARTIALLY_PAID` and the balance until it is fully paid. A plan request activates only when fully paid.

**Refund**
**Record refund** on the invoice. A partial refund (goodwill, discount after the fact) lowers income but keeps the invoice paid. Refunding everything marks it `REFUNDED`. Tick `end_subscription` if the business should lose access now.

**Wrong invoice**
Void it (only possible before any payment). Voiding does not touch the subscription: if the plan itself was wrong, change the subscription again, then void the wrong invoice.

**Free trial**
Grant trial with any plan and number of days (up to the maximum in settings). No invoice. When it ends the business becomes read-only at once (no grace). Convert to paid with change subscription.

**Give extra days** (outage, goodwill, sales deal)
**Extend** with the number of days and a reason. Works for trials and paid plans, creates no invoice, and emails the owner.

**Suspend / reactivate**
**Suspend** with a reason (non-payment, chargeback, abuse). The business becomes read-only, sees the reason, and gets an email. Prefer this to editing `is_active` on the business, which records no reason.

**Owner lost their login**
**Resend login details.** This sets a new temporary password and emails it. The old password stops working.

**Tell businesses something**
**Announcements:** to everyone or selected businesses, with a level (info, warning, critical), optional start and end time, and an optional one-time email to the owners.

**Find out who did something**
**Audit log**, filtered by action, business or date. Trials, subscription changes, extensions, suspensions, payments, refunds, voids, plan and coupon changes, settings, announcements and super admin changes are all recorded with who did them and when.

**Add or remove a super admin**
Add with Register Super Admin. Deactivate in the super admins list (you cannot deactivate yourself or the last active one).

## What businesses see and do

On their billing page, business admins (not staff) can:

- see their invoices and print any of them (`/api/billing/invoices/`),
- see how to pay (`/api/billing/payment-info/`),
- check a coupon's discount before requesting (`/api/billing/coupons/validate/`),
- request a plan: new, renewal, upgrade or downgrade (`/api/billing/plan-requests/`), and cancel it before paying,
- see announcements as a banner (everyone signed in: `/api/announcements/`).

An **expired** business can still do all of this, so it can renew without contacting you. A **suspended** business cannot; it sees the suspension reason and must contact you.

Suggested screen: unpaid invoices first with the amount, due date and the payment instructions next to them, then a "Change or renew plan" button that lists the plans (the `Trail` plan is never offered to businesses).

## Dashboard numbers explained

### Income dashboard (`/api/admin/revenue/`)

| Number                  | Exact meaning                                                                                                     |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------- |
| Income (gross / refunds / net) | Payments and refunds received between `date_from` and `date_to` (default: this month so far)               |
| Growth %                | Net income compared with the same number of days just before the period. Empty when the earlier period had none |
| All time                | Every payment and refund ever recorded                                                                            |
| MRR                     | Monthly recurring revenue **now**: for each active, non-suspended business on a paid plan that has not ended, its subscription price after discount; a yearly price counts as 1/12. Trials and businesses in grace are not counted |
| ARR                     | MRR × 12                                                                                                          |
| Paying businesses, ARPA | Businesses counted in MRR, and MRR ÷ that count                                                                   |
| Outstanding / overdue   | Unpaid balance of open invoices; overdue = past the due date                                                      |
| Upcoming renewals       | Paid plans ending in the next 30 days (`renewal_days`), valued at today's plan price                             |
| Discounts               | Coupon discounts on invoices issued in the period, and the most used coupons                                     |
| By plan / by method     | Net income in the period split by plan and by payment method                                                      |
| Monthly                 | Gross, refunds and net per month for the last 12 months (`months`)                                               |

MRR counts a subscription even if its invoice is unpaid (the business is using the plan). Compare it with **outstanding** to see how much of it is not yet collected.

**Export** (`/api/admin/revenue/export/`) downloads every payment and refund in the period as CSV for your accountant. The `Signed amount` column adds up to net income.

### Customer overview (`/api/admin/overview/`)

| Number              | Exact meaning                                                                                                      |
| ------------------- | ------------------------------------------------------------------------------------------------------------------ |
| Businesses          | Count by status now: active paid, trial, grace, expired, suspended, no subscription                               |
| Signups             | Businesses created in the period, and per month                                                                    |
| Trial conversion    | Of the trials started in the period that have finished, the share whose owner later started a paid plan. Trials still running are shown separately and left out of the rate |
| Churn               | Businesses whose last paid plan's grace period ended in the period and who have not paid since. Churn rate = churned ÷ businesses paying at the start of the period. Churned MRR = what they were paying per month |
| Movements           | Paid plans started in the period, compared with the same owner's previous paid plan: new (first paid plan), renewal (same plan), upgrade / downgrade (higher / lower monthly value), switch (different plan, same value); with the MRR gained (expansion) and lost (contraction) |
| Plan distribution   | Businesses with full access now, per plan, paying vs trial                                                         |
| At risk             | Paid plans ending within 7 days; businesses in their grace period; active businesses with no order in 14 days     |
| Upsell              | Paying businesses using 80% or more of any plan limit (for example 2 of 2 branches): offer them a bigger plan     |

### Business insights (`/api/admin/businesses/{id}/insights/`)

One page per business: owner and last login, subscription state, plan usage against limits, total billed, total paid (after refunds), outstanding, last payment, trials given, recent invoices, activity (branches, staff, customers, orders in the last 30 days, last order) and the latest audit entries.

## Emails

All emails use the Stokogen branded layout and go to the business owner unless noted.

| When                                                   | Email                                      |
| ------------------------------------------------------ | ------------------------------------------ |
| Invoice issued (unpaid)                                | Invoice with amount, due date and how to pay |
| Payment recorded                                       | Receipt; "your plan is active" when it started a plan request |
| Refund recorded                                        | Refund confirmation                        |
| Unpaid invoice, on reminder days                       | Payment reminder (before, on, after due)   |
| Business requested a plan                              | Alert to **all active super admins**       |
| Trial granted / subscription extended                  | Trial started / extra days added           |
| Suspended / reactivated                                | With the reason / welcome back             |
| Login details resent                                   | New temporary password                     |
| Announcement with email on                             | The announcement (once)                    |
| Subscription ending (existing hourly job)              | Renewal reminder                           |

## Scheduled jobs

| Command                        | How often | Does                                                                 |
| ------------------------------ | --------- | -------------------------------------------------------------------- |
| `send_subscription_reminders` | Hourly    | Subscription and trial ending reminders (unchanged)                  |
| `send_invoice_reminders`      | Daily     | Payment reminders for unpaid invoices on `invoice_reminder_days` (default 3 days before, due day, 3 and 7 days late), once a day per invoice |

Both have `--dry-run` to list what would be sent. Cron lines are in [DEPLOYMENT.md](DEPLOYMENT.md).

## Screens and endpoints

| Screen                      | Endpoints                                                                                             |
| --------------------------- | ----------------------------------------------------------------------------------------------------- |
| Home / income dashboard     | `GET /api/admin/revenue/`, `GET /api/admin/revenue/export/`                                         |
| Customers dashboard         | `GET /api/admin/overview/`                                                                           |
| Businesses list             | `GET /api/businesses/?subscription_status=…` (existing)                                             |
| Business detail             | `GET /api/admin/businesses/{id}/insights/`; actions: change subscription, grant trial (existing), `extend/`, `suspend/`, `reactivate/`, `resend-login/` under `/api/admin/businesses/{id}/` |
| Invoices                    | `GET /api/admin/invoices/` (+ `status`, `kind`, `overdue`, `business_id`, dates, search); detail; `payments/`, `refunds/`, `void/`, `send/`, `print/` |
| Payments ledger             | `GET /api/admin/payments/`                                                                           |
| Plan requests (inbox)       | `GET /api/admin/invoices/?kind=PLAN_REQUEST&status=UNPAID`                                          |
| Plans, coupons              | Existing `/api/plans/`, `/api/plan-limits/`, `/api/coupons/`                                         |
| Announcements               | `/api/admin/announcements/` (CRUD)                                                                   |
| Audit log                   | `GET /api/admin/audit-logs/`, `GET /api/admin/audit-logs/actions/`                                  |
| Settings                    | `GET`, `PATCH /api/admin/settings/`                                                                  |
| Super admins                | `GET /api/admin/super-admins/`, `deactivate/`, `reactivate/`; add with `POST /api/auth/register/super-admin/` |
| Business: billing page      | `GET /api/billing/invoices/`, `print/`, `cancel/`; `POST /api/billing/coupons/validate/` (preview a coupon); `POST /api/billing/plan-requests/`; `GET /api/billing/payment-info/` |
| Everyone: banner            | `GET /api/announcements/`                                                                            |

The printable invoice (`…/print/`) is HTML: fetch it with the `Authorization` header and open the result in a new tab. It has a "Print or save as PDF" button.

## Rules worth knowing

- Only one open plan request per business at a time.
- The `Trail` plan is only for trials: it cannot be bought, requested or picked at sign-up, and businesses do not see it in the plans list.
- A payment can never be more than the balance due; a refund never more than what was paid.
- Only unpaid invoices with no payments can be voided.
- A partial refund does not reopen an invoice; it stays paid.
- Renewing the same plan before it ends adds the new period after the current end date; any other change starts now.
- Settings left empty use the server defaults from `.env`; a value set in the app always wins.
- A public sign-up with a plan starts the plan at once with an unpaid invoice (as before), so check overdue invoices regularly or turn on the invoice reminder job.

## Not included yet

- **Online payment gateway** (Razorpay, PayU, Stripe…): payments are recorded by hand. A gateway would record payments and activate plans automatically; the invoice and payment model is ready for it.
- **GST calculation:** invoices show your GSTIN but do not add tax lines. If you charge GST, include it in the plan price for now.
- **Invoice PDF file:** the invoice is a printable web page (print or save as PDF from the browser), not a stored PDF.
- **Referral programme** and automatic dunning beyond reminder emails (for example auto-suspend after N days overdue).
