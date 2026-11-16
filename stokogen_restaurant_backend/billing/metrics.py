"""Super admin dashboards: income, customer health and per-business insights.

Definitions (also in SUPER_ADMIN_GUIDE.md):
- Income is money received: payments minus refunds, by the date they were received.
- MRR counts the current subscriptions of active, non-trial businesses that have not ended; a yearly price counts 1/12.
- Dates and months are in PLATFORM_TIME_ZONE.
"""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Case, Count, DecimalField, F, Max, Q, Sum, When
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone

from billing.models import AuditLog, Invoice, InvoicePayment
from billing.platform import platform_currency, platform_tz
from users_auth.models import BusinessModel, PlanModel, SubscriptionModel
from users_auth.subscription_status import (ACTIVE, EXPIRED, GRACE, NONE, SUSPENDED, grace_period, subscription_state,
                                            subscription_status_q)

ZERO = Decimal("0.00")
MONEY = DecimalField(max_digits=14, decimal_places=2)
SIGNED_AMOUNT = Case(
    When(kind=InvoicePayment.Kind.REFUND, then=-F("amount")), default=F("amount"), output_field=MONEY,
)
UPSELL_THRESHOLD = Decimal("0.8")
INACTIVE_DAYS = 14


def money(value):
    return f"{(value or ZERO):.2f}"


def day_start(day):
    return timezone.make_aware(datetime.combine(day, time.min), platform_tz())


def bounds(date_from, date_to):
    """Aware datetimes for [date_from 00:00, date_to + 1 day 00:00) in the platform zone."""
    return day_start(date_from), day_start(date_to + timedelta(days=1))


def monthly_mrr(price, billing_cycle):
    price = price or ZERO
    return (price / 12).quantize(Decimal("0.01")) if billing_cycle == PlanModel.BillingCycle.YEARLY else price


def month_keys(last_day, months):
    """['2025-12', …, '2026-11'] ending with last_day's month."""
    year, month = last_day.year, last_day.month
    keys = []
    for _ in range(months):
        keys.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return keys[::-1]


def _first_of_month(key):
    year, month = map(int, key.split("-"))
    return datetime(year, month, 1).date()


def _income(queryset):
    totals = queryset.aggregate(
        gross=Coalesce(Sum("amount", filter=Q(kind=InvoicePayment.Kind.PAYMENT)), ZERO, output_field=MONEY),
        refunds=Coalesce(Sum("amount", filter=Q(kind=InvoicePayment.Kind.REFUND)), ZERO, output_field=MONEY),
        payments=Count("pk", filter=Q(kind=InvoicePayment.Kind.PAYMENT)),
    )
    return {"gross": money(totals["gross"]), "refunds": money(totals["refunds"]),
            "net": money(totals["gross"] - totals["refunds"]), "payments_count": totals["payments"]}


def paying_businesses(now=None):
    """Active businesses whose current subscription is paid (not a trial) and has not ended."""
    now = now or timezone.now()
    return BusinessModel.objects.filter(
        is_active=True, subscription__is_active=True, subscription__is_trial=False, subscription__end_date__gt=now,
    )


def current_mrr(now=None):
    rows = paying_businesses(now).values("subscription__final_price", "subscription__plan__billing_cycle")
    return sum((monthly_mrr(r["subscription__final_price"], r["subscription__plan__billing_cycle"]) for r in rows), ZERO), len(rows)


def _open_balance():
    """Sum of balance_due over open invoices."""
    return Coalesce(Sum(F("total_amount") - F("amount_paid"), output_field=MONEY), ZERO, output_field=MONEY)


