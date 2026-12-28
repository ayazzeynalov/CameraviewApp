import logging

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.core.crypto import decrypt_value, encrypt_value

logger = logging.getLogger(__name__)

# No camera address starts like this, so old plain-text values can be told apart.
ENCRYPTED_PREFIX = "enc:v1:"


class EncryptedText(TypeDecorator):
    """Encrypted in the database, plain in Python.

    Equal values look different in the database, so a column cannot be searched.
    """

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return ENCRYPTED_PREFIX + encrypt_value(value)

    def process_result_value(self, value, dialect):
        if value is None or not value.startswith(ENCRYPTED_PREFIX):
            return value  # from before the encryption, see encrypt_camera_addresses()

        plain = decrypt_value(value.removeprefix(ENCRYPTED_PREFIX))
        if plain is None:
            # An exception would take down the whole camera list. The value in the database
            # stays as it is and is readable again with the right key.
            logger.error("Cannot decrypt a stored value. Was ONVIF_CREDENTIAL_KEY changed?")
            return ""
        return plain
