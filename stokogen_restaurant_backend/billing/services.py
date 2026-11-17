"""Invoices, payments, refunds and the audit log. Every change to money goes through these functions."""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers

from billing.models import AuditLog, Invoice, InvoicePayment
from billing.platform import platform_settings, platform_today

ZERO = Decimal("0.00")


def log_action(actor, action, summary, *, business=None, target=None, target_type="", target_id="", **details):
    """Record an audit entry. `details` must be JSON-serialisable (amounts as strings)."""
    return AuditLog.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        actor_email=getattr(actor, "email", "") or "",
        action=action,
        business=business,
        target_type=target.__class__.__name__ if target is not None else target_type,
        target_id=str(target.pk) if target is not None else target_id,
        summary=summary[:255],
        details={key: str(value) if isinstance(value, Decimal) else value for key, value in details.items()},
    )


def _due_date():
    return platform_today() + timedelta(days=platform_settings().invoice_due_days)


@transaction.atomic
def create_invoice(*, business, plan, coupon=None, subscription=None, kind=Invoice.Kind.SUBSCRIPTION, created_by=None,
                   original_amount=None, discount_amount=None, note=""):
    """Issue an invoice. A zero-total invoice (e.g. a 100% coupon) is paid on creation."""
    original = plan.price if original_amount is None else original_amount
    discount = (coupon.calculate_discount(original) if coupon else ZERO) if discount_amount is None else discount_amount
    total = max(original - discount, ZERO)
    now = timezone.now()
    invoice = Invoice.objects.create(
        number=Invoice.generate_number(now),
        business=business,
        subscription=subscription,
        plan=plan,
        coupon=coupon,
        kind=kind,
        billing_cycle=plan.billing_cycle,
        period_start=getattr(subscription, "period_start", None) or (subscription.start_date if subscription else None),
        period_end=subscription.end_date if subscription else None,
        original_amount=original,
        discount_amount=discount,
        total_amount=total,
        issued_at=now,
        due_date=_due_date(),
        note=note,
        created_by=created_by if getattr(created_by, "is_authenticated", False) else None,
    )
    if total == ZERO:
        invoice.status = Invoice.Status.PAID
        invoice.paid_at = now
        invoice.save(update_fields=("status", "paid_at", "updated_at"))
    return invoice


def refresh_invoice(invoice):
    """Recompute paid/refunded totals and the status from the recorded payments."""
    totals = {row["kind"]: row["total"] for row in invoice.payments.values("kind").annotate(total=Sum("amount"))}
    invoice.amount_paid = totals.get(InvoicePayment.Kind.PAYMENT, ZERO)
    invoice.amount_refunded = totals.get(InvoicePayment.Kind.REFUND, ZERO)
    if invoice.status != Invoice.Status.VOID:
        # A refund lowers income but never reopens the invoice: a partly refunded invoice stays paid, not owed.
        if invoice.amount_refunded > ZERO and invoice.amount_paid - invoice.amount_refunded <= ZERO:
            invoice.status = Invoice.Status.REFUNDED
        elif invoice.amount_paid >= invoice.total_amount:
            invoice.status = Invoice.Status.PAID
        elif invoice.amount_paid > ZERO:
            invoice.status = Invoice.Status.PARTIALLY_PAID
        else:
            invoice.status = Invoice.Status.UNPAID
    if invoice.status == Invoice.Status.PAID and not invoice.paid_at:
        last = invoice.payments.filter(kind=InvoicePayment.Kind.PAYMENT).order_by("-paid_at").first()
        invoice.paid_at = last.paid_at if last else timezone.now()
    invoice.save(update_fields=("amount_paid", "amount_refunded", "status", "paid_at", "updated_at"))
    return invoice


def lock_invoice(invoice):
    # Lock only the invoice row: PostgreSQL cannot lock the nullable side (coupon, subscription) of an outer join.
    return (Invoice.objects.select_for_update(of=("self",))
            .select_related("business__owner", "plan", "coupon", "subscription").get(pk=invoice.pk))


@transaction.atomic
def record_payment(invoice, *, amount=None, method, reference="", paid_at=None, note="", user=None):
    """Record money received. A plan request that becomes fully paid starts its subscription."""
    invoice = lock_invoice(invoice)
    if invoice.status not in Invoice.OPEN_STATUSES:
        raise serializers.ValidationError({"invoice": f"A {invoice.get_status_display().lower()} invoice cannot take payments."})
    balance = invoice.balance_due
    amount = balance if amount is None else amount
    if amount <= ZERO:
        raise serializers.ValidationError({"amount": "Amount must be greater than zero."})
    if amount > balance:
        raise serializers.ValidationError({"amount": f"Amount is more than the balance due ({balance})."})
    payment = InvoicePayment.objects.create(
        invoice=invoice, kind=InvoicePayment.Kind.PAYMENT, amount=amount, method=method, reference=reference,
        paid_at=paid_at or timezone.now(), note=note, recorded_by=user,
    )
    refresh_invoice(invoice)
    activated = None
    if invoice.status == Invoice.Status.PAID and invoice.kind == Invoice.Kind.PLAN_REQUEST and not invoice.subscription_id:
        activated = activate_plan_request(invoice)
    log_action(user, AuditLog.Action.PAYMENT_RECORDED, f"Recorded {amount} {invoice.currency} for {invoice.number}",
               business=invoice.business, target=invoice, amount=amount, method=method, reference=reference,
               invoice_status=invoice.status)
    from billing.emails import send_payment_email

    transaction.on_commit(lambda: _send(send_payment_email, invoice.pk, payment.pk, bool(activated)))
    return payment