def revenue_summary(date_from, date_to, months=12, renewal_days=30):
    now = timezone.now()
    start, end = bounds(date_from, date_to)
    length = end - start
    payments = InvoicePayment.objects.all()
    current = _income(payments.filter(paid_at__gte=start, paid_at__lt=end))
    previous = _income(payments.filter(paid_at__gte=start - length, paid_at__lt=start))
    current_net, previous_net = Decimal(current["net"]), Decimal(previous["net"])
    growth = None if previous_net == 0 else round(float((current_net - previous_net) / previous_net * 100), 1)

    mrr, paying = current_mrr(now)
    today = timezone.localdate(timezone=platform_tz())
    open_invoices = Invoice.objects.filter(status__in=Invoice.OPEN_STATUSES)
    outstanding = open_invoices.aggregate(amount=_open_balance(), count=Count("pk"))
    overdue = open_invoices.filter(due_date__lt=today).aggregate(amount=_open_balance(), count=Count("pk"))

    renewing = (paying_businesses(now).filter(subscription__end_date__lte=now + timedelta(days=renewal_days))
                .select_related("subscription__plan").order_by("subscription__end_date"))
    renewal_items = [
        {"business_id": str(b.pk), "business_name": b.name, "plan_name": b.subscription.plan.name,
         "billing_cycle": b.subscription.plan.billing_cycle, "end_date": b.subscription.end_date,
         "expected_amount": money(b.subscription.plan.price)}
        for b in renewing
    ]

    issued = Invoice.objects.exclude(status=Invoice.Status.VOID).filter(issued_at__gte=start, issued_at__lt=end)
    discounts = issued.filter(discount_amount__gt=0).aggregate(total=Coalesce(Sum("discount_amount"), ZERO, output_field=MONEY),
                                                               count=Count("pk"))
    top_coupons = (issued.filter(coupon__isnull=False).values("coupon__code")
                   .annotate(uses=Count("pk"), discount=Sum("discount_amount")).order_by("-discount", "coupon__code")[:5])

    in_period = payments.filter(paid_at__gte=start, paid_at__lt=end)
    by_plan = (in_period.values("invoice__plan_id", "invoice__plan__name", "invoice__plan__billing_cycle")
               .annotate(net=Sum(SIGNED_AMOUNT)).order_by("-net"))
    by_method = in_period.values("method").annotate(net=Sum(SIGNED_AMOUNT)).order_by("-net")
    methods = dict(InvoicePayment.Method.choices)

    keys = month_keys(date_to, months)
    series_start = day_start(_first_of_month(keys[0]))
    monthly = {key: {"month": key, "gross": ZERO, "refunds": ZERO} for key in keys}
    rows = (payments.filter(paid_at__gte=series_start, paid_at__lt=end)
            .annotate(month=TruncMonth("paid_at", tzinfo=platform_tz())).values("month", "kind").annotate(total=Sum("amount")))
    for row in rows:
        key = row["month"].strftime("%Y-%m")
        if key in monthly:
            monthly[key]["refunds" if row["kind"] == InvoicePayment.Kind.REFUND else "gross"] += row["total"]

    return {
        "currency": platform_currency(),
        "period": {"date_from": date_from, "date_to": date_to},
        "income": current,
        "previous_period": {"date_from": (start - length).astimezone(platform_tz()).date(),
                            "date_to": date_from - timedelta(days=1), **previous},
        "growth_percent": growth,
        "all_time": _income(payments),
        "mrr": money(mrr),
        "arr": money(mrr * 12),
        "paying_businesses": paying,
        "arpa": money(mrr / paying if paying else ZERO),
        "outstanding": {"amount": money(outstanding["amount"]), "invoices": outstanding["count"],
                        "overdue_amount": money(overdue["amount"]), "overdue_invoices": overdue["count"]},
        "upcoming_renewals": {"days": renewal_days, "count": len(renewal_items),
                              "expected_amount": money(sum((Decimal(i["expected_amount"]) for i in renewal_items), ZERO)),
                              "items": renewal_items[:20]},
        "discounts": {"total": money(discounts["total"]), "invoices": discounts["count"],
                      "top_coupons": [{"code": r["coupon__code"], "uses": r["uses"], "discount": money(r["discount"])} for r in top_coupons]},
        "by_plan": [{"plan_id": str(r["invoice__plan_id"]), "plan_name": r["invoice__plan__name"],
                     "billing_cycle": r["invoice__plan__billing_cycle"], "net": money(r["net"])} for r in by_plan],
        "by_method": [{"method": r["method"], "method_display": methods.get(r["method"], r["method"]), "net": money(r["net"])}
                      for r in by_method],
        "monthly": [{"month": m["month"], "gross": money(m["gross"]), "refunds": money(m["refunds"]),
                     "net": money(m["gross"] - m["refunds"])} for m in monthly.values()],
    }


def _business_row(business, **extra):
    return {"business_id": str(business.pk), "business_name": business.name, **extra}


def _subscription_movements(start, end):
    """Classify paid subscriptions started in the period against the same owner's previous paid one."""
    started = list(SubscriptionModel.objects.filter(is_trial=False, start_date__gte=start, start_date__lt=end)
                   .select_related("plan").order_by("start_date"))
    users = {s.user_id for s in started}
    history = {}
    for sub in SubscriptionModel.objects.filter(is_trial=False, user_id__in=users).select_related("plan").order_by("start_date"):
        history.setdefault(sub.user_id, []).append(sub)
    result = {"new": 0, "renewals": 0, "upgrades": 0, "downgrades": 0, "switches": 0, "expansion_mrr": ZERO, "contraction_mrr": ZERO}
    for sub in started:
        earlier = [s for s in history[sub.user_id] if s.start_date < sub.start_date]
        if not earlier:
            result["new"] += 1
            continue
        before = earlier[-1]
        new_mrr, old_mrr = monthly_mrr(sub.final_price, sub.plan.billing_cycle), monthly_mrr(before.final_price, before.plan.billing_cycle)
        if before.plan_id == sub.plan_id:
            result["renewals"] += 1
        elif new_mrr > old_mrr:
            result["upgrades"] += 1
            result["expansion_mrr"] += new_mrr - old_mrr
        elif new_mrr < old_mrr:
            result["downgrades"] += 1
            result["contraction_mrr"] += old_mrr - new_mrr
        else:
            result["switches"] += 1
    result["expansion_mrr"], result["contraction_mrr"] = money(result["expansion_mrr"]), money(result["contraction_mrr"])
    return result


