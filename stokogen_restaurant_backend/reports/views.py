from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from core.utils.api_response import api_response
from core.utils.periods import LocalPeriod
from reports import services
from reports.scope import INVENTORY_ROLES, SALES_ROLES, ReportQuerySerializer, report_branches


class ReportView(generics.GenericAPIView):
    permission_classes = (IsAuthenticated,)
    allowed_roles = SALES_ROLES
    message = "Report retrieved successfully"

    def get(self, request, *args, **kwargs):
        query = ReportQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        branches = report_branches(request.user, params, self.allowed_roles)
        period = LocalPeriod(branches, params.get("date_from"), params.get("date_to"))
        return api_response(success=True, message=self.message, data=self.build(branches, period, params))

    def build(self, branches, period, params):
        raise NotImplementedError


class DashboardReportView(ReportView):
    message = "Dashboard retrieved successfully"

    def build(self, branches, period, params):
        return services.dashboard(branches)


class SalesReportView(ReportView):
    def build(self, branches, period, params):
        return services.sales_report(period, params["group_by"])


class PaymentsReportView(ReportView):
    def build(self, branches, period, params):
        return services.payments_report(period)


class TopItemsReportView(ReportView):
    def build(self, branches, period, params):
        return {**period.describe(), "items": services.top_items(period, params["limit"], params["sort"])}


class InventoryReportView(ReportView):
    allowed_roles = INVENTORY_ROLES

    def build(self, branches, period, params):
        return services.inventory_report(period, params["limit"])


class PurchasesReportView(ReportView):
    allowed_roles = INVENTORY_ROLES

    def build(self, branches, period, params):
        return services.purchases_report(period, params["limit"])
