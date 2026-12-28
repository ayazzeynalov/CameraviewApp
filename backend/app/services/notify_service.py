"""Short messages to a phone, for example through ntfy (https://ntfy.sh)."""

import logging
from urllib.request import Request, urlopen

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def notify(title: str, message: str) -> bool:
    """Send a message to NOTIFY_URL. Pictures stay at home, only this text leaves."""
    address = get_settings().notify_url
    if not address:
        return False
    try:
        with urlopen(
            Request(address, data=message.encode(), headers={"Title": title}, method="POST"),
            timeout=5,
        ):
            return True
    except (OSError, ValueError) as exc:
        # The address can contain a secret, so it is not logged.
        logger.warning("Notification not sent: %s", type(exc).__name__)
        return False
