import os
import certifi
from dotenv import load_dotenv

load_dotenv()

# Fix macOS Python SSL cert verification
os.environ.setdefault("SSL_CERT_FILE", certifi.where())

# Huckleberry credentials
HUCKLEBERRY_EMAIL = os.environ["HUCKLEBERRY_EMAIL"]
HUCKLEBERRY_PASSWORD = os.environ["HUCKLEBERRY_PASSWORD"]
CHILD_UID = os.environ.get("HUCKLEBERRY_CHILD_UID") or None
CHILD_NAME = os.environ.get("CHILD_NAME", "Baby")  # shown in the care guide title + body
TIMEZONE = os.environ.get("TIMEZONE", "America/Denver")  # default Mountain Time; any IANA tz name
