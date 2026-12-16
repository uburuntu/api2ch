"""Browser links identify resources. They never select a request destination."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from api2ch._http import origin
from api2ch._routes import _board
from api2ch.config import API_BASE, hostname_mirrors

_HISTORICAL = frozenset({"2ch.pm", "2ch.re", "2ch.tf", "2ch.wf", "2ch.yt", "2-ch.so"})
_HOSTS = _HISTORICAL.union(hostname_mirrors)
_PATH = re.compile(r"/([a-z0-9_]+)/res/([1-9][0-9]*)\.html/?")


@dataclass(frozen=True, slots=True)
class ThreadLink:
    """A thread with an optional board-wide post anchor, independent of its mirror."""

    board: str
    thread_id: int
    post_id: int | None = None

    def __post_init__(self) -> None:
        _board(self.board)
        for number in (self.thread_id, self.target_id):
            if type(number) is not int or number <= 0:
                raise ValueError("link IDs must be positive integers")

    @property
    def target_id(self) -> int:
        """Post to fetch. An unanchored link selects the opening post."""
        return self.thread_id if self.post_id is None else self.post_id

    @property
    def is_reply(self) -> bool:
        return self.target_id != self.thread_id

    def url(self, base_url: str = API_BASE) -> str:
        anchor = "" if self.post_id is None else f"#{self.post_id}"
        return f"{origin(base_url)}/{self.board}/res/{self.thread_id}.html{anchor}"


def parse_link(url: str, *, base_url: str | None = None) -> ThreadLink | None:
    """Recognize a current or historical 2ch link, optionally accepting a custom origin."""
    if not url or re.search(r"[\x00-\x20\x7f\\]", url):
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or parts.username is not None:
            return None
        if parts.netloc.lower() not in _HOSTS and (
            base_url is None or f"{parts.scheme}://{parts.netloc.lower()}" != origin(base_url)
        ):
            return None
        match = _PATH.fullmatch(parts.path)
        if not match:
            return None
        if parts.fragment and not re.fullmatch("[1-9][0-9]*", parts.fragment):
            return None
        anchor = int(parts.fragment) if parts.fragment else None
        return ThreadLink(match[1], int(match[2]), anchor)
    except ValueError:
        # Invalid authorities and excessively long integer strings are not links.
        return None
