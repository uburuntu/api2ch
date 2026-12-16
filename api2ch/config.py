from pathlib import Path

API_BASE = "https://2ch.su"
DEFAULT_TIMEOUT = 30.0
VERSION = "2.0.0"
USER_AGENT = f"api2ch/{VERSION} (+https://github.com/uburuntu/api2ch)"

# Compatibility conveniences. Validation no longer relies on frozen board or
# mirror lists.
api_mirrors = ("https://2ch.su", "https://2ch.hk", "https://2ch.org", "https://beta.2ch.hk")
hostname_mirrors = tuple(origin.removeprefix("https://") for origin in api_mirrors)
downloads_dir = Path("downloads_2ch")
