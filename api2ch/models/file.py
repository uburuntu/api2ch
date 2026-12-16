import re
from enum import IntEnum
from pathlib import PurePosixPath

from api2ch._http import origin
from api2ch.config import API_BASE
from api2ch.models.base import Base
from api2ch.utils import prettify_bytes


class FileType(IntEnum):
    none = 0
    jpeg = 1
    png = 2
    apng = 3
    gif = 4
    bmp = 5
    webm = 6
    mp3 = 7
    ogg = 8
    webp = 9
    mp4 = 10
    sticker = 100


_MIME_TYPES: dict[int, str] = {
    FileType.jpeg: "image/jpeg",
    FileType.png: "image/png",
    FileType.apng: "image/apng",
    FileType.gif: "image/gif",
    FileType.bmp: "image/bmp",
    FileType.webp: "image/webp",
    FileType.mp4: "video/mp4",
    FileType.webm: "video/webm",
    FileType.mp3: "audio/mpeg",
    FileType.ogg: "audio/ogg",
}


def _media_url(base_url: str, path: str) -> str:
    if not re.fullmatch(r"/?[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*", path) or any(
        segment in {".", ".."} for segment in path.split("/")
    ):
        raise ValueError("unsafe remote file path")
    return f"{origin(base_url)}/{path.lstrip('/')}"


class File(Base):
    name: str
    path: str
    thumbnail: str
    type: int
    size: int
    width: int
    height: int
    tn_width: int
    tn_height: int
    tn_size: int | None = None
    fullname: str | None = None
    displayname: str | None = None
    md5: str | None = None
    nsfw: int | None = None
    duration: str | None = None
    duration_secs: int | None = None
    pack: str | None = None
    sticker: str | None = None
    install: str | None = None

    @property
    def mime_type(self) -> str | None:
        """Metadata hint only. Unknown format codes have no inferred MIME type."""
        if self.type == FileType.sticker:
            return {"png": "image/png", "webp": "image/webp", "gif": "image/gif"}.get(
                self.extension
            )
        return _MIME_TYPES.get(self.type)

    @property
    def is_image(self) -> bool:
        return self.type == FileType.sticker or (self.mime_type or "").startswith("image/")

    @property
    def is_video(self) -> bool:
        return (self.mime_type or "").startswith("video/")

    @property
    def size_bytes(self) -> int:
        return self.size * 1024

    @property
    def size_string(self) -> str:
        return prettify_bytes(self.size_bytes)

    @property
    def original_name(self) -> str:
        return self.fullname or self.displayname or self.name

    @property
    def extension(self) -> str:
        return PurePosixPath(self.name).suffix.removeprefix(".").lower()

    def url(self, base_url: str = API_BASE) -> str:
        return _media_url(base_url, self.path)

    def url_thumbnail(self, base_url: str = API_BASE) -> str:
        return _media_url(base_url, self.thumbnail)


Image = File
Video = File
Sticker = File
