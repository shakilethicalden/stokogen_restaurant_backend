"""One-off data fills for rows that existed before a feature. Safe to run again: each skips rows already done.

Migration files are not in git (the server runs makemigrations itself), so this code lives here and runs from
`python manage.py backfill_existing_data` on the server. The local migrations call the same functions.
Each function takes an app registry: `django.apps.apps`, or the historical one inside a migration.
"""
import secrets

from django.conf import settings
from django.utils import timezone

from core.utils.phone import calling_code_for_time_zone

BACKFILL_NOTE = "Recorded automatically when billing was introduced; subscriptions before then are treated as paid."


def backfill_paid_invoices(apps):
    """A paid invoice (paid on its start date, reference BACKFILL) for every non-trial subscription without one."""
    Subscription = apps.get_model("users_auth", "SubscriptionModel")
    Business = apps.get_model("users_auth", "BusinessModel")
    Invoice = apps.get_model("billing", "Invoice")
    Payment = apps.get_model("billing", "InvoicePayment")

    business_by_owner = {b.owner_id: b for b in Business.objects.exclude(owner__isnull=True)}
    counters = {}
    for number in Invoice.objects.values_list("number", flat=True):
        year, sequence = number.split("-")[1:3]
        counters[int(year)] = max(counters.get(int(year), 0), int(sequence))

    created = 0
    subscriptions = (Subscription.objects.filter(is_trial=False).exclude(invoices__isnull=False)
                     .select_related("plan").order_by("start_date"))
    for subscription in subscriptions:
        business = business_by_owner.get(subscription.user_id)
        if business is None:
            continue
        start = subscription.start_date
        counters[start.year] = counters.get(start.year, 0) + 1
        invoice = Invoice.objects.create(
            number=f"INV-{start.year}-{counters[start.year]:05d}",
            business=business, subscription=subscription, plan=subscription.plan, coupon=subscription.coupon,
            kind="SUBSCRIPTION", status="PAID", billing_cycle=subscription.plan.billing_cycle,
            period_start=start, period_end=subscription.end_date,
            original_amount=subscription.original_price, discount_amount=subscription.discount_amount,
            total_amount=subscription.final_price, amount_paid=subscription.final_price,
            currency=settings.PLATFORM_CURRENCY, issued_at=start, due_date=start.date(), paid_at=start, note=BACKFILL_NOTE,
        )
        if subscription.final_price > 0:
            Payment.objects.create(invoice=invoice, kind="PAYMENT", amount=subscription.final_price, method="OTHER",
                                   reference="BACKFILL", paid_at=start, note=BACKFILL_NOTE)
        created += 1
    return created


def give_orders_share_tokens(apps):
    """A public invoice token for every order without one (new orders get it when saved)."""
    Order = apps.get_model("order_management", "OrderModel")
    now = timezone.now()
    count = 0
    for pk in Order.objects.filter(share_token__isnull=True).values_list("pk", flat=True).iterator():
        Order.objects.filter(pk=pk).update(share_token=secrets.token_urlsafe(18), share_token_created_at=now)
        count += 1
    return count


def default_phone_country_codes(apps):
    """Businesses without a dialling code get their time zone's (left empty for UTC and unknown zones)."""
    Business = apps.get_model("users_auth", "BusinessModel")
    count = 0
    for business in Business.objects.filter(phone_country_code="").only("pk", "time_zone"):
        code = calling_code_for_time_zone(business.time_zone)
        if code:
            Business.objects.filter(pk=business.pk).update(phone_country_code=code)
            count += 1
    return count
