from typing import Annotated

from pydantic import Field

from api2ch._routes import Id, _number
from api2ch.models.auxiliary import ThreadInfo
from api2ch.models.base import Base, Items, Text
from api2ch.models.board import Board
from api2ch.models.post import Post
from api2ch.models.thread import Thread, ThreadSummary

Count = Annotated[int | str, Field(union_mode="left_to_right")]


class _BoardResponse(Base):
    board: Board
    advert_top_image: str | None = None
    advert_top_link: str | None = None
    advert_bottom_image: str | None = None
    advert_bottom_link: str | None = None
    advert_mobile_image: str | None = None
    advert_mobile_link: str | None = None
    board_banner_image: str | None = None
    board_banner_link: str | None = None


class ResponseThread(_BoardResponse):
    current_thread: int
    files_count: int
    is_board: bool
    is_closed: int
    is_index: bool
    max_num: int
    posts_count: int
    thread_first_image: Text = ""
    threads: list[Thread] = Field(min_length=1)
    title: Text = ""
    unique_posters: Count | None = None

    @property
    def op(self) -> Post:
        """The opening post of a full thread."""
        return self.posts[0]

    def get_post(self, num: Id) -> Post | None:
        """Look up a loaded post by board-wide number without a network call."""
        target = _number(num, "num")
        return next((post for post in self.posts if post.num == target), None)

    @property
    def posts(self) -> list[Post]:
        """Posts in board-number order, including the opening post."""
        return self.threads[0].posts


class ResponseThreads(Base):
    board: str
    threads: list[ThreadSummary]

    def sorted_by_views(self, reverse: bool = True) -> list[ThreadSummary]:
        return sorted(self.threads, key=lambda thread: thread.views, reverse=reverse)

    def sorted_by_posts_count(self, reverse: bool = True) -> list[ThreadSummary]:
        return sorted(self.threads, key=lambda thread: thread.posts_count, reverse=reverse)

    def sorted_by_score(self, reverse: bool = True) -> list[ThreadSummary]:
        return sorted(self.threads, key=lambda thread: thread.score, reverse=reverse)

    def sorted_by_creation(self, reverse: bool = True) -> list[ThreadSummary]:
        return sorted(self.threads, key=lambda thread: thread.timestamp, reverse=reverse)


class ResponseCatalog(_BoardResponse):
    filter: str
    threads: list[Post]


class ResponsePage(_BoardResponse):
    board_speed: int
    current_page: int
    current_thread: int
    is_board: bool
    is_index: bool
    pages: list[int]
    threads: list[Thread]


# Only success envelopes reach these models. Errors are raised before validation.
class ResponseThreadInfo(Base):
    result: int
    thread: ThreadInfo


class ResponseThreadPostsByNum(Base):
    result: int
    unique_posters: Count | None = None
    posts: Items[Post]


class ResponseSinglePost(Base):
    result: int
    post: Post


ResponseCatalogByDate = ResponseCatalog
ResponseBoards = list[Board]
ResponseBoardsByTypes = dict[str, list[Board]]
