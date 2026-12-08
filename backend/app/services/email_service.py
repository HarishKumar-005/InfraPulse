"""Standard SMTP email delivery service for project administrator invitations."""
from __future__ import annotations

import logging
import smtplib
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Literal

from app.core.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailDeliveryResult:
    """Verified outcome of an invitation email delivery attempt."""

    status: Literal["SENT", "FAILED", "NOT_CONFIGURED"]
    error: str | None = None


class EmailService:
    """Standard SMTP client (no third-party paid email SDK dependencies)."""

    def send_project_admin_invitation(
        self,
        *,
        settings: Settings,
        recipient_email: str,
        project_name: str,
        invitation_url: str,
        expires_at: datetime,
        inviter_email: str | None,
    ) -> EmailDeliveryResult:
        """Attempt SMTP delivery and return verified SENT, NOT_CONFIGURED, or FAILED."""
        if (
            not settings.SMTP_ENABLED
            or not settings.SMTP_HOST.strip()
            or not settings.SMTP_FROM_EMAIL.strip()
        ):
            return EmailDeliveryResult(
                status="NOT_CONFIGURED",
                error=(
                    "SMTP delivery is not configured on this installation. "
                    "Share the one-time fallback link securely."
                ),
            )

        expires_utc = expires_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
        inviter_line = f"Invited by: {inviter_email}\n" if inviter_email else ""

        msg = EmailMessage()
        msg["Subject"] = f"InfraPulse Invitation: Project Administrator for {project_name}"
        msg["From"] = settings.SMTP_FROM_EMAIL.strip()
        msg["To"] = recipient_email
        msg.set_content(
            f"You have been invited to serve as Project Administrator on InfraPulse.\n\n"
            f"Project: {project_name}\n"
            f"Role: PROJECT_ADMINISTRATOR\n"
            f"{inviter_line}"
            f"Expires: {expires_utc}\n\n"
            f"Open your single-use invitation link below to accept or create your account:\n"
            f"{invitation_url}\n\n"
            f"If you were not expecting this invitation, ignore this message.\n"
        )

        try:
            if settings.SMTP_USE_SSL:
                with smtplib.SMTP_SSL(
                    settings.SMTP_HOST.strip(),
                    settings.SMTP_PORT,
                    timeout=settings.SMTP_TIMEOUT_SECONDS,
                ) as server:
                    self._authenticate_and_send(server, settings=settings, msg=msg)
            else:
                with smtplib.SMTP(
                    settings.SMTP_HOST.strip(),
                    settings.SMTP_PORT,
                    timeout=settings.SMTP_TIMEOUT_SECONDS,
                ) as server:
                    if settings.SMTP_USE_TLS:
                        server.ehlo()
                        server.starttls()
                        server.ehlo()
                    self._authenticate_and_send(server, settings=settings, msg=msg)
        except Exception as exc:
            logger.warning(
                "SMTP invitation delivery failed for project=%s (%s)",
                project_name,
                type(exc).__name__,
            )
            return EmailDeliveryResult(
                status="FAILED",
                error="SMTP email delivery failed. Share the one-time fallback link securely.",
            )

        logger.info("SMTP invitation delivered for project=%s", project_name)
        return EmailDeliveryResult(status="SENT", error=None)

    @staticmethod
    def _authenticate_and_send(
        server: smtplib.SMTP,
        *,
        settings: Settings,
        msg: EmailMessage,
    ) -> None:
        if settings.SMTP_USERNAME.strip():
            server.login(settings.SMTP_USERNAME.strip(), settings.SMTP_PASSWORD)
        refused = server.send_message(msg)
        if refused:
            raise smtplib.SMTPRecipientsRefused(refused)
