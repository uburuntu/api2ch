import datetime

from pydantic import Field

from api2ch.config import API_BASE
from api2ch.links import ThreadLink
from api2ch.models.auxiliary import BannedStatus
from api2ch.models.base import Base, Items, Text
from api2ch.models.file import File
from api2ch.utils import clear_html, convert_html


class Post(Base):
    num: int
    parent: int
    board: str
    timestamp: int
    lasthit: int
    date: str
    comment: str
    views: int
    sticky: int
    endless: int
    closed: int
    banned: BannedStatus | int
    op: int
    subject: Text = ""
    files: Items[File] = Field(default_factory=list)
    email: Text = ""
    name: Text = ""
    trip: Text = ""
    icon: str | None = None
    trip_style: str | None = None
    tags: str | None = None
    likes: int | None = None
    dislikes: int | None = None
    number: int | None = None
    files_count: int | None = None
    posts_count: int | None = None

    @property
    def has_files(self) -> bool:
        return bool(self.files)

    @property
    def is_op(self) -> bool:
        """The opening post has parent 0. The wire op flag is an author mark."""
        return self.parent == 0

    @property
    def header(self) -> str:
        return clear_html(self.subject)

    @property
    def body(self) -> str:
        return convert_html(self.comment)

    @property
    def body_text(self) -> str:
        return clear_html(self.comment)

    @property
    def post_id(self) -> int:
        return self.num

    @property
    def parent_id(self) -> int:
        return self.parent or self.num

    def dt(self, tz: datetime.tzinfo | None = None) -> datetime.datetime:
        return datetime.datetime.fromtimestamp(self.timestamp, tz=tz)

    def dt_last_post(self, tz: datetime.tzinfo | None = None) -> datetime.datetime:
        return datetime.datetime.fromtimestamp(self.lasthit, tz=tz)

    def url(self, base_url: str = API_BASE) -> str:
        return ThreadLink(self.board, self.parent_id, self.num).url(base_url)
