"""Model changes that branch screens (POS, kitchen display, floor plan) react to."""
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from kitchen_management.models import KitchenTicketItemModel, KitchenTicketModel
from order_management.models import OrderModel, PaymentModel, ReservationModel
from realtime.events import publish


def _action(created):
    return "created" if created else "updated"


def _order_data(order):
    return {
        "order_number": order.order_number,
        "order_type": order.order_type,
        "payment_status": order.payment_status,
    }


@receiver(post_save, sender=OrderModel)
def order_saved(sender, instance, created, **kwargs):
    publish(f"order.{_action(created)}", instance.branch_id, instance.pk, **_order_data(instance))


@receiver(post_delete, sender=OrderModel)
def order_deleted(sender, instance, **kwargs):
    publish("order.deleted", instance.branch_id, instance.pk, order_number=instance.order_number)


@receiver(post_save, sender=PaymentModel)
@receiver(post_delete, sender=PaymentModel)
def payment_changed(sender, instance, **kwargs):
    # Payments change the order's totals, so they are announced as an order update.
    order = OrderModel.objects.filter(pk=instance.order_id).only("pk", "branch_id", "order_number", "order_type", "payment_status").first()
    if order:
        publish("order.updated", order.branch_id, order.pk, **_order_data(order))


def _ticket_order_data(ticket):
    """Order type and tables, so the kitchen board can show a new ticket before it refetches."""
    order = OrderModel.objects.filter(pk=ticket.order_id).only("pk", "order_type").first()
    if not order:
        return {}
    return {"order_type": order.order_type,
            "table_numbers": sorted(order.tables.values_list("table_number", flat=True))}


@receiver(post_save, sender=KitchenTicketModel)
def ticket_saved(sender, instance, created, **kwargs):
    publish(f"kitchen_ticket.{_action(created)}", instance.branch_id, instance.pk,
            ticket_number=instance.ticket_number, order_id=str(instance.order_id), status=instance.status,
            priority=instance.priority, **(_ticket_order_data(instance) if created else {}))


@receiver(post_delete, sender=KitchenTicketModel)
def ticket_deleted(sender, instance, **kwargs):
    publish("kitchen_ticket.deleted", instance.branch_id, instance.pk, ticket_number=instance.ticket_number)


@receiver(post_save, sender=KitchenTicketItemModel)
def ticket_item_saved(sender, instance, created, **kwargs):
    ticket = KitchenTicketModel.objects.filter(pk=instance.ticket_id).only("pk", "branch_id", "ticket_number", "order_id", "status", "priority").first()
    if ticket:
        # An item change is shown on its ticket; one ticket event per transaction is enough.
        publish("kitchen_ticket.updated", ticket.branch_id, ticket.pk, ticket_number=ticket.ticket_number,
                order_id=str(ticket.order_id), status=ticket.status, priority=ticket.priority)


@receiver(post_save, sender=ReservationModel)
def reservation_saved(sender, instance, created, **kwargs):
    publish(f"reservation.{_action(created)}", instance.branch_id, instance.pk, status=instance.status,
            reservation_date=str(instance.reservation_date), reservation_time=str(instance.reservation_time))


@receiver(post_delete, sender=ReservationModel)
def reservation_deleted(sender, instance, **kwargs):
    publish("reservation.deleted", instance.branch_id, instance.pk)
