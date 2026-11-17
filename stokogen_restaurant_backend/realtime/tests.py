from unittest import mock

from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.db import transaction
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient

from branches.models import BranchModel
from menu_management.models import MenuCategory, MenuItem, MenuItemVariant
from realtime import events
from staff_management.models import StaffModel
from stokogen_restaurant_backend.asgi import application
from users_auth.models import BusinessModel, User
from users_auth.serializers import get_tokens_for_user


# Tests never use a real Redis, whatever REDIS_URL the environment has.
IN_MEMORY = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}


@override_settings(CHANNEL_LAYERS=IN_MEMORY)
class UpdatesSocketTests(TransactionTestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner", email="owner@example.com", role=User.Role.BUSINESS_ADMIN)
        self.other_owner = User.objects.create_user(username="other", email="other@example.com", role=User.Role.BUSINESS_ADMIN)
        self.super_admin = User.objects.create_user(username="super", email="super@example.com", role=User.Role.SUPER_ADMIN)
        self.cashier = User.objects.create_user(username="cashier", email="cashier@example.com", role=User.Role.CASHIER)
        self.waiter = User.objects.create_user(username="waiter", email="waiter@example.com", role=User.Role.WAITER)
        business = BusinessModel.objects.create(owner=self.owner, name="Restaurant")
        other_business = BusinessModel.objects.create(owner=self.other_owner, name="Other")
        self.branch = BranchModel.objects.create(name="Main", business=business)
        self.second_branch = BranchModel.objects.create(name="Second", business=business)
        self.other_branch = BranchModel.objects.create(name="Other", business=other_business)
        StaffModel.objects.create(user=self.cashier, business=business, branch=self.branch, full_name="Cashier",
                                  email=self.cashier.email, join_date="2026-10-01", role="CASHIER")
        StaffModel.objects.create(user=self.waiter, business=business, branch=self.branch, full_name="Waiter",
                                  email=self.waiter.email, join_date="2026-10-01", role="WAITER")
        category = MenuCategory.objects.create(branch=self.branch, name="Main")
        self.item = MenuItem.objects.create(category=category, name="Burger", sku="B-1", preparation_time=10)
        self.variant = MenuItemVariant.objects.create(food_item=self.item, name="Regular", sku="B-R", base_price="100.00", is_default=True)

    async def connect(self, user, query=""):
        # Issuing a token records it in the database, so it runs outside the event loop.
        token = (await sync_to_async(get_tokens_for_user)(user))["access"] if user else ""
        communicator = WebsocketCommunicator(application, f"/ws/updates/?token={token}{query}")
        connected, code = await communicator.connect()
        return communicator, connected, code

    async def test_authentication_and_branch_access(self):
        _, connected, code = await self.connect(None)
        self.assertEqual((connected, code), (False, 4401))
        bad = WebsocketCommunicator(application, "/ws/updates/?token=not-a-token")
        self.assertEqual(await bad.connect(), (False, 4401))

        owner, connected, _ = await self.connect(self.owner)
        self.assertTrue(connected)
        hello = await owner.receive_json_from()
        self.assertEqual((hello["type"], set(hello["branch_ids"])), ("connected", {str(self.branch.pk), str(self.second_branch.pk)}))
        await owner.disconnect()

        _, connected, code = await self.connect(self.cashier, f"&branch_id={self.second_branch.pk}")
        self.assertEqual((connected, code), (False, 4403), "Staff only receive their own branch.")
        _, connected, code = await self.connect(self.waiter)
        self.assertEqual((connected, code), (False, 4403), "Waiters have no access to live updates.")
        _, connected, code = await self.connect(self.super_admin)
        self.assertEqual((connected, code), (False, 4403), "Super admins must choose a branch.")
        admin, connected, _ = await self.connect(self.super_admin, f"&branch_id={self.other_branch.pk}")
        self.assertTrue(connected)
        await admin.disconnect()

        self.cashier.must_change_password = True
        await sync_to_async(self.cashier.save)()
        _, connected, code = await self.connect(self.cashier)
        self.assertEqual((connected, code), (False, 4401))

    async def test_order_events_reach_the_branch_only(self):
        cashier, _, _ = await self.connect(self.cashier)
        other, _, _ = await self.connect(self.other_owner)
        await cashier.receive_json_from()
        await other.receive_json_from()

        client = APIClient()
        client.force_authenticate(self.owner)
        payload = {"branch_id": str(self.branch.pk), "order_type": "TAKEAWAY",
                   "items": [{"menu_item_id": str(self.item.pk), "variant_id": str(self.variant.pk), "quantity": 1}]}
        created = await sync_to_async(client.post)("/api/orders/", payload, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        order_id = created.data["data"]["id"]

        event = await cashier.receive_json_from()
        self.assertEqual((event["type"], event["id"], event["payment_status"]), ("order.created", order_id, "UNPAID"))
        self.assertEqual(event["branch_id"], str(self.branch.pk))
        kitchen = await cashier.receive_json_from()
        self.assertEqual((kitchen["type"], kitchen["order_type"], kitchen["table_numbers"]), ("kitchen_ticket.created", "TAKEAWAY", []))
        self.assertTrue(await cashier.receive_nothing(), "Several saves in one request are sent as one event per record.")

        paid = await sync_to_async(client.post)("/api/payments/", {"order_id": order_id, "amount": "100.00", "payment_method": "CASH"}, format="json")
        self.assertEqual(paid.status_code, 201, paid.data)
        event = await cashier.receive_json_from()
        self.assertEqual((event["type"], event["payment_status"]), ("order.updated", "PAID"))

        self.assertTrue(await other.receive_nothing())
        await cashier.send_json_to({"type": "ping"})
        self.assertEqual(await cashier.receive_json_from(), {"type": "pong"})
        await cashier.disconnect()
        await other.disconnect()


@override_settings(CHANNEL_LAYERS=IN_MEMORY)
class PublishTests(TestCase):
    def test_events_wait_for_commit_and_are_merged(self):
        with mock.patch.object(events, "_send") as send:
            with self.captureOnCommitCallbacks(execute=True):
                events.publish("order.created", "b1", "o1", payment_status="UNPAID")
                events.publish("order.updated", "b1", "o1", payment_status="PAID")
                events.publish("order.updated", "b1", "o2", payment_status="UNPAID")
                send.assert_not_called()
            sent = send.call_args.args[0]
        self.assertEqual([(e["type"], e["id"], e["payment_status"]) for e in sent],
                         [("order.created", "o1", "PAID"), ("order.updated", "o2", "UNPAID")])

    def test_rolled_back_events_are_not_sent(self):
        with mock.patch.object(events, "_send") as send:
            with self.captureOnCommitCallbacks(execute=True):
                with self.assertRaises(RuntimeError), transaction.atomic():
                    events.publish("order.updated", "b1", "lost")
                    raise RuntimeError
                events.publish("order.updated", "b1", "kept")
        self.assertEqual([event["id"] for event in send.call_args.args[0]], ["kept"])
