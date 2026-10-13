from django.contrib import admin

from kitchen_management.models import (
    KitchenItemStatusLogModel,
    KitchenTicketAssignmentModel,
    KitchenTicketItemAssignmentModel,
    KitchenTicketItemModel,
    KitchenTicketModel,
)


admin.site.register(KitchenTicketModel)
admin.site.register(KitchenTicketItemModel)
admin.site.register(KitchenTicketAssignmentModel)
admin.site.register(KitchenTicketItemAssignmentModel)
admin.site.register(KitchenItemStatusLogModel)