def _churn(start, end, now):
    """Owners whose last paid subscription's grace period ended in the period, and who have not paid again."""
    grace = grace_period()
    paying_at_start = (SubscriptionModel.objects.filter(is_trial=False, start_date__lte=start, end_date__gt=start)
                       .values("user").distinct().count())
    candidates = SubscriptionModel.objects.filter(
        is_trial=False, end_date__gte=start - grace, end_date__lt=end - grace, end_date__lte=now - grace,
    ).select_related("plan")
    churned, churned_mrr = [], ZERO
    for sub in candidates:
        if SubscriptionModel.objects.filter(user_id=sub.user_id, is_trial=False, start_date__gt=sub.start_date).exists():
            continue
        churned.append(sub)
        churned_mrr += monthly_mrr(sub.final_price, sub.plan.billing_cycle)
    rate = round(len(churned) / paying_at_start * 100, 1) if paying_at_start else None
    return {"paying_at_start": paying_at_start, "churned": len(churned), "churned_mrr": money(churned_mrr), "churn_rate": rate}


def _trials(start, end, now):
    trials = list(SubscriptionModel.objects.filter(is_trial=True, start_date__gte=start, start_date__lt=end))
    converted = running = 0
    for trial in trials:
        if SubscriptionModel.objects.filter(user_id=trial.user_id, is_trial=False, start_date__gte=trial.start_date).exists():
            converted += 1
        elif trial.is_active and trial.end_date and trial.end_date > now:
            running += 1
    finished = len(trials) - running
    return {"started": len(trials), "converted": converted, "still_running": running,
            "conversion_rate": round(converted / finished * 100, 1) if finished else None}


def upsell_candidates(limit=20):
    from core.utils.plan_limits import plan_usage_summary

    rows = []
    for business in paying_businesses().select_related("plan").prefetch_related("plan__limits").order_by("name"):
        near = [
            {"code": r["code"], "label": r["label"], "used": r["used"], "limit": r["limit"]}
            for r in plan_usage_summary(business) if r["limit"] and r["used"] >= r["limit"] * UPSELL_THRESHOLD
        ]
        if near:
            rows.append(_business_row(business, plan_name=business.plan.name if business.plan else None, limits=near))
            if len(rows) >= limit:
                break
    return rows


def overview(date_from, date_to, months=12):
    now = timezone.now()
    start, end = bounds(date_from, date_to)
    businesses = BusinessModel.objects.all()
    active_q = subscription_status_q(ACTIVE, now)
    counts = {
        "total": businesses.count(),
        "active_paid": businesses.filter(active_q & Q(subscription__is_trial=False)).count(),
        "trial": businesses.filter(active_q & Q(subscription__is_trial=True)).count(),
        "grace": businesses.filter(subscription_status_q(GRACE, now)).count(),
        "expired": businesses.filter(subscription_status_q(EXPIRED, now)).count(),
        "suspended": businesses.filter(subscription_status_q(SUSPENDED, now)).count(),
        "no_subscription": businesses.filter(subscription_status_q(NONE, now)).count(),
    }

    keys = month_keys(date_to, months)
    signup_rows = (businesses.filter(created_at__gte=day_start(_first_of_month(keys[0])), created_at__lt=end)
                   .annotate(month=TruncMonth("created_at", tzinfo=platform_tz())).values("month").annotate(count=Count("pk")))
    signups = dict.fromkeys(keys, 0)
    for row in signup_rows:
        signups[row["month"].strftime("%Y-%m")] = row["count"]

    usable = businesses.filter(subscription_status_q(ACTIVE, now) | subscription_status_q(GRACE, now))
    distribution = (usable.values("subscription__plan_id", "subscription__plan__name", "subscription__plan__billing_cycle")
                    .annotate(paying=Count("pk", filter=Q(subscription__is_trial=False)),
                              trial=Count("pk", filter=Q(subscription__is_trial=True)))
                    .order_by("subscription__plan__plan_order_id"))

    expiring = (paying_businesses(now).filter(subscription__end_date__lte=now + timedelta(days=7))
                .select_related("subscription__plan").order_by("subscription__end_date")[:20])
    in_grace = businesses.filter(subscription_status_q(GRACE, now)).select_related("subscription__plan").order_by("subscription__end_date")[:20]
    quiet_since = now - timedelta(days=INACTIVE_DAYS)
    inactive = (usable.filter(created_at__lt=quiet_since).annotate(last_order_at=Max("branches__orders__created_at"))
                .filter(Q(last_order_at__isnull=True) | Q(last_order_at__lt=quiet_since)).order_by("last_order_at")[:20])

    return {
        "period": {"date_from": date_from, "date_to": date_to},
        "businesses": counts,
        "signups": {"in_period": businesses.filter(created_at__gte=start, created_at__lt=end).count(),
                    "monthly": [{"month": key, "count": count} for key, count in signups.items()]},
        "trials": _trials(start, end, now),
        "churn": _churn(start, end, now),
        "movements": _subscription_movements(start, end),
        "plan_distribution": [{"plan_id": str(r["subscription__plan_id"]), "plan_name": r["subscription__plan__name"],
                               "billing_cycle": r["subscription__plan__billing_cycle"], "paying": r["paying"], "trial": r["trial"]}
                              for r in distribution],
        "at_risk": {
            "expiring_soon": [_business_row(b, plan_name=b.subscription.plan.name, end_date=b.subscription.end_date) for b in expiring],
            "in_grace": [_business_row(b, plan_name=b.subscription.plan.name, end_date=b.subscription.end_date,
                                       grace_ends_at=b.subscription.end_date + grace_period(b.subscription)) for b in in_grace],
            "inactive": [_business_row(b, last_order_at=b.last_order_at) for b in inactive],
            "inactive_days": INACTIVE_DAYS,
        },
        "upsell": upsell_candidates(),
    }


