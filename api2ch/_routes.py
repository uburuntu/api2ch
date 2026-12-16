import re
from collections.abc import Callable
from typing import Generic, TypeVar

R = TypeVar("R")
Id = str | int


def _board(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9_]+", value):
        raise ValueError(f"invalid board id: {value!r}")
    return value


def _number(value: Id, name: str, *, minimum: int = 1) -> int:
    if isinstance(value, str) and re.fullmatch("[0-9]+", value):
        value = int(value)
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")
    return value


class Routes(Generic[R]):
    """One set of URL templates and argument checks for raw and typed requests."""

    def __init__(self, get: Callable[[str], R]) -> None:
        self.get = get

    def boards(self) -> R:
        return self.get("/api/mobile/v2/boards")

    def threads(self, board: str) -> R:
        return self.get(f"/{_board(board)}/threads.json")

    def catalog(self, board: str) -> R:
        return self.get(f"/{_board(board)}/catalog.json")

    def catalog_by_date(self, board: str) -> R:
        return self.get(f"/{_board(board)}/catalog_num.json")

    def page(self, board: str, page: Id = 0) -> R:
        n = 0 if page == "index" else _number(page, "page", minimum=0)
        return self.get(f"/{_board(board)}/{n or 'index'}.json")

    def thread(self, board: str, thread: Id) -> R:
        return self.get(f"/{_board(board)}/res/{_number(thread, 'thread')}.json")

    def thread_info(self, board: str, thread: Id) -> R:
        return self.get(f"/api/mobile/v2/info/{_board(board)}/{_number(thread, 'thread')}")

    def posts_after(self, board: str, thread: Id, num: Id) -> R:
        return self.get(
            f"/api/mobile/v2/after/{_board(board)}/{_number(thread, 'thread')}/"
            f"{_number(num, 'num')}"
        )

    def post(self, board: str, num: Id) -> R:
        return self.get(f"/api/mobile/v2/post/{_board(board)}/{_number(num, 'num')}")


# Typed clients need the path first so validation failures can include the URL.
paths = Routes[str](str)
