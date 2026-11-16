"""Starting a paid subscription for a business: used by change-subscription and by paid plan requests."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import PlanModel, SubscriptionModel


def calculate_subscription_end_date(plan, starts_from=None):
    starts_from = starts_from or timezone.now()
    if plan.billing_cycle == PlanModel.BillingCycle.YEARLY:
        return starts_from + timedelta(days=365)
    return starts_from + timedelta(days=30)


@transaction.atomic
def start_subscription(business, plan, coupon=None):
    """End the business's running subscription and start a new paid one. Returns (previous, new).

    Same plan, not ended yet: the new period starts at the current end date (a renewal keeps the remaining days).
    Another plan, or an ended subscription: the new period starts now and the old one ends now.
    """
    owner = business.owner
    previous = business.subscription
    now = timezone.now()
    starts_from = now
    if previous and previous.is_active and previous.plan_id == plan.pk and previous.end_date and previous.end_date > now:
        starts_from = previous.end_date
    active_subscriptions = owner.subscriptions.filter(is_active=True)
    if previous:
        active_subscriptions = active_subscriptions.exclude(pk=previous.pk)
        previous.is_active = False
        if starts_from == now:
            previous.end_date = now
        previous.save(update_fields=("is_active", "end_date"))
    active_subscriptions.update(is_active=False, end_date=now)

    discount_amount = coupon.calculate_discount(plan.price) if coupon else 0
    subscription = SubscriptionModel.objects.create(
        user=owner,
        plan=plan,
        coupon=coupon,
        original_price=plan.price,
        discount_amount=discount_amount,
        final_price=plan.price - discount_amount,
        end_date=calculate_subscription_end_date(plan, starts_from),
    )
    # Not stored on the subscription (start_date is when it was created); invoices use it as the billed period start.
    subscription.period_start = starts_from
    if coupon:
        coupon.used_count += 1
        coupon.save(update_fields=("used_count", "updated_at"))

    business.plan = plan
    business.subscription = subscription
    business.save(update_fields=("plan", "subscription", "updated_at"))
    return previous, subscription
