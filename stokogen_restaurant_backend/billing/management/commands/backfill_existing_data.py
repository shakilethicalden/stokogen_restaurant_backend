"""Fill in data for rows that existed before billing, public invoice links and dialling codes. Safe to run again.

    python manage.py migrate
    python manage.py backfill_existing_data
"""
from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import transaction

from billing.backfill import backfill_paid_invoices, default_phone_country_codes, give_orders_share_tokens


class Command(BaseCommand):
    help = "Paid invoices for old subscriptions, share tokens for old orders, dialling codes for old businesses."

    def handle(self, *args, **options):
        with transaction.atomic():
            invoices = backfill_paid_invoices(apps)
            tokens = give_orders_share_tokens(apps)
            codes = default_phone_country_codes(apps)
        self.stdout.write(self.style.SUCCESS(
            f"{invoices} paid invoice(s) for old subscriptions, {tokens} order share token(s), "
            f"{codes} business dialling code(s)."
        ))
