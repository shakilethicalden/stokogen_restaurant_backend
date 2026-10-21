"""ws/updates/: live order, kitchen and reservation changes for the branches the user can see."""
import uuid
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from branches.models import BranchModel
from realtime.events import branch_group
from users_auth.models import User

UNAUTHORIZED = 4401
FORBIDDEN = 4403


def branch_ids_for(user, branch_id=None):
    """Branches whose events the user may receive, optionally narrowed to one branch."""
    branches = BranchModel.objects.all()
    if user.role == User.Role.SUPER_ADMIN:
        # Super admins see every business, so they must pick a branch.
        branches = branches.filter(pk=branch_id) if branch_id else branches.none()
    elif user.role == User.Role.BUSINESS_ADMIN:
        branches = branches.filter(business__owner=user)
    else:
        staff = getattr(user, "staff_profile", None)
        if not staff or staff.status != "active" or not staff.branch_id:
            return []
        branches = branches.filter(pk=staff.branch_id)
    if branch_id:
        branches = branches.filter(pk=branch_id)
    return [str(pk) for pk in branches.values_list("pk", flat=True)]


class UpdatesConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close(code=UNAUTHORIZED)
            return
        query = parse_qs(self.scope.get("query_string", b"").decode())
        branch_id = (query.get("branch_id") or [None])[0]
        try:
            branch_id = str(uuid.UUID(branch_id)) if branch_id else None
        except ValueError:
            await self.close(code=FORBIDDEN)
            return
        self.branch_ids = await database_sync_to_async(branch_ids_for)(user, branch_id)
        if not self.branch_ids:
            await self.close(code=FORBIDDEN)
            return
        for pk in self.branch_ids:
            await self.channel_layer.group_add(branch_group(pk), self.channel_name)
        await self.accept()
        await self.send_json({"type": "connected", "branch_ids": self.branch_ids})

    async def disconnect(self, code):
        for pk in getattr(self, "branch_ids", []):
            await self.channel_layer.group_discard(branch_group(pk), self.channel_name)

    async def receive_json(self, content, **kwargs):
        if isinstance(content, dict) and content.get("type") == "ping":
            await self.send_json({"type": "pong"})

    async def broadcast(self, message):
        await self.send_json(message["event"])
