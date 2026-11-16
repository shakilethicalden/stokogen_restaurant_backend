"""Send email off the request thread so API responses don't wait for the SMTP server."""
import logging
import threading

from django.conf import settings
from django.db import connections

logger = logging.getLogger(__name__)

LOCMEM_BACKEND = "django.core.mail.backends.locmem.EmailBackend"


def _run(func, args, kwargs):
    try:
        func(*args, **kwargs)
    except Exception:
        logger.exception("Background email task %s failed", getattr(func, "__name__", func))
    finally:
        # The thread gets its own DB connections; close them so they don't leak.
        connections.close_all()


def send_in_background(func, *args, **kwargs):
    """Run an email-sending function in a background thread and return immediately.

    Runs inline when EMAIL_ASYNC is off, or with the locmem backend (tests), so
    mail.outbox is filled before the response is checked. Failures are logged, not raised.
    Call it from transaction.on_commit when the email reads rows written in the transaction.
    """
    if not settings.EMAIL_ASYNC or settings.EMAIL_BACKEND == LOCMEM_BACKEND:
        try:
            func(*args, **kwargs)
        except Exception:
            logger.exception("Email task %s failed", getattr(func, "__name__", func))
        return
    # Not a daemon thread: a graceful worker shutdown waits for the send (bounded by EMAIL_TIMEOUT).
    threading.Thread(target=_run, args=(func, args, kwargs), name="email-sender").start()
