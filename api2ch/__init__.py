"""Typed synchronous and asynchronous clients for the read-only 2ch API."""

from api2ch._http import (
    Api2chDecodeError,
    Api2chDownloadError,
    Api2chError,
    Api2chHTTPError,
    Api2chResponseError,
    Api2chTimeoutError,
    Api2chTransportError,
    Api2chUpstreamError,
    Api2chValidationError,
)
from api2ch.api import Api2ch, Api2chAsync
from api2ch.config import API_BASE, VERSION, api_mirrors, downloads_dir
from api2ch.downloads import DownloadResult, download_file, download_file_async
from api2ch.helpers import ThreadDownloadResult, download_thread_media
from api2ch.links import ThreadLink, parse_link
from api2ch.models import (
    BannedStatus,
    Base,
    Board,
    File,
    FileType,
    Icon,
    Post,
    ResponseCatalog,
    ResponsePage,
    ResponseSinglePost,
    ResponseThread,
    ResponseThreadInfo,
    ResponseThreadPostsByNum,
    ResponseThreads,
    Thread,
    ThreadInfo,
    ThreadSummary,
    UpstreamError,
)
from api2ch.utils import clear_html, convert_html, parse_url, prettify_bytes

__author__ = "uburuntu"
__email__ = "github@rmbk.me"
__license__ = "MIT"
__version__ = VERSION

__all__ = [
    "API_BASE",
    "Api2ch",
    "Api2chAsync",
    "Api2chDecodeError",
    "Api2chDownloadError",
    "Api2chError",
    "Api2chHTTPError",
    "Api2chResponseError",
    "Api2chTimeoutError",
    "Api2chTransportError",
    "Api2chUpstreamError",
    "Api2chValidationError",
    "BannedStatus",
    "Base",
    "Board",
    "DownloadResult",
    "File",
    "FileType",
    "Icon",
    "Post",
    "ResponseCatalog",
    "ResponsePage",
    "ResponseSinglePost",
    "ResponseThread",
    "ResponseThreadInfo",
    "ResponseThreadPostsByNum",
    "ResponseThreads",
    "Thread",
    "ThreadDownloadResult",
    "ThreadInfo",
    "ThreadLink",
    "ThreadSummary",
    "UpstreamError",
    "api_mirrors",
    "clear_html",
    "convert_html",
    "download_file",
    "download_file_async",
    "download_thread_media",
    "downloads_dir",
    "parse_link",
    "parse_url",
    "prettify_bytes",
]