@transaction.atomic
def record_refund(invoice, *, amount=None, method, reference="", paid_at=None, note="", end_subscription=False, user=None):
    invoice = lock_invoice(invoice)
    refundable = invoice.amount_paid - invoice.amount_refunded
    if invoice.status == Invoice.Status.VOID or refundable <= ZERO:
        raise serializers.ValidationError({"invoice": "Nothing has been paid on this invoice, so there is nothing to refund."})
    amount = refundable if amount is None else amount
    if amount <= ZERO:
        raise serializers.ValidationError({"amount": "Amount must be greater than zero."})
    if amount > refundable:
        raise serializers.ValidationError({"amount": f"Amount is more than what was paid ({refundable})."})
    refund = InvoicePayment.objects.create(
        invoice=invoice, kind=InvoicePayment.Kind.REFUND, amount=amount, method=method, reference=reference,
        paid_at=paid_at or timezone.now(), note=note, recorded_by=user,
    )
    refresh_invoice(invoice)
    subscription_ended = False
    subscription = invoice.subscription
    if end_subscription and subscription and subscription.is_active:
        now = timezone.now()
        subscription.is_active = False
        subscription.end_date = min(subscription.end_date or now, now)
        subscription.save(update_fields=("is_active", "end_date"))
        subscription_ended = True
    log_action(user, AuditLog.Action.REFUND_RECORDED, f"Refunded {amount} {invoice.currency} on {invoice.number}",
               business=invoice.business, target=invoice, amount=amount, method=method, reference=reference,
               subscription_ended=subscription_ended)
    from billing.emails import send_refund_email

    transaction.on_commit(lambda: _send(send_refund_email, invoice.pk, refund.pk))
    return refund


@transaction.atomic
def void_invoice(invoice, *, reason, user=None, action=AuditLog.Action.INVOICE_VOIDED):
    """Cancel an invoice nothing was paid on (a mistake, or a rejected or cancelled plan request)."""
    invoice = lock_invoice(invoice)
    if invoice.status != Invoice.Status.UNPAID:
        raise serializers.ValidationError({"invoice": "Only unpaid invoices with no payments can be voided. Refund the payments instead."})
    invoice.status = Invoice.Status.VOID
    invoice.void_reason = reason
    invoice.save(update_fields=("status", "void_reason", "updated_at"))
    log_action(user, action, f"{invoice.number} voided: {reason}", business=invoice.business, target=invoice, reason=reason)
    return invoice


def activate_plan_request(invoice):
    """Start the subscription a fully paid plan request was for."""
    from users_auth.subscriptions import start_subscription

    business = invoice.business
    _, subscription = start_subscription(business, invoice.plan, invoice.coupon)
    invoice.subscription = subscription
    invoice.period_start = subscription.period_start
    invoice.period_end = subscription.end_date
    invoice.save(update_fields=("subscription", "period_start", "period_end", "updated_at"))
    return subscription


@transaction.atomic
def change_subscription(business, plan, coupon=None, *, user=None, payment=None):
    """Super admin starts or renews a paid plan: new subscription, its invoice, and optionally the payment for it."""
    from users_auth.subscriptions import start_subscription

    previous, subscription = start_subscription(business, plan, coupon)
    invoice = create_invoice(business=business, plan=plan, coupon=coupon, subscription=subscription, created_by=user)
    log_action(user, AuditLog.Action.SUBSCRIPTION_CHANGED,
               f"{business.name}: {plan.name} ({plan.billing_cycle}) until {subscription.end_date:%Y-%m-%d}",
               business=business, target=subscription, plan=plan.name, invoice=invoice.number,
               previous_plan=previous.plan.name if previous else None)
    if payment and invoice.status in Invoice.OPEN_STATUSES:
        record_payment(invoice, user=user, **payment)
        invoice.refresh_from_db()
    elif invoice.status in Invoice.OPEN_STATUSES:
        from billing.emails import send_invoice_email

        transaction.on_commit(lambda: _send(send_invoice_email, invoice.pk))
    return previous, subscription, invoice


def _send(func, *args):
    from core.utils.mail import send_in_background

    send_in_background(func, *args)
