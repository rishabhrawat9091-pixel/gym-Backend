"""APScheduler background jobs for reminders and maintenance."""

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.core.logging import get_logger
from app.db.session import async_session_factory
from app.services.reminder_service import ReminderService

logger = get_logger(__name__)
scheduler = AsyncIOScheduler()


async def run_expiry_reminder_job() -> None:
    """Periodic job to generate subscription expiry reminders."""
    async with async_session_factory() as session:
        created = await ReminderService(session).generate_expiry_reminders(days_ahead=3)
        logger.info(
            "Expiry reminder job completed",
            extra={"extra_data": {"created_count": created}},
        )


def start_scheduler() -> None:
    """Register jobs and start APScheduler if not already running."""
    if not scheduler.running:
        scheduler.add_job(
            run_expiry_reminder_job,
            trigger="interval",
            hours=12,
            id="subscription_expiry_reminders",
            replace_existing=True,
        )
        scheduler.start()


def stop_scheduler() -> None:
    """Shutdown APScheduler gracefully."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
