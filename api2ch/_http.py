from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import urlsplit

import httpx
from pydantic import JsonValue


class Api2chError(Exception):
    """Base error for a request, with its URL and HTTP or application code."""

    def __init__(self, message: str, *, code: int | None = None, url: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = self.reason = message
        self.url = url


class Api2chTransportError(Api2chError):
    """HTTPX could not complete the request."""


class Api2chTimeoutError(Api2chTransportError):
    """A connect, pool, read or write timeout expired."""


class Api2chHTTPError(Api2chError):
    """Non-success HTTP status. code is the HTTP status code."""


class Api2chUpstreamError(Api2chError):
    """The API returned result=0. code is the upstream error code."""


class Api2chResponseError(Api2chError):
    """The response could not be consumed."""


class Api2chDecodeError(Api2chResponseError):
    """The server returned malformed JSON."""


class Api2chValidationError(Api2chResponseError):
    """The JSON shape is invalid. __cause__ holds the Pydantic error."""


class Api2chDownloadError(Api2chResponseError):
    """A media download exceeded its limit or had an unsafe redirect."""


def origin(value: str) -> str:
    try:
        url = httpx.URL(value)
    except httpx.InvalidURL as error:
        raise ValueError("invalid base_url") from error
    if (
        url.scheme not in {"http", "https"}
        or not url.host
        or any(char.isspace() for char in value)
        or url.userinfo
        or url.raw_path != b"/"
        or url.fragment
        or "\\" in value
        or urlsplit(value).path not in {"", "/"}
    ):
        raise ValueError("base_url must be an HTTP(S) origin without credentials or path")
    return str(url).rstrip("/")


@contextmanager
def transport_errors(url: str) -> Iterator[None]:
    try:
        yield
    except httpx.TimeoutException as error:
        raise Api2chTimeoutError("upstream request timed out", url=url) from error
    except httpx.RequestError as error:
        raise Api2chTransportError(f"upstream transport failed: {error}", url=url) from error


def check_status(response: httpx.Response) -> None:
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise Api2chHTTPError(
            f"upstream returned HTTP {response.status_code}",
            code=response.status_code,
            url=str(response.url),
        ) from error


def decode(response: httpx.Response) -> JsonValue:
    check_status(response)
    url = str(response.url)
    try:
        data: JsonValue = response.json()
    except ValueError as error:
        raise Api2chDecodeError("upstream returned malformed JSON", url=url) from error
    if isinstance(data, dict) and data.get("result") in (0, "0"):
        details = data.get("error")
        code = None
        message = "upstream request failed"
        if isinstance(details, dict):
            raw_code = details.get("code")
            if isinstance(raw_code, (int, str)) and not isinstance(raw_code, bool):
                try:
                    code = int(raw_code)
                except ValueError:
                    pass
            message = str(details.get("message") or message)
        elif isinstance(details, str):
            message = details
        raise Api2chUpstreamError(message, code=code, url=url)
    return data
