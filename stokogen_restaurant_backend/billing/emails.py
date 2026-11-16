"""Billing and platform emails to business owners and super admins. Called in the background after commit."""
import logging

from django.conf import settings
from django.core.mail import get_connection
from django.utils import timezone

from billing.models import Announcement, Invoice, InvoicePayment
from billing.platform import platform_currency, platform_settings
from core.utils.mail import branded_email, login_button, send_branded_email
from core.utils.timezones import business_tz

logger = logging.getLogger(__name__)


def money(amount):
    return f"{platform_currency()['symbol']}{amount:,.2f}"


def _owner_email(business):
    return business.owner.email if business.owner_id and business.owner.email else None


def _invoice(pk):
    return Invoice.objects.select_related("business__owner", "plan", "subscription").get(pk=pk)


def _local(business, value, fmt="%d %b %Y"):
    return timezone.localtime(value, business_tz(business)).strftime(fmt) if value else "—"


def _pay_note():
    instructions = platform_settings().payment_instructions
    return f"How to pay:\n{instructions}" if instructions else "Reply to this email or contact us to arrange payment."


def _invoice_rows(invoice):
    rows = [
        {"label": "Invoice", "value": invoice.number, "mono": True},
        {"label": "Plan", "value": f"{invoice.plan.name} ({invoice.billing_cycle})"},
    ]
    if invoice.discount_amount:
        rows.append({"label": "Discount", "value": f"-{money(invoice.discount_amount)}"})
    rows.append({"label": "Total", "value": money(invoice.total_amount)})
    return rows


def send_invoice_email(invoice_pk):
    invoice = _invoice(invoice_pk)
    business, to = invoice.business, _owner_email(invoice.business)
    if not to or invoice.status not in Invoice.OPEN_STATUSES:
        return
    due = f"{invoice.due_date:%d %b %Y}"
    subject = f"Invoice {invoice.number} for {money(invoice.balance_due)}"
    text = (f"Invoice {invoice.number} for the {invoice.plan.name} plan of {business.name}.\n"
            f"Amount due: {money(invoice.balance_due)}, due on {due}.\n\n{_pay_note()}")
    waiting = invoice.kind == Invoice.Kind.PLAN_REQUEST
    send_branded_email(
        subject, text, [to], eyebrow="Invoice", heading=f"{money(invoice.balance_due)} due on {due}",
        preheader=f"Invoice {invoice.number} for {business.name}",
        paragraphs=[f"Here is the invoice for the {invoice.plan.name} plan of {business.name}."
                    + (" The plan starts as soon as the payment is received." if waiting else "")],
        details=_invoice_rows(invoice) + [{"label": "Due date", "value": due, "highlight": True}],
        button=login_button("View invoice"), note=_pay_note(),
    )


def send_payment_email(invoice_pk, payment_pk, activated=False):
    invoice = _invoice(invoice_pk)
    payment = InvoicePayment.objects.get(pk=payment_pk)
    business, to = invoice.business, _owner_email(invoice.business)
    if not to:
        return
    rows = [
        {"label": "Invoice", "value": invoice.number, "mono": True},
        {"label": "Amount received", "value": money(payment.amount), "highlight": True},
        {"label": "Method", "value": payment.get_method_display()},
    ]
    if payment.reference:
        rows.append({"label": "Reference", "value": payment.reference, "mono": True})
    rows.append({"label": "Balance due", "value": money(invoice.balance_due)})
    if activated and invoice.subscription:
        rows.append({"label": "Plan active until", "value": _local(business, invoice.subscription.end_date)})
    heading = f"Your {invoice.plan.name} plan is active" if activated else "Payment received, thank you"
    send_branded_email(
        f"Payment received for {invoice.number}",
        f"We received {money(payment.amount)} for invoice {invoice.number} ({business.name}). "
        f"Balance due: {money(invoice.balance_due)}.",
        [to], tone="success", eyebrow="Payment received", heading=heading,
        paragraphs=[f"We received {money(payment.amount)} for {business.name}."],
        details=rows, button=login_button("Open Stokogen"),
        note=None if invoice.balance_due == 0 else f"The remaining {money(invoice.balance_due)} is due on {invoice.due_date:%d %b %Y}.",
    )


def send_refund_email(invoice_pk, refund_pk):
    invoice = _invoice(invoice_pk)
    refund = InvoicePayment.objects.get(pk=refund_pk)
    to = _owner_email(invoice.business)
    if not to:
        return
    send_branded_email(
        f"Refund for {invoice.number}",
        f"We refunded {money(refund.amount)} on invoice {invoice.number} by {refund.get_method_display()}.",
        [to], eyebrow="Refund", heading=f"{money(refund.amount)} refunded",
        paragraphs=[f"We refunded {money(refund.amount)} on invoice {invoice.number} for {invoice.business.name}."],
        details=[{"label": "Invoice", "value": invoice.number, "mono": True},
                 {"label": "Refund", "value": money(refund.amount), "highlight": True},
                 {"label": "Method", "value": refund.get_method_display()}]
        + ([{"label": "Reference", "value": refund.reference, "mono": True}] if refund.reference else []),
        note="It can take a few working days to reach your account, depending on your bank.",
    )


