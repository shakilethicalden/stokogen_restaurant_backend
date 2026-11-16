"""Email business owners before and when their subscription ends.

Run it every hour from cron. Each business gets its email at SUBSCRIPTION_REMINDER_HOUR (default 9:00)
in its own time zone, and at most once per local day:

    0 * * * *  cd /path/to/project && python manage.py send_subscription_reminders
"""
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from billing.platform import platform_settings
from core.utils.mail import login_button, send_branded_email
from core.utils.timezones import business_tz
from users_auth.models import BusinessModel


def trial_reminder_message(business, days_left, end, plan):
    if days_left > 0:
        return (
            f"Your free trial ends in {days_left} day{'s' if days_left != 1 else ''}",
            f"The free {plan} trial for {business.name} ends on {end:%Y-%m-%d %H:%M}. Choose a plan to keep full access.",
        )
    return (
        "Your free trial ends today",
        f"The free {plan} trial for {business.name} ends today at {end:%H:%M}. After that your data stays safe but "
        "becomes read-only until you subscribe.",
    )


def reminder_message(business, days_left):
    end = timezone.localtime(business.subscription.end_date, business_tz(business))
    plan = business.subscription.plan.name
    if business.subscription.is_trial:
        return trial_reminder_message(business, days_left, end, plan)
    if days_left > 0:
        return (
            f"Your {plan} subscription ends in {days_left} day{'s' if days_left != 1 else ''}",
            f"The {plan} subscription for {business.name} ends on {end:%Y-%m-%d %H:%M}. Renew it to keep full access.",
        )
    if days_left == 0:
        return (
            f"Your {plan} subscription ends today",
            f"The {plan} subscription for {business.name} ends today at {end:%H:%M}. "
            f"You keep full access for {platform_settings().grace_days} more days; after that your data becomes read-only "
            "until you renew.",
        )
    return (
        "Your subscription has expired",
        f"The grace period for {business.name} has ended. Your data is now read-only. Renew the subscription to "
        "create orders and make changes again.",
    )


def reminder_email_content(business, days_left):
    """The HTML layout for a reminder: colour, label, key facts and the call to action."""
    subscription = business.subscription
    end = timezone.localtime(subscription.end_date, business_tz(business))
    trial = subscription.is_trial
    expired = days_left < 0
    if expired:
        heading, tone = "Your data is now read-only", "danger"
    elif days_left == 0:
        heading, tone = ("Your free trial ends today" if trial else "Your subscription ends today"), "danger"
    else:
        heading = f"{days_left} day{'s' if days_left != 1 else ''} left on your {'free trial' if trial else 'subscription'}"
        tone = "warning"
    details = [
        {"label": "Business", "value": business.name},
        {"label": "Plan", "value": f"{subscription.plan.name}{' (free trial)' if trial else ''}"},
    ]
    if expired:
        grace_end = end + timedelta(days=platform_settings().grace_days)
        details.append({"label": "Read-only since", "value": f"{grace_end:%d %b %Y, %I:%M %p}", "highlight": True})
    else:
        details.append({"label": "Ends", "value": f"{end:%d %b %Y, %I:%M %p}", "highlight": True})
    if days_left == 0 and not trial:
        details.append({"label": "Full access until", "value": f"{end + timedelta(days=platform_settings().grace_days):%d %b %Y}"})
    return {
        "tone": tone,
        "eyebrow": "Free trial" if trial else "Subscription",
        "heading": heading,
        "details": details,
        "button": login_button("Choose a plan" if trial else "Renew subscription"),
        "note": "Your data is never deleted. Without an active plan it only becomes read-only until you subscribe.",
    }


class Command(BaseCommand):
    help = "Email business owners whose subscription ends soon, ends today, or whose grace period just ended."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="List the emails without sending them.")
        parser.add_argument("--any-hour", action="store_true",
                            help="Do not wait for the reminder hour in each business's time zone (for a manual run).")

    def handle(self, *args, **options):
        send_on = set(platform_settings().reminder_days) | {0, -platform_settings().grace_days}
        # Trials have no grace period, so there is no "grace ended" email.
        trial_send_on = set(platform_settings().reminder_days) | {0}
        now = timezone.now()
        businesses = BusinessModel.objects.select_related("owner", "subscription__plan").filter(
            is_active=True, subscription__is_active=True, subscription__end_date__isnull=False, owner__isnull=False,
        )
        sent = 0
        for business in businesses:
            tz = business_tz(business)
            local_now = timezone.localtime(now, tz)
            if not options["any_hour"] and local_now.hour != settings.SUBSCRIPTION_REMINDER_HOUR:
                continue
            today = local_now.date()
            if business.reminder_sent_on == today:
                continue
            days_left = (timezone.localtime(business.subscription.end_date, tz).date() - today).days
            days = trial_send_on if business.subscription.is_trial else send_on
            if days_left not in days or not business.owner.email:
                continue
            subject, message = reminder_message(business, days_left)
            if options["dry_run"]:
                self.stdout.write(f"[dry run] {business.owner.email}: {subject}")
            else:
                send_branded_email(subject, message, [business.owner.email], paragraphs=[message],
                                   preheader=message, **reminder_email_content(business, days_left))
                BusinessModel.objects.filter(pk=business.pk).update(reminder_sent_on=today)
            sent += 1
        self.stdout.write(self.style.SUCCESS(f"{sent} subscription reminder(s) {'found' if options['dry_run'] else 'sent'}."))
