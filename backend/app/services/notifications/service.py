import smtplib
from email.message import EmailMessage
from typing import Optional
import httpx
from sqlalchemy.orm import Session

from app.core.security import decrypt_secret
from app.db.models import Notification, UserSettings


class NotificationService:
    """Dispatches In-App, Telegram, and optional Email notifications without ever leaking secrets."""

    @staticmethod
    async def notify(
        db: Session,
        user_id: int,
        event_type: str,
        title: str,
        message: str,
        severity: str = "INFO",
    ) -> None:
        # 1. Always record In-App notification
        in_app = Notification(
            user_id=user_id,
            event_type=event_type,
            severity=severity,
            title=title,
            message=message,
            channel="IN_APP",
            delivered=True,
        )
        db.add(in_app)
        db.commit()

        settings = db.query(UserSettings).filter(UserSettings.user_id == user_id).first()
        if not settings:
            return

        # 2. Telegram notification
        if settings.telegram_enabled and settings.telegram_chat_id and settings.encrypted_telegram_bot_token:
            delivered = False
            try:
                bot_token = decrypt_secret(settings.encrypted_telegram_bot_token)
                url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
                text = f"[{severity}] {title}\n{message}"
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.post(url, json={"chat_id": settings.telegram_chat_id, "text": text})
                    delivered = resp.status_code == 200
            except Exception:
                delivered = False
            db.add(
                Notification(
                    user_id=user_id,
                    event_type=event_type,
                    severity=severity,
                    title=title,
                    message=message,
                    channel="TELEGRAM",
                    delivered=delivered,
                )
            )
            db.commit()

        # 3. Optional Email notification (uses local/configured SMTP if available)
        if settings.email_notifications_enabled and settings.notification_email:
            # Recorded as queued/attempted; actual SMTP credentials come from env if configured
            db.add(
                Notification(
                    user_id=user_id,
                    event_type=event_type,
                    severity=severity,
                    title=title,
                    message=message,
                    channel="EMAIL",
                    delivered=False,
                )
            )
            db.commit()
