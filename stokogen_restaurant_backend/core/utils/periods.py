"""A date range in each branch's own local time, for filtering by created_at or by a date field."""
from datetime import datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

from core.utils.timezones import branch_localdate, branch_tz


class LocalPeriod:
    """A date range in each branch's own local time. Without dates, the last `default_days` days."""

    def __init__(self, branches, date_from=None, date_to=None, default_days=30, days_back=0):
        self.branches = branches
        self.date_from, self.date_to = date_from, date_to
        self.default_days, self.days_back = default_days, days_back

    def dates(self, branch):
        if self.date_from:
            return self.date_from, self.date_to
        date_to = branch_localdate(branch) - timedelta(days=self.days_back)
        return date_to - timedelta(days=self.default_days - 1), date_to

    def bounds(self, branch):
        date_from, date_to = self.dates(branch)
        tz = branch_tz(branch)
        start = timezone.make_aware(datetime.combine(date_from, time.min), tz)
        end = timezone.make_aware(datetime.combine(date_to + timedelta(days=1), time.min), tz)
        return start, end

    def q(self, branch_field="branch", time_field="created_at"):
        query = Q(pk__in=[])
        for branch in self.branches:
            start, end = self.bounds(branch)
            query |= Q(**{branch_field: branch, f"{time_field}__gte": start, f"{time_field}__lt": end})
        return query

    def date_q(self, branch_field="branch", date_field="purchase_date"):
        query = Q(pk__in=[])
        for branch in self.branches:
            date_from, date_to = self.dates(branch)
            query |= Q(**{branch_field: branch, f"{date_field}__range": (date_from, date_to)})
        return query

    def describe(self):
        if self.date_from:
            return {"date_from": self.date_from, "date_to": self.date_to}
        if not self.branches:
            return {"date_from": None, "date_to": None}
        # Branch zones can differ by a day; report the first branch's local dates.
        date_from, date_to = self.dates(self.branches[0])
        return {"date_from": date_from, "date_to": date_to}
