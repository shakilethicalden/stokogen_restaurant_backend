import importlib
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.apps import apps as django_apps
from django.core import mail
from django.core.management import call_command
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from billing.models import Announcement, AuditLog, Invoice, InvoicePayment
from billing.platform import platform_today
from branches.models import BranchModel
from staff_management.models import StaffModel
from users_auth.models import BusinessModel, CouponModel, PlanModel, SubscriptionModel, User
from users_auth.serializers import get_tokens_for_user


class BillingTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.trail = PlanModel.objects.create(name="Trail", price="0.00", plan_order_id=1)
        cls.starter = PlanModel.objects.create(name="Starter", price="999.00", plan_order_id=2)
        cls.business_plan = PlanModel.objects.create(name="Business", price="2499.00", plan_order_id=3)
        cls.yearly = PlanModel.objects.create(name="Business", billing_cycle="yearly", price="24000.00", plan_order_id=4)
        cls.super_admin = User.objects.create_user(username="super@example.com", email="super@example.com", role=User.Role.SUPER_ADMIN)
        cls.owner = User.objects.create_user(username="owner@example.com", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)

    def setUp(self):
        self.business = BusinessModel.objects.create(owner=self.owner, name="Spice Route", email="spice@example.com",
                                                     phone_number="9800000001", time_zone="Asia/Kolkata", currency="INR")
        self.branch = BranchModel.objects.create(name="Main", business=self.business)
        self.auth(self.super_admin)

    def auth(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {get_tokens_for_user(user)['access']}")

    def post(self, url, data=None):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(url, data or {}, format="json")

    def subscribe(self, plan=None, **extra):
        response = self.post(f"/api/businesses/{self.business.pk}/change-subscription/", {"plan_id": str((plan or self.starter).pk), **extra})
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        return response.data["data"]["invoice"]

    def pay(self, invoice_id, **data):
        return self.post(f"/api/admin/invoices/{invoice_id}/payments/", {"method": "UPI", **data})


class InvoicePaymentTests(BillingTestCase):
    def test_change_subscription_issues_an_unpaid_invoice_and_emails_it(self):
        invoice = self.subscribe()
        self.assertEqual((invoice["status"], invoice["total_amount"], invoice["balance_due"], invoice["currency"]),
                         ("UNPAID", "999.00", "999.00", "INR"))
        self.assertRegex(invoice["number"], r"^INV-\d{4}-00001$")
        self.assertEqual(invoice["due_date"], str(platform_today() + timedelta(days=7)))
        self.assertIn("Invoice INV-", mail.outbox[-1].subject)
        self.assertEqual(mail.outbox[-1].to, ["owner@example.com"])

    def test_change_subscription_with_payment_is_paid(self):
        invoice = self.subscribe(payment={"method": "BANK_TRANSFER", "reference": "NEFT123"})
        self.assertEqual((invoice["status"], invoice["amount_paid"], invoice["balance_due"]), ("PAID", "999.00", "0.00"))
        self.assertEqual(invoice["payments"][0]["reference"], "NEFT123")
        self.assertIn("Payment received", mail.outbox[-1].subject)

    def test_partial_payments_overpay_and_closed_invoices(self):
        invoice = self.subscribe()
        partial = self.pay(invoice["id"], amount="400.00", reference="UPI-1")
        self.assertEqual(partial.status_code, status.HTTP_201_CREATED, partial.data)
        self.assertEqual((partial.data["data"]["status"], partial.data["data"]["balance_due"]), ("PARTIALLY_PAID", "599.00"))
        self.assertIn("balance due", str(self.pay(invoice["id"], amount="600.00").data))
        rest = self.pay(invoice["id"])  # no amount: the whole balance
        self.assertEqual((rest.data["data"]["status"], rest.data["data"]["amount_paid"]), ("PAID", "999.00"))
        self.assertEqual(self.pay(invoice["id"], amount="1.00").status_code, status.HTTP_400_BAD_REQUEST)

    def test_refund_and_end_subscription(self):
        invoice = self.subscribe(payment={"method": "UPI"})
        self.assertIn("more than what was paid", str(self.post(f"/api/admin/invoices/{invoice['id']}/refunds/",
                                                                {"method": "UPI", "amount": "1000.00"}).data))
        future = (timezone.now() + timedelta(days=1)).isoformat()
        self.assertIn("paid_at", self.post(f"/api/admin/invoices/{invoice['id']}/refunds/", {"method": "UPI", "paid_at": future}).data)
        refund = self.post(f"/api/admin/invoices/{invoice['id']}/refunds/", {"method": "UPI", "amount": "999.00", "end_subscription": True,
                                                                              "paid_at": "2026-11-01T10:00:00Z"})
        self.assertEqual(refund.status_code, status.HTTP_201_CREATED, refund.data)
        self.assertEqual(InvoicePayment.objects.get(kind="REFUND").paid_at.isoformat(), "2026-11-01T10:00:00+00:00")
        self.assertEqual((refund.data["data"]["status"], refund.data["data"]["amount_refunded"]), ("REFUNDED", "999.00"))
        self.assertFalse(SubscriptionModel.objects.get(pk=invoice["subscription_id"]).is_active)
        self.auth(self.owner)
        self.assertEqual(self.client.get("/api/auth/me/").data["user"]["subscription"]["status"], "expired")

    def test_void_only_unpaid(self):
        invoice = self.subscribe()
        voided = self.post(f"/api/admin/invoices/{invoice['id']}/void/", {"reason": "Wrong plan"})
        self.assertEqual((voided.data["data"]["status"], voided.data["data"]["void_reason"]), ("VOID", "Wrong plan"))
        self.assertEqual(self.pay(invoice["id"]).status_code, status.HTTP_400_BAD_REQUEST)
        paid = self.subscribe(payment={"method": "CASH"})
        self.assertIn("Refund the payments instead", str(self.post(f"/api/admin/invoices/{paid['id']}/void/", {"reason": "x"}).data))

    def test_full_coupon_invoice_is_paid_at_once(self):
        coupon = CouponModel.objects.create(code="FREE100", discount_type="percentage", discount_value="100")
        invoice = self.subscribe(coupon_code=coupon.code)
        self.assertEqual((invoice["status"], invoice["total_amount"], invoice["discount_amount"]), ("PAID", "0.00", "999.00"))

    def test_registration_with_plan_creates_invoice(self):
        self.client.credentials()
        payload = {"email": "new@example.com", "business_name": "New Place", "contact_person": "A", "business_address": "Road",
                   "business_phone_number": "9800000009", "business_email": "newplace@example.com", "plan_id": str(self.starter.pk)}
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post("/api/auth/register/business-admin/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        invoice = Invoice.objects.get(business__name="New Place")
        self.assertEqual((invoice.status, invoice.total_amount), ("UNPAID", Decimal("999.00")))
        self.assertEqual(invoice.created_by, None)

    def test_invoice_lists_filters_print_and_permissions(self):
        unpaid = self.subscribe()
        Invoice.objects.filter(pk=unpaid["id"]).update(due_date=platform_today() - timedelta(days=2))
        overdue = self.client.get("/api/admin/invoices/?overdue=true").data
        self.assertEqual([row["id"] for row in overdue["data"]], [unpaid["id"]])
        self.assertTrue(overdue["data"][0]["is_overdue"])
        self.assertEqual(self.client.get("/api/admin/invoices/?status=PAID").data["count"], 0)
        self.assertEqual(self.client.get("/api/admin/invoices/?status=NOPE").status_code, status.HTTP_400_BAD_REQUEST)
        page = self.client.get(f"/api/admin/invoices/{unpaid['id']}/print/")
        self.assertEqual(page["Content-Type"], "text/html; charset=utf-8")
        self.assertIn(unpaid["number"], page.content.decode())
        self.pay(unpaid["id"])
        ledger = self.client.get("/api/admin/payments/?method=UPI").data
        self.assertEqual((ledger["count"], ledger["data"][0]["invoice_number"]), (1, unpaid["number"]))

        self.auth(self.owner)
        self.assertEqual(self.client.get("/api/admin/invoices/").status_code, status.HTTP_403_FORBIDDEN)
        mine = self.client.get("/api/billing/invoices/").data
        self.assertEqual(mine["count"], 1)
        self.assertEqual(self.client.get(f"/api/billing/invoices/{unpaid['id']}/print/").status_code, status.HTTP_200_OK)


class PlanRequestTests(BillingTestCase):
    def request_plan(self, plan=None, **extra):
        self.auth(self.owner)
        return self.post("/api/billing/plan-requests/", {"plan_id": str((plan or self.business_plan).pk), **extra})

    def test_request_pay_and_activate(self):
        response = self.request_plan()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        invoice = response.data["data"]
        self.assertEqual((invoice["kind"], invoice["status"], invoice["subscription_id"]), ("PLAN_REQUEST", "UNPAID", None))
        subjects = [m.subject for m in mail.outbox]
        self.assertTrue(any(s.startswith("Invoice INV-") for s in subjects))
        self.assertTrue(any(s.startswith("Plan request from Spice Route") for s in subjects))
        self.assertIn("open plan request", str(self.request_plan().data))

        self.auth(self.super_admin)
        paid = self.pay(invoice["id"], reference="UPI-778").data["data"]
        self.assertEqual(paid["status"], "PAID")
        self.assertIsNotNone(paid["subscription_id"])
        self.business.refresh_from_db()
        self.assertEqual((str(self.business.subscription_id), self.business.plan_id), (paid["subscription_id"], self.business_plan.pk))
        self.assertIn("Business plan is active", mail.outbox[-1].alternatives[0].content)

    def test_trail_plan_and_cancel(self):
        self.assertIn("plan_id", self.request_plan(self.trail).data)
        invoice = self.request_plan().data["data"]
        cancelled = self.post(f"/api/billing/invoices/{invoice['id']}/cancel/")
        self.assertEqual(cancelled.data["data"]["status"], "VOID")
        self.assertEqual(self.request_plan().status_code, status.HTTP_201_CREATED)
        self.auth(self.super_admin)
        subscription_invoice = self.subscribe()
        self.auth(self.owner)
        self.assertIn("Only plan requests", str(self.post(f"/api/billing/invoices/{subscription_invoice['id']}/cancel/").data))

    def test_expired_business_can_still_request_and_see_payment_info(self):
        self.subscribe(payment={"method": "UPI"})
        SubscriptionModel.objects.filter(user=self.owner).update(end_date=timezone.now() - timedelta(days=30))
        self.auth(self.owner)
        self.assertEqual(self.client.post("/api/tables/", {"branch_id": str(self.branch.pk), "table_number": "T1", "capacity": 2},
                                          format="json").status_code, status.HTTP_402_PAYMENT_REQUIRED)
        self.assertEqual(self.request_plan(self.starter).status_code, status.HTTP_201_CREATED)
        self.assertIn("currency", self.client.get("/api/billing/payment-info/").data["data"])

    def test_coupon_check_for_business_admin(self):
        CouponModel.objects.create(code="DIWALI20", discount_type="percentage", discount_value="20", usage_limit=100)
        self.auth(self.owner)
        url = "/api/billing/coupons/validate/"
        ok = self.post(url, {"code": "diwali20", "plan_id": str(self.business_plan.pk)})
        self.assertEqual(ok.status_code, status.HTTP_200_OK, ok.data)
        self.assertEqual((ok.data["data"]["discount_amount"], ok.data["data"]["final_price"]), ("499.80", "1999.20"))
        self.assertNotIn("used_count", ok.data["data"]["coupon"])
        self.assertIn("code", self.post(url, {"code": "NOPE", "plan_id": str(self.business_plan.pk)}).data)
        self.assertIn("plan_id", self.post(url, {"code": "DIWALI20", "plan_id": str(self.trail.pk)}).data)
        # Works while expired (so a business can check a code before renewing).
        self.auth(self.super_admin)
        self.subscribe(payment={"method": "UPI"})
        SubscriptionModel.objects.filter(user=self.owner).update(end_date=timezone.now() - timedelta(days=30))
        self.auth(self.owner)
        self.assertEqual(self.post(url, {"code": "DIWALI20", "plan_id": str(self.starter.pk)}).status_code, status.HTTP_200_OK)

    def test_staff_cannot_use_billing(self):
        staff = User.objects.create_user(username="cashier@example.com", email="cashier@example.com", role=User.Role.CASHIER)
        StaffModel.objects.create(user=staff, business=self.business, branch=self.branch, full_name="Cashier",
                                  email="cashier@example.com", join_date="2026-01-01", role="CASHIER")
        self.auth(staff)
        self.assertEqual(self.client.get("/api/billing/invoices/").status_code, status.HTTP_403_FORBIDDEN)


class RevenueAndOverviewTests(BillingTestCase):
    def test_revenue_dashboard(self):
        first = self.subscribe(self.yearly, payment={"method": "BANK_TRANSFER"})
        self.post(f"/api/admin/invoices/{first['id']}/refunds/", {"method": "BANK_TRANSFER", "amount": "1000.00"})
        other_owner = User.objects.create_user(username="o2@example.com", email="o2@example.com", role=User.Role.BUSINESS_ADMIN)
        other = BusinessModel.objects.create(owner=other_owner, name="Tandoor", email="t@example.com", phone_number="9800000002")
        unpaid = self.post(f"/api/businesses/{other.pk}/change-subscription/", {"plan_id": str(self.starter.pk)}).data["data"]["invoice"]
        Invoice.objects.filter(pk=unpaid["id"]).update(due_date=platform_today() - timedelta(days=1))

        data = self.client.get("/api/admin/revenue/").data["data"]
        self.assertEqual(data["currency"]["code"], "INR")
        self.assertEqual((data["income"]["gross"], data["income"]["refunds"], data["income"]["net"]), ("24000.00", "1000.00", "23000.00"))
        # Yearly 24000 counts 2000 a month; the unpaid Starter still counts (it is an active subscription).
        self.assertEqual((data["mrr"], data["arr"], data["paying_businesses"]), ("2999.00", "35988.00", 2))
        self.assertEqual((data["outstanding"]["amount"], data["outstanding"]["overdue_invoices"]), ("999.00", 1))
        self.assertEqual(data["by_method"][0], {"method": "BANK_TRANSFER", "method_display": "Bank transfer (NEFT/IMPS/RTGS)", "net": "23000.00"})
        self.assertEqual(data["monthly"][-1]["net"], "23000.00")
        self.assertEqual(len(data["monthly"]), 12)
        self.assertEqual(data["upcoming_renewals"]["count"], 1)  # the monthly Starter ends within 30 days

        csv = self.client.get("/api/admin/revenue/export/").content.decode()
        self.assertIn("Refund", csv)
        self.assertIn("-1000.00", csv)
        self.assertEqual(self.client.get("/api/admin/revenue/?date_from=2026-01-01").status_code, status.HTTP_400_BAD_REQUEST)

    def test_overview_trials_movements_and_upsell(self):
        self.post(f"/api/businesses/{self.business.pk}/grant-trial/", {"plan_id": str(self.starter.pk), "days": 7})
        self.subscribe(self.starter, payment={"method": "UPI"})
        self.subscribe(self.business_plan, payment={"method": "UPI"})
        data = self.client.get("/api/admin/overview/").data["data"]
        self.assertEqual(data["businesses"]["active_paid"], 1)
        self.assertEqual((data["trials"]["started"], data["trials"]["converted"], data["trials"]["conversion_rate"]), (1, 1, 100.0))
        self.assertEqual((data["movements"]["new"], data["movements"]["upgrades"], data["movements"]["expansion_mrr"]), (1, 1, "1500.00"))
        self.assertEqual(data["plan_distribution"][0]["plan_name"], "Business")
        self.assertEqual(len(data["signups"]["monthly"]), 12)

    def test_churn(self):
        invoice = self.subscribe(payment={"method": "UPI"})
        now = timezone.now()
        SubscriptionModel.objects.filter(pk=invoice["subscription_id"]).update(start_date=now - timedelta(days=60),
                                                                                 end_date=now - timedelta(days=10))
        today = platform_today()
        churn = self.client.get(f"/api/admin/overview/?date_from={today - timedelta(days=30)}&date_to={today}").data["data"]["churn"]
        self.assertEqual(churn, {"paying_at_start": 1, "churned": 1, "churned_mrr": "999.00", "churn_rate": 100.0})
        self.subscribe(payment={"method": "UPI"})  # paid again: no longer churned
        churn = self.client.get(f"/api/admin/overview/?date_from={today - timedelta(days=30)}&date_to={today}").data["data"]["churn"]
        self.assertEqual(churn["churned"], 0)

    def test_business_insights(self):
        self.subscribe(payment={"method": "UPI"})
        data = self.client.get(f"/api/admin/businesses/{self.business.pk}/insights/").data["data"]
        self.assertEqual((data["billing"]["total_paid"], data["subscription"]["status"], data["activity"]["branches"]),
                         ("999.00", "active", 1))
        self.assertEqual(data["recent_activity"][0]["action"], "PAYMENT_RECORDED")


class AccountControlTests(BillingTestCase):
    def test_suspend_reactivate_with_reason(self):
        self.subscribe(payment={"method": "UPI"})
        response = self.post(f"/api/admin/businesses/{self.business.pk}/suspend/", {"reason": "Payment dispute"})
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertIn("suspended", mail.outbox[-1].subject)
        self.auth(self.owner)
        me = self.client.get("/api/auth/me/").data["user"]["subscription"]
        self.assertEqual((me["status"], me["suspension_reason"]), ("suspended", "Payment dispute"))
        blocked = self.client.post("/api/tables/", {"branch_id": str(self.branch.pk), "table_number": "T1", "capacity": 2}, format="json")
        self.assertIn("Payment dispute", blocked.data["detail"])
        self.assertEqual(self.post("/api/billing/plan-requests/", {"plan_id": str(self.starter.pk)}).status_code,
                         status.HTTP_402_PAYMENT_REQUIRED)
        self.auth(self.super_admin)
        self.assertEqual(self.post(f"/api/admin/businesses/{self.business.pk}/reactivate/").status_code, status.HTTP_200_OK)
        self.business.refresh_from_db()
        self.assertEqual((self.business.is_active, self.business.suspension_reason), (True, ""))

    def test_extend_and_resend_login(self):
        self.post(f"/api/businesses/{self.business.pk}/grant-trial/", {"plan_id": str(self.starter.pk), "days": 7})
        end = self.business.__class__.objects.get(pk=self.business.pk).subscription.end_date
        extended = self.post(f"/api/admin/businesses/{self.business.pk}/extend/", {"days": 5, "reason": "Outage on 10 Nov"})
        self.assertEqual(extended.data["data"]["days_added"], 5)
        self.assertEqual(SubscriptionModel.objects.get(is_trial=True).end_date, end + timedelta(days=5))
        self.assertIn("5 extra days", mail.outbox[-1].subject)

        old_password = User.objects.get(pk=self.owner.pk).password
        resent = self.post(f"/api/admin/businesses/{self.business.pk}/resend-login/")
        self.assertEqual(resent.data["data"]["sent_to"], "owner@example.com")
        owner = User.objects.get(pk=self.owner.pk)
        self.assertNotEqual(owner.password, old_password)
        self.assertTrue(owner.must_change_password)
        self.assertEqual(mail.outbox[-1].subject, "Your Stokogen account")

    def test_super_admin_management(self):
        other = User.objects.create_user(username="s2@example.com", email="s2@example.com", role=User.Role.SUPER_ADMIN)
        self.assertEqual(self.client.get("/api/admin/super-admins/").data["count"], 2)
        self.assertIn("own account", str(self.post(f"/api/admin/super-admins/{self.super_admin.pk}/deactivate/").data))
        self.assertEqual(self.post(f"/api/admin/super-admins/{other.pk}/deactivate/").data["data"]["is_active"], False)
        self.assertEqual(self.client.post("/api/auth/login/", {"email": "s2@example.com", "password": "x"}, format="json").status_code,
                         status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.post(f"/api/admin/super-admins/{other.pk}/reactivate/").data["data"]["is_active"], True)


class PlatformTests(BillingTestCase):
    def test_settings_change_grace_and_trial_defaults(self):
        data = self.client.get("/api/admin/settings/").data["data"]
        self.assertEqual((data["effective"]["grace_days"], data["grace_days"], data["currency"]["code"]), (3, None, "INR"))
        response = self.client.patch("/api/admin/settings/", {"grace_days": 0, "trial_default_days": 10, "reminder_days": "5, 2",
                                                                "payment_instructions": "UPI: stokogen@upi"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual((response.data["data"]["effective"]["grace_days"], response.data["data"]["reminder_days"]), (0, "5,2"))
        trial = self.post(f"/api/businesses/{self.business.pk}/grant-trial/", {"plan_id": str(self.starter.pk)}).data["data"]["trial"]
        self.assertIn(round((timezone.datetime.fromisoformat(trial["end_date"].replace("Z", "+00:00")) - timezone.now()).total_seconds()
                            / 86400), (9, 10))
        self.assertIn("trial_default_days", self.client.patch("/api/admin/settings/", {"trial_default_days": 200}, format="json").data)
        self.assertIn("reminder_days", self.client.patch("/api/admin/settings/", {"reminder_days": "a,b"}, format="json").data)
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.SETTINGS_UPDATED).exists())
        self.auth(self.owner)
        self.assertEqual(self.client.get("/api/billing/payment-info/").data["data"]["payment_instructions"], "UPI: stokogen@upi")

    def test_announcements(self):
        other_owner = User.objects.create_user(username="o2@example.com", email="o2@example.com", role=User.Role.BUSINESS_ADMIN)
        other = BusinessModel.objects.create(owner=other_owner, name="Tandoor", email="t@example.com", phone_number="9800000002")
        everyone = self.post("/api/admin/announcements/", {"title": "Maintenance on Sunday", "message": "We will be down 2-3 AM.",
                                                            "level": "WARNING", "send_email": True})
        self.assertEqual(everyone.status_code, status.HTTP_201_CREATED, everyone.data)
        self.assertEqual(sorted(m.to[0] for m in mail.outbox if m.subject == "Maintenance on Sunday"),
                         ["o2@example.com", "owner@example.com"])
        self.assertIsNotNone(Announcement.objects.get(title="Maintenance on Sunday").emailed_at)
        self.assertIn("business_ids", self.post("/api/admin/announcements/", {"title": "x", "message": "y", "audience": "SELECTED"}).data)
        self.post("/api/admin/announcements/", {"title": "Only Tandoor", "message": "Hi", "audience": "SELECTED", "business_ids": [str(other.pk)]})
        self.post("/api/admin/announcements/", {"title": "Old", "message": "Gone", "starts_at": "2026-01-01T00:00:00Z",
                                                "ends_at": "2026-01-02T00:00:00Z"})
        self.auth(self.owner)
        self.assertEqual([a["title"] for a in self.client.get("/api/announcements/").data["data"]], ["Maintenance on Sunday"])
        self.auth(other_owner)
        self.assertEqual(sorted(a["title"] for a in self.client.get("/api/announcements/").data["data"]), ["Maintenance on Sunday", "Only Tandoor"])
        self.assertEqual(self.client.post("/api/admin/announcements/", {"title": "x", "message": "y"}, format="json").status_code,
                         status.HTTP_403_FORBIDDEN)

    def test_audit_log(self):
        self.client.post("/api/plans/", {"name": "Enterprise", "price": "9999.00", "plan_order_id": 9}, format="json")
        self.post(f"/api/businesses/{self.business.pk}/grant-trial/", {"plan_id": str(self.starter.pk), "days": 7})
        actions = [row["action"] for row in self.client.get("/api/admin/audit-logs/").data["data"]]
        self.assertEqual(actions, ["TRIAL_GRANTED", "PLAN_CREATED"])
        filtered = self.client.get(f"/api/admin/audit-logs/?action=TRIAL_GRANTED&business_id={self.business.pk}").data
        self.assertEqual((filtered["count"], filtered["data"][0]["actor_email"]), (1, "super@example.com"))
        self.assertIn({"code": "PAYMENT_RECORDED", "label": "Payment recorded"}, self.client.get("/api/admin/audit-logs/actions/").data["data"])
        self.assertEqual(self.client.get("/api/plans/").data["data"][0]["currency"]["code"], "INR")

    def test_invoice_reminders(self):
        invoice = self.subscribe()
        Invoice.objects.filter(pk=invoice["id"]).update(due_date=platform_today() - timedelta(days=3))
        out = StringIO()
        call_command("send_invoice_reminders", stdout=out)
        self.assertIn("1 invoice reminder(s) sent", out.getvalue())
        self.assertIn("overdue", mail.outbox[-1].subject)
        call_command("send_invoice_reminders", stdout=out)
        self.assertIn("0 invoice reminder(s) sent", out.getvalue())

    def test_backfill_marks_old_subscriptions_paid(self):
        SubscriptionModel.objects.create(user=self.owner, plan=self.starter, original_price="999.00", final_price="999.00",
                                         end_date=timezone.now() + timedelta(days=30))
        SubscriptionModel.objects.create(user=self.owner, plan=self.starter, is_trial=True, end_date=timezone.now())
        module = importlib.import_module("billing.migrations.0002_backfill_paid_invoices")
        module.backfill(django_apps, None)
        invoice = Invoice.objects.get()
        self.assertEqual((invoice.status, invoice.amount_paid, invoice.business_id), ("PAID", Decimal("999.00"), self.business.pk))
        self.assertEqual(InvoicePayment.objects.get().reference, "BACKFILL")
        module.backfill(django_apps, None)  # running again changes nothing
        self.assertEqual(Invoice.objects.count(), 1)
