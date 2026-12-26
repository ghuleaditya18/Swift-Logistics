from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any, Awaitable, Callable, Literal, Protocol
import uuid

from app.core.config import settings


logger = logging.getLogger("swift_logistics.notifications.provider")

DeliveryStatus = Literal["sent", "temporary_failure", "permanent_failure"]


@dataclass(slots=True)
class NotificationDeliveryOutcome:
    status: DeliveryStatus
    provider_name: str
    message_id: str | None = None
    error: str | None = None


@dataclass(slots=True)
class RecordedFakeDelivery:
    channel: str
    recipient: str
    subject: str | None
    body: str
    outcome: NotificationDeliveryOutcome
    metadata: dict[str, Any] = field(default_factory=dict)


class NotificationProvider(Protocol):
    name: str

    async def send(
        self,
        *,
        channel: str,
        recipient: str,
        subject: str | None,
        body: str,
        metadata: dict[str, Any] | None = None,
    ) -> NotificationDeliveryOutcome: ...


OutcomeResolver = Callable[
    [str, str, str | None, str, dict[str, Any] | None],
    NotificationDeliveryOutcome | Awaitable[NotificationDeliveryOutcome],
]


class FakeNotificationProvider:
    """Development/test notification provider that never sends real emails or SMS."""

    name = "fake"

    def __init__(
        self,
        *,
        default_status: DeliveryStatus = "sent",
        default_error: str | None = None,
        scripted_outcomes: list[DeliveryStatus | NotificationDeliveryOutcome]
        | None = None,
        outcome_resolver: OutcomeResolver | None = None,
    ) -> None:
        self.default_status = default_status
        self.default_error = default_error
        self._scripted = list(scripted_outcomes or [])
        self._resolver = outcome_resolver
        self.deliveries: list[RecordedFakeDelivery] = []

    async def send(
        self,
        *,
        channel: str,
        recipient: str,
        subject: str | None,
        body: str,
        metadata: dict[str, Any] | None = None,
    ) -> NotificationDeliveryOutcome:
        if self._resolver is not None:
            resolved = self._resolver(channel, recipient, subject, body, metadata)
            if hasattr(resolved, "__await__"):
                outcome = await resolved
            else:
                outcome = resolved
        elif self._scripted:
            step = self._scripted.pop(0)
            if isinstance(step, NotificationDeliveryOutcome):
                outcome = step
            else:
                outcome = self._build_outcome(step)
        else:
            outcome = self._build_outcome(
                self.default_status,
                error=self.default_error,
            )

        self.deliveries.append(
            RecordedFakeDelivery(
                channel=channel,
                recipient=recipient,
                subject=subject,
                body=body,
                outcome=outcome,
                metadata=dict(metadata or {}),
            )
        )

        logger.info(
            "fake_notification_delivery channel=%s recipient=%s "
            "status=%s message_id=%s error=%s",
            channel,
            recipient,
            outcome.status,
            outcome.message_id,
            outcome.error,
        )
        return outcome

    def _build_outcome(
        self,
        status: DeliveryStatus,
        *,
        error: str | None = None,
    ) -> NotificationDeliveryOutcome:
        if status == "sent":
            return NotificationDeliveryOutcome(
                status="sent",
                provider_name=self.name,
                message_id=f"fake-{uuid.uuid4().hex[:12]}",
            )
        if status == "temporary_failure":
            return NotificationDeliveryOutcome(
                status="temporary_failure",
                provider_name=self.name,
                error=error or "Simulated temporary notification delivery failure.",
            )
        return NotificationDeliveryOutcome(
            status="permanent_failure",
            provider_name=self.name,
            error=error or "Simulated permanent notification delivery failure.",
        )


def get_notification_provider(
    provider_name: str | None = None,
) -> NotificationProvider:
    selected = (
        (provider_name or settings.NOTIFICATION_PROVIDER or "fake").strip().lower()
    )
    if selected == "fake":
        return FakeNotificationProvider()
    raise ValueError(f"Unsupported notification provider: {selected}")
