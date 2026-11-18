"""Relabel businesses from one currency to another, e.g. every USD business to INR. Amounts are NOT converted.

Lists the businesses first and changes nothing without --apply:

    python manage.py set_business_currency --from USD --to INR
    python manage.py set_business_currency --from USD --to INR --exclude <business-id> --apply
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.utils.currencies import CURRENCIES
from users_auth.models import BusinessModel


class Command(BaseCommand):
    help = "Change the currency label of businesses (no amount conversion). Dry run unless --apply."

    def add_arguments(self, parser):
        parser.add_argument("--from", dest="source", default="USD", help="Current currency code (default USD).")
        parser.add_argument("--to", dest="target", default="INR", help="New currency code (default INR).")
        parser.add_argument("--exclude", nargs="*", default=[], metavar="BUSINESS_ID",
                            help="Business IDs to leave as they are (they really trade in the old currency).")
        parser.add_argument("--apply", action="store_true", help="Make the change. Without it, only list.")

    def handle(self, *args, source, target, exclude, apply, **options):
        source, target = source.upper(), target.upper()
        if target not in CURRENCIES:
            raise CommandError(f"Unknown currency code: {target}")
        businesses = BusinessModel.objects.filter(currency=source).exclude(pk__in=exclude).select_related("owner").order_by("name")
        rows = list(businesses)
        for business in rows:
            owner = business.owner.email if business.owner else "-"
            self.stdout.write(f"{business.pk}  {business.name}  ({owner}, {business.time_zone})")
        if exclude:
            self.stdout.write(f"Left out: {len(exclude)} business id(s).")
        if not apply:
            self.stdout.write(self.style.WARNING(
                f"Dry run: {len(rows)} business(es) would change from {source} to {target}. Add --apply to do it."))
            return
        with transaction.atomic():
            changed = BusinessModel.objects.filter(pk__in=[b.pk for b in rows], currency=source).update(currency=target)
        self.stdout.write(self.style.SUCCESS(f"{changed} business(es) changed from {source} to {target}. No amounts were converted."))