def send_invoice_reminder(invoice, days_until_due):
    to = _owner_email(invoice.business)
    if not to:
        return False
    due = f"{invoice.due_date:%d %b %Y}"
    if days_until_due > 0:
        subject, heading, tone = f"Invoice {invoice.number} is due in {days_until_due} day{'s' if days_until_due != 1 else ''}", \
            f"Payment due on {due}", "warning"
    elif days_until_due == 0:
        subject, heading, tone = f"Invoice {invoice.number} is due today", "Payment due today", "warning"
    else:
        late = -days_until_due
        subject, heading, tone = f"Invoice {invoice.number} is overdue", f"Payment is {late} day{'s' if late != 1 else ''} overdue", "danger"
    send_branded_email(
        subject, f"{subject}. Amount due: {money(invoice.balance_due)} (due {due}).\n\n{_pay_note()}", [to],
        tone=tone, eyebrow="Payment reminder", heading=heading,
        paragraphs=[f"Invoice {invoice.number} for {invoice.business.name} has {money(invoice.balance_due)} left to pay."],
        details=_invoice_rows(invoice) + [{"label": "Balance due", "value": money(invoice.balance_due), "highlight": True},
                                          {"label": "Due date", "value": due}],
        button=login_button("View invoice"), note=_pay_note(),
    )
    return True


def send_plan_request_alert(invoice_pk):
    """Tell the super admins a business asked for a plan and is waiting to pay."""
    from users_auth.models import User

    invoice = _invoice(invoice_pk)
    emails = list(User.objects.filter(role=User.Role.SUPER_ADMIN, is_active=True).exclude(email="")
                  .exclude(email__isnull=True).values_list("email", flat=True))
    if not emails:
        return
    business = invoice.business
    send_branded_email(
        f"Plan request from {business.name}: {invoice.plan.name}",
        f"{business.name} requested the {invoice.plan.name} plan. Invoice {invoice.number}, {money(invoice.total_amount)}.",
        emails, eyebrow="Plan request", heading=f"{business.name} wants the {invoice.plan.name} plan",
        paragraphs=["Record the payment on the invoice when it arrives; the plan starts automatically."],
        details=[{"label": "Business", "value": business.name},
                 {"label": "Owner", "value": _owner_email(business) or "—"}] + _invoice_rows(invoice),
        button=login_button("Open Stokogen"),
    )


def send_account_notice(business_pk, kind, **context):
    """Suspended, reactivated or extended."""
    from users_auth.models import BusinessModel

    business = BusinessModel.objects.select_related("owner", "subscription__plan").get(pk=business_pk)
    to = _owner_email(business)
    if not to:
        return
    if kind == "suspended":
        reason = business.suspension_reason or "No reason given."
        send_branded_email(
            f"{business.name} has been suspended", f"{business.name} has been suspended. Reason: {reason}\n"
            "Your data is safe but read-only. Contact support to resolve this.", [to],
            tone="danger", eyebrow="Account suspended", heading=f"{business.name} has been suspended",
            paragraphs=["Your data is safe, but it is read-only until the account is reactivated."],
            details=[{"label": "Reason", "value": reason}], note="Reply to this email or contact support to resolve this.",
        )
    elif kind == "reactivated":
        send_branded_email(
            f"{business.name} is active again", f"{business.name} has been reactivated. You have full access again.", [to],
            tone="success", eyebrow="Account reactivated", heading="Welcome back",
            paragraphs=[f"{business.name} has been reactivated. You have full access again."], button=login_button("Open Stokogen"),
        )
    elif kind == "extended":
        subscription = business.subscription
        days = context["days"]
        send_branded_email(
            f"{days} extra day{'s' if days != 1 else ''} added to your plan",
            f"We added {days} days to the {subscription.plan.name} plan of {business.name}. "
            f"It now ends on {_local(business, subscription.end_date, '%d %b %Y, %I:%M %p')}.", [to],
            tone="success", eyebrow="Subscription extended", heading=f"{days} extra day{'s' if days != 1 else ''}, on us",
            paragraphs=[f"We added {days} days to the {subscription.plan.name} plan of {business.name}."]
            + ([context["reason"]] if context.get("reason") else []),
            details=[{"label": "Plan", "value": subscription.plan.name},
                     {"label": "Now ends", "value": _local(business, subscription.end_date, "%d %b %Y, %I:%M %p"), "highlight": True}],
            button=login_button("Open Stokogen"),
        )


ANNOUNCEMENT_TONES = {Announcement.Level.INFO: "brand", Announcement.Level.WARNING: "warning", Announcement.Level.CRITICAL: "danger"}


def send_announcement_emails(announcement_pk):
    """Email every business owner in the audience, reusing one SMTP connection per batch."""
    from users_auth.models import BusinessModel

    announcement = Announcement.objects.get(pk=announcement_pk)
    businesses = BusinessModel.objects.filter(is_active=True, owner__isnull=False).select_related("owner")
    if announcement.audience == Announcement.Audience.SELECTED:
        businesses = businesses.filter(pk__in=announcement.businesses.values("pk"))
    emails = sorted({b.owner.email for b in businesses if b.owner.email})
    batch_size = max(settings.ANNOUNCEMENT_EMAIL_BATCH_SIZE, 1)
    for start in range(0, len(emails), batch_size):
        messages = [
            branded_email(
                announcement.title, announcement.message, [email], tone=ANNOUNCEMENT_TONES[announcement.level],
                eyebrow=announcement.get_level_display(), heading=announcement.title,
                paragraphs=announcement.message.split("\n\n"), button=login_button("Open Stokogen"),
            )
            for email in emails[start:start + batch_size]
        ]
        try:
            with get_connection() as connection:
                connection.send_messages(messages)
        except Exception:
            logger.exception("Could not send announcement %s emails %s-%s", announcement_pk, start, start + len(messages))
    Announcement.objects.filter(pk=announcement_pk).update(emailed_at=timezone.now())
