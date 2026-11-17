"""Customer receipts for an order: data for the frontend, a printable page and an email."""
from datetime import datetime

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db.models import Sum
from django.template.loader import render_to_string
from django.utils import timezone

from core.utils.currencies import currency_info
from core.utils.mail import send_in_background
from core.utils.timezones import branch_tz
from order_management.loyalty import EARN_TYPES
from order_management.models import LoyaltyTransactionModel, PaymentModel

REDEEM_TYPES = (LoyaltyTransactionModel.Type.REDEEM, LoyaltyTransactionModel.Type.REDEEM_RETURN)


def _money(value):
    return f"{value:.2f}"


def _local(value, tz):
    return timezone.localtime(value, tz).isoformat() if value else None


def _logo_url(business, request):
    if not business.logo:
        return None
    url = business.logo.url
    return request.build_absolute_uri(url) if request else url


def _loyalty(order):
    if not order.customer_id:
        return None
    totals = {
        key: abs(
            LoyaltyTransactionModel.objects.filter(order=order, transaction_type__in=types).aggregate(total=Sum("points"))["total"] or 0
        )
        for key, types in (("earned", EARN_TYPES), ("redeemed", REDEEM_TYPES))
    }
    if not any(totals.values()) and not order.customer.loyalty_points:
        return None
    return {
        "points_earned": totals["earned"],
        "points_redeemed": totals["redeemed"],
        "points_balance": order.customer.loyalty_points,
    }


def build_receipt(order, request=None):
    branch = order.branch
    business = branch.business
    tz = branch_tz(branch)
    payable = order.payable_amount
    payments = [
        {
            "method": payment.payment_method,
            "method_display": payment.get_payment_method_display(),
            "amount": _money(payment.amount),
            "loyalty_points": payment.loyalty_points or None,
            "transaction_reference": payment.transaction_reference or None,
            "paid_at": _local(payment.created_at, tz),
        }
        for payment in order.payments.all()
        if payment.status == PaymentModel.Status.COMPLETED
    ]
    items = [
        {
            "name": item.item_name,
            "quantity": item.quantity,
            "unit_price": _money(item.unit_price),
            "total_price": _money(item.total_price),
            "addons": [{"name": addon.name, "price": _money(addon.price)} for addon in item.addons.all()],
            "modifiers": [
                {"group": modifier.group_name, "name": modifier.name, "extra_price": _money(modifier.extra_price)}
                for modifier in item.modifiers.all()
            ],
            "note": item.note or None,
        }
        for item in order.items.all()
    ]
    return {
        "receipt_number": order.order_number,
        "business": {
            "name": business.name,
            "address": business.address,
            "phone_number": business.phone_number,
            "email": business.email,
            "website": business.website,
            "logo": _logo_url(business, request),
        },
        "branch": {
            "name": branch.name,
            "address": branch.address,
            "phone_number": branch.phone_number,
        },
        "currency": currency_info(business.currency),
        "time_zone": str(tz),
        "ordered_at": _local(order.created_at, tz),
        "printed_at": _local(timezone.now(), tz),
        "order_type": order.order_type,
        "order_type_display": order.get_order_type_display(),
        "tables": sorted(table.table_number for table in order.tables.all()),
        "guest_count": order.guest_count,
        "waiter": order.waiter.full_name if order.waiter else None,
        "customer": {
            "name": order.customer.full_name,
            "phone": order.customer.phone,
            "email": order.customer.email,
        } if order.customer else None,
        "items": items,
        "subtotal": _money(order.subtotal),
        "offer_code": order.offer.code if order.offer else None,
        "discount_amount": _money(order.discount_amount),
        "vat_tax_percentage": _money(branch.vat_tax_percentage) if branch.vat_tax_percentage is not None else None,
        "tax_amount": _money(order.tax_amount),
        "service_charge": _money(order.service_charge),
        "delivery_charge": _money(order.delivery_charge),
        "total": _money(payable),
        "paid_amount": _money(order.paid_amount),
        "due_amount": _money(max(payable - order.paid_amount, 0)),
        "payment_status": order.payment_status,
        "payments": payments,
        "loyalty": _loyalty(order),
        "notes": order.notes or None,
    }


def _template_context(receipt):
    def display(value):
        return datetime.fromisoformat(value).strftime("%d %b %Y, %I:%M %p") if value else ""
    return {
        "receipt": receipt,
        "ordered_at": display(receipt["ordered_at"]),
        "printed_at": display(receipt["printed_at"]),
    }


def render_receipt_html(receipt):
    return render_to_string("order_management/receipt.html", _template_context(receipt))


def email_receipt(receipt, recipient):
    """Build the receipt email now and send it in the background."""
    business_name = receipt["business"]["name"] or "Stokogen"
    subject = f"Your receipt {receipt['receipt_number']} from {business_name}"
    text = render_to_string("order_management/receipt.txt", _template_context(receipt))
    message = EmailMultiAlternatives(subject, text, settings.DEFAULT_FROM_EMAIL, [recipient])
    message.attach_alternative(render_receipt_html(receipt), "text/html")
    send_in_background(message.send)


def share_url(order):
    """Link to the frontend's public invoice page, or None when PUBLIC_INVOICE_URL is not set."""
    template = settings.PUBLIC_INVOICE_URL
    if not template or not order.share_token:
        return None
    return template.replace("{token}", order.share_token) if "{token}" in template else f"{template.rstrip('/')}/{order.share_token}"


def public_invoice(order, request=None):
    """What a guest may see without logging in: no staff, no customer contact details, no internal references."""
    receipt = build_receipt(order, request)
    business = receipt["business"]
    return {
        "order_number": receipt["receipt_number"],
        "ordered_at": receipt["ordered_at"],
        "time_zone": receipt["time_zone"],
        "order_type": receipt["order_type"],
        "order_type_display": receipt["order_type_display"],
        "tables": receipt["tables"],
        "business": {"name": business["name"], "address": business["address"], "phone_number": business["phone_number"],
                     "logo": business["logo"]},
        "branch": {"name": receipt["branch"]["name"]},
        "customer": {"name": receipt["customer"]["name"]} if receipt["customer"] else None,
        "items": receipt["items"],
        "subtotal": receipt["subtotal"],
        "discount_amount": receipt["discount_amount"],
        "vat_tax_percentage": receipt["vat_tax_percentage"],
        "tax_amount": receipt["tax_amount"],
        "service_charge": receipt["service_charge"],
        "delivery_charge": receipt["delivery_charge"],
        "payable_amount": receipt["total"],
        "paid_amount": receipt["paid_amount"],
        "balance": receipt["due_amount"],
        "payment_status": receipt["payment_status"],
        "payments": [{"method": p["method"], "method_display": p["method_display"], "amount": p["amount"], "paid_at": p["paid_at"]}
                     for p in receipt["payments"]],
        "currency": receipt["currency"],
    }