def business_insights(business):
    from core.utils.plan_limits import plan_usage_summary
    from order_management.models import CustomerModel, OrderModel
    from staff_management.models import StaffModel

    now = timezone.now()
    invoices = business.invoices.exclude(status=Invoice.Status.VOID)
    totals = invoices.aggregate(billed=Coalesce(Sum("total_amount"), ZERO, output_field=MONEY),
                                paid=Coalesce(Sum(F("amount_paid") - F("amount_refunded"), output_field=MONEY), ZERO, output_field=MONEY))
    outstanding = invoices.filter(status__in=Invoice.OPEN_STATUSES).aggregate(amount=_open_balance())["amount"]
    last_payment = (InvoicePayment.objects.filter(invoice__business=business, kind=InvoicePayment.Kind.PAYMENT)
                    .order_by("-paid_at").first())
    orders = OrderModel.objects.filter(branch__business=business)
    owner = business.owner
    subscription = business.subscription
    return {
        "business": {"id": str(business.pk), "name": business.name, "email": business.email, "phone_number": business.phone_number,
                     "is_active": business.is_active, "suspension_reason": business.suspension_reason or None,
                     "suspended_at": business.suspended_at, "joined_date": business.joined_date, "currency": business.currency},
        "owner": {"id": str(owner.pk), "email": owner.email, "last_login": owner.last_login,
                  "must_change_password": owner.must_change_password} if owner else None,
        "subscription": {**subscription_state(business),
                         "plan_id": str(subscription.plan_id) if subscription else None,
                         "billing_cycle": subscription.plan.billing_cycle if subscription else None,
                         "mrr": money(monthly_mrr(subscription.final_price, subscription.plan.billing_cycle))
                         if subscription and not subscription.is_trial else money(ZERO)},
        "usage": plan_usage_summary(business) if business.plan else [],
        "billing": {
            "currency": platform_currency(),
            "total_billed": money(totals["billed"]),
            "total_paid": money(totals["paid"]),
            "outstanding": money(outstanding),
            "last_payment": {"amount": money(last_payment.amount), "method": last_payment.method, "paid_at": last_payment.paid_at,
                             "invoice_number": last_payment.invoice.number} if last_payment else None,
            "trials_granted": SubscriptionModel.objects.filter(user=owner, is_trial=True).count() if owner else 0,
            "recent_invoices": [
                {"id": str(i.pk), "number": i.number, "status": i.status, "total_amount": money(i.total_amount),
                 "balance_due": money(i.balance_due), "issued_at": i.issued_at, "due_date": i.due_date}
                for i in business.invoices.select_related("plan")[:5]
            ],
        },
        "activity": {
            "branches": business.branches.count(),
            "staff": StaffModel.objects.filter(business=business).count(),
            "customers": CustomerModel.objects.filter(branch__business=business).count(),
            "orders_total": orders.count(),
            "orders_last_30_days": orders.filter(created_at__gte=now - timedelta(days=30)).count(),
            "last_order_at": orders.aggregate(last=Max("created_at"))["last"],
        },
        "recent_activity": [
            {"action": log.action, "summary": log.summary, "actor_email": log.actor_email, "created_at": log.created_at}
            for log in AuditLog.objects.filter(business=business)[:10]
        ],
    }
