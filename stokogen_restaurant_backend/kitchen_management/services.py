from django.db import transaction
from django.utils import timezone

from kitchen_management.models import (
    KitchenItemStatusLogModel,
    KitchenTicketItemAssignmentModel,
    KitchenTicketItemModel,
    KitchenTicketModel,
)
from inventory_purchasing_management.order_stock import sync_order_stock
from order_management.models import OrderItemModel


ORDER_ITEM_STATUS_MAP = {
    KitchenTicketItemModel.Status.PENDING: OrderItemModel.KitchenStatus.PENDING,
    KitchenTicketItemModel.Status.PREPARING: OrderItemModel.KitchenStatus.PREPARING,
    KitchenTicketItemModel.Status.READY: OrderItemModel.KitchenStatus.READY,
    KitchenTicketItemModel.Status.SERVED: OrderItemModel.KitchenStatus.SERVED,
    KitchenTicketItemModel.Status.CANCELLED: OrderItemModel.KitchenStatus.CANCELLED,
}


def unserved_ticket(**filters):
    """A kitchen ticket that is neither served nor cancelled; its tables must stay occupied."""
    done = (KitchenTicketModel.Status.SERVED, KitchenTicketModel.Status.CANCELLED)
    return KitchenTicketModel.objects.filter(**filters).exclude(status__in=done).select_related("order").first()


def unserved_ticket_message(ticket):
    return (
        f"Kitchen ticket {ticket.ticket_number} for order {ticket.order.order_number} is {ticket.get_status_display()}. "
        "Tables can be released after it is served."
    )


@transaction.atomic
def sync_kitchen_ticket_for_order(order):
    ticket, created = KitchenTicketModel.objects.select_for_update().get_or_create(
        order=order,
        defaults={
            "business": order.branch.business,
            "branch": order.branch,
            "ticket_number": KitchenTicketModel.generate_ticket_number(order.branch),
        },
    )
    if not created and (ticket.branch_id != order.branch_id or ticket.business_id != order.branch.business_id):
        ticket.business = order.branch.business
        ticket.branch = order.branch
        ticket.save(update_fields=("business", "branch", "updated_at"))

    existing_order_item_ids = set(order.items.values_list("id", flat=True))
    for order_item in order.items.all():
        KitchenTicketItemModel.objects.update_or_create(
            order_item=order_item,
            defaults={
                "ticket": ticket,
                "item_name": order_item.item_name,
                "quantity": order_item.quantity,
                "note": order_item.note,
                "status": order_item.kitchen_status,
            },
        )

    stale_items = ticket.items.exclude(order_item_id__in=existing_order_item_ids)
    for item in stale_items:
        update_ticket_item_status(item, KitchenTicketItemModel.Status.CANCELLED, user=None, note="Order item removed.")
    refresh_ticket_status(ticket)
    return ticket


def refresh_ticket_status(ticket):
    statuses = list(ticket.items.values_list("status", flat=True))
    now = timezone.now()
    if not statuses:
        ticket.status = KitchenTicketModel.Status.CANCELLED
    elif all(status == KitchenTicketItemModel.Status.CANCELLED for status in statuses):
        ticket.status = KitchenTicketModel.Status.CANCELLED
    elif all(status == KitchenTicketItemModel.Status.SERVED for status in statuses):
        ticket.status = KitchenTicketModel.Status.SERVED
        ticket.served_at = ticket.served_at or now
    elif all(status in (KitchenTicketItemModel.Status.READY, KitchenTicketItemModel.Status.SERVED, KitchenTicketItemModel.Status.CANCELLED) for status in statuses):
        ticket.status = KitchenTicketModel.Status.READY
        ticket.ready_at = ticket.ready_at or now
    elif any(status == KitchenTicketItemModel.Status.PREPARING for status in statuses):
        ticket.status = KitchenTicketModel.Status.IN_PROGRESS
        ticket.accepted_at = ticket.accepted_at or now
    elif ticket.status == KitchenTicketModel.Status.NEW:
        pass
    else:
        ticket.status = KitchenTicketModel.Status.ACCEPTED
        ticket.accepted_at = ticket.accepted_at or now
    ticket.save(update_fields=("status", "accepted_at", "ready_at", "served_at", "updated_at"))
    return ticket


