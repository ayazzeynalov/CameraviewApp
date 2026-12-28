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
    if not address.startswith(("https://", "http://")):
        logger.warning("NOTIFY_URL is not a web address, nothing is sent")
        return False
    request = Request(address, data=message.encode(), headers={"Title": title}, method="POST")
    try:
        # The address comes from the configuration, and its scheme was just checked.
        with urlopen(request, timeout=5):  # nosec B310
            return True
    except (OSError, ValueError) as exc:
        # The address can contain a secret, so it is not logged.
        logger.warning("Notification not sent: %s", type(exc).__name__)
        return False
