"""Messages for unexpected errors that are safe to show on screen.

The raw error (SQL text, table names, file paths) goes only to the server log, under a short
reference. The person sees a plain message with that reference, so support can find the log line.
Setup hints (how to create or migrate the database) are shown in demo mode only.
"""

import logging
import secrets

from src import app_mode

log = logging.getLogger("welfare.errors")


def reference() -> str:
    return secrets.token_hex(3).upper()


def database_error(problem: BaseException, context: str = "page") -> str:
    ref = reference()
    log.error("Database error on %s [ref %s]", context, ref, exc_info=problem)
    return (f"Something went wrong while reading or saving the records (reference {ref}). Please try again. "
            "If it keeps happening, tell the support team and quote the reference.")


def database_unavailable(problem: BaseException) -> str:
    ref = reference()
    log.error("Database unavailable [ref %s]", ref, exc_info=problem)
    if app_mode.is_demo():
        return (f"The database is not ready (reference {ref}). Create it with `python -m src.seed`, "
                "or apply pending changes with `python -m src.migrate --apply`, then reload this page.")
    return f"The service is temporarily unavailable (reference {ref}). Please try again later."