@transaction.atomic
def update_ticket_status(ticket, status, user=None, note=None):
    now = timezone.now()
    if status == KitchenTicketModel.Status.ACCEPTED:
        ticket.accepted_at = ticket.accepted_at or now
    elif status == KitchenTicketModel.Status.IN_PROGRESS:
        ticket.accepted_at = ticket.accepted_at or now
        for item in ticket.items.filter(status=KitchenTicketItemModel.Status.PENDING):
            update_ticket_item_status(item, KitchenTicketItemModel.Status.PREPARING, user=user, note=note)
    elif status == KitchenTicketModel.Status.READY:
        ticket.ready_at = ticket.ready_at or now
        for item in ticket.items.exclude(status__in=(KitchenTicketItemModel.Status.SERVED, KitchenTicketItemModel.Status.CANCELLED)):
            update_ticket_item_status(item, KitchenTicketItemModel.Status.READY, user=user, note=note)
    elif status == KitchenTicketModel.Status.SERVED:
        ticket.served_at = ticket.served_at or now
        for item in ticket.items.exclude(status=KitchenTicketItemModel.Status.CANCELLED):
            update_ticket_item_status(item, KitchenTicketItemModel.Status.SERVED, user=user, note=note)
    elif status == KitchenTicketModel.Status.CANCELLED:
        for item in ticket.items.exclude(status=KitchenTicketItemModel.Status.CANCELLED):
            update_ticket_item_status(item, KitchenTicketItemModel.Status.CANCELLED, user=user, note=note)
    ticket.status = status
    ticket.save(update_fields=("status", "accepted_at", "ready_at", "served_at", "updated_at"))
    return ticket


@transaction.atomic
def update_ticket_item_status(ticket_item, status, user=None, note=None):
    ticket_item = KitchenTicketItemModel.objects.select_for_update().select_related("order_item", "ticket").get(pk=ticket_item.pk)
    previous_status = ticket_item.status
    now = timezone.now()
    ticket_item.status = status
    if status == KitchenTicketItemModel.Status.PREPARING:
        ticket_item.started_at = ticket_item.started_at or now
        KitchenTicketItemAssignmentModel.objects.filter(ticket_item=ticket_item, is_active=True, started_at__isnull=True).update(started_at=now)
    elif status == KitchenTicketItemModel.Status.READY:
        ticket_item.ready_at = ticket_item.ready_at or now
        KitchenTicketItemAssignmentModel.objects.filter(ticket_item=ticket_item, is_active=True, completed_at__isnull=True).update(completed_at=now)
    elif status == KitchenTicketItemModel.Status.SERVED:
        ticket_item.served_at = ticket_item.served_at or now
        KitchenTicketItemAssignmentModel.objects.filter(ticket_item=ticket_item, is_active=True, completed_at__isnull=True).update(completed_at=now)
    ticket_item.save(update_fields=("status", "started_at", "ready_at", "served_at", "updated_at"))
    ticket_item.order_item.kitchen_status = ORDER_ITEM_STATUS_MAP[status]
    ticket_item.order_item.save(update_fields=("kitchen_status", "updated_at"))
    if previous_status != status:
        KitchenItemStatusLogModel.objects.create(
            ticket_item=ticket_item,
            previous_status=previous_status,
            new_status=status,
            changed_by=user if getattr(user, "is_authenticated", False) else None,
            note=note,
        )
        if KitchenTicketItemModel.Status.CANCELLED in (previous_status, status):
            sync_order_stock(ticket_item.ticket.order, user=user)
    refresh_ticket_status(ticket_item.ticket)
    return ticket_item
