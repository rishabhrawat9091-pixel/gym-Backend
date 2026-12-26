"""Swappable notification delivery interface (in-app first, push/email behind interface)."""

from abc import ABC, abstractmethod
import uuid

from app.core.logging import get_logger
from app.models.reminder import ReminderChannel

logger = get_logger(__name__)


class NotificationSender(ABC):
    """Abstract notification delivery channel."""

    @abstractmethod
    async def send(self, member_id: uuid.UUID, title: str, body: str) -> None:
        raise NotImplementedError


class InAppNotificationSender(NotificationSender):
    """In-app reminder delivery (persisted in reminders table)."""

    async def send(self, member_id: uuid.UUID, title: str, body: str) -> None:
        logger.info("In-app reminder queued", extra={"extra_data": {"member_id": str(member_id)}})


class PushNotificationSender(NotificationSender):
    """Stubbed push notification adapter behind NotificationSender interface."""

    async def send(self, member_id: uuid.UUID, title: str, body: str) -> None:
        logger.info("Push reminder dispatched (stub)", extra={"extra_data": {"member_id": str(member_id)}})


class EmailNotificationSender(NotificationSender):
    """Stubbed email notification adapter behind NotificationSender interface."""

    async def send(self, member_id: uuid.UUID, title: str, body: str) -> None:
        logger.info("Email reminder dispatched (stub)", extra={"extra_data": {"member_id": str(member_id)}})


def get_notification_sender(channel: ReminderChannel) -> NotificationSender:
    """Resolve notification adapter for the requested channel."""
    if channel == ReminderChannel.PUSH:
        return PushNotificationSender()
    if channel == ReminderChannel.EMAIL:
        return EmailNotificationSender()
    return InAppNotificationSender()
