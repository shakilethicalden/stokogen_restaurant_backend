"""Require a password change from every account that still uses the old shared password 12345678.

Run once after deploying (it is safe to run again):

    python manage.py flag_default_passwords --dry-run
    python manage.py flag_default_passwords

Login also flags these accounts, so this command only does it ahead of time and reports how many there are.
"""
from django.core.management.base import BaseCommand

from users_auth.account_emails import LEGACY_DEFAULT_PASSWORD
from users_auth.models import User


class Command(BaseCommand):
    help = "Set must_change_password for users whose password is still the old default."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="List the accounts without changing them.")

    def handle(self, *args, **options):
        found = 0
        for user in User.objects.filter(must_change_password=False).exclude(password="").order_by("email").iterator():
            # Checking a hash is slow on purpose; this runs once over all accounts.
            if not user.has_usable_password() or not user.check_password(LEGACY_DEFAULT_PASSWORD):
                continue
            found += 1
            if options["dry_run"]:
                self.stdout.write(f"[dry run] {user.email} ({user.role})")
            else:
                User.objects.filter(pk=user.pk).update(must_change_password=True)
                self.stdout.write(f"Flagged {user.email} ({user.role})")
        verb = "found" if options["dry_run"] else "flagged"
        self.stdout.write(self.style.SUCCESS(f"{found} account(s) using the old default password {verb}."))
