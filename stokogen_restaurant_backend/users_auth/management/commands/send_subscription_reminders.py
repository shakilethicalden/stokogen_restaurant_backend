"""Email business owners before and when their subscription ends. Run once a day, e.g. from cron:

    0 9 * * *  cd /path/to/project && python manage.py send_subscription_reminders
"""
from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.utils import timezone

from core.utils.timezones import business_localdate, business_tz
from users_auth.models import BusinessModel


def reminder_message(business, days_left):
    end = timezone.localtime(business.subscription.end_date, business_tz(business))
    plan = business.subscription.plan.name
    if days_left > 0:
        return (
            f"Your {plan} subscription ends in {days_left} day{'s' if days_left != 1 else ''}",
            f"The {plan} subscription for {business.name} ends on {end:%Y-%m-%d %H:%M}. Renew it to keep full access.",
        )
    if days_left == 0:
        return (
            f"Your {plan} subscription ends today",
            f"The {plan} subscription for {business.name} ends today at {end:%H:%M}. "
            f"You keep full access for {settings.SUBSCRIPTION_GRACE_DAYS} more days; after that your data becomes read-only "
            "until you renew.",
        )
    return (
        "Your subscription has expired",
        f"The grace period for {business.name} has ended. Your data is now read-only. Renew the subscription to "
        "create orders and make changes again.",
    )


class Command(BaseCommand):
    help = "Email business owners whose subscription ends soon, ends today, or whose grace period just ended."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="List the emails without sending them.")

    def handle(self, *args, **options):
        send_on = set(settings.SUBSCRIPTION_REMINDER_DAYS) | {0, -settings.SUBSCRIPTION_GRACE_DAYS}
        businesses = BusinessModel.objects.select_related("owner", "subscription__plan").filter(
            is_active=True, subscription__is_active=True, subscription__end_date__isnull=False, owner__isnull=False,
        )
        sent = 0
        for business in businesses:
            end_date = timezone.localtime(business.subscription.end_date, business_tz(business)).date()
            days_left = (end_date - business_localdate(business)).days
            if days_left not in send_on or not business.owner.email:
                continue
            subject, message = reminder_message(business, days_left)
            if options["dry_run"]:
                self.stdout.write(f"[dry run] {business.owner.email}: {subject}")
            else:
                send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [business.owner.email])
            sent += 1
        self.stdout.write(self.style.SUCCESS(f"{sent} subscription reminder(s) {'found' if options['dry_run'] else 'sent'}."))
