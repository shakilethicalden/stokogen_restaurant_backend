"""Email business owners about unpaid invoices before, on and after the due date.

Run it once a day from cron. Which days is a platform setting (INVOICE_REMINDER_DAYS by default, e.g. 3,0,-3,-7):

    30 3 * * *  cd /path/to/project && python manage.py send_invoice_reminders
"""
from django.core.management.base import BaseCommand

from billing.emails import send_invoice_reminder
from billing.models import Invoice
from billing.platform import platform_settings, platform_today


class Command(BaseCommand):
    help = "Email owners whose invoices are due soon, due today or overdue (at most one email per invoice per day)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="List the emails without sending them.")

    def handle(self, *args, **options):
        today = platform_today()
        send_on = set(platform_settings().invoice_reminder_days)
        invoices = (Invoice.objects.filter(status__in=Invoice.OPEN_STATUSES, business__is_active=True)
                    .exclude(last_reminder_on=today).select_related("business__owner", "plan"))
        sent = 0
        for invoice in invoices:
            days_until_due = (invoice.due_date - today).days
            if days_until_due not in send_on:
                continue
            if options["dry_run"]:
                self.stdout.write(f"[dry run] {invoice.number} ({invoice.business.name}): {days_until_due} day(s) until due")
                sent += 1
                continue
            if send_invoice_reminder(invoice, days_until_due):
                Invoice.objects.filter(pk=invoice.pk).update(last_reminder_on=today)
                sent += 1
        self.stdout.write(self.style.SUCCESS(f"{sent} invoice reminder(s) {'found' if options['dry_run'] else 'sent'}."))
