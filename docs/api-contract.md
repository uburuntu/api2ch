# Public read-only API contract

## Evidence

On 16 December 2026 the [OpenAPI document](https://2ch.hk/api.yml) served by `2ch.hk` identified itself as OpenAPI 3.0.3, version 1.0.31. SHA-256 was `9d8ced595f2d089e29d61a975677b263f4b0c93307b82c599b9a373382426e55`. The probe environment returned HTTP 403 for `2ch.su` and `2ch.org`. The observations below are from real, anonymous `2ch.hk` GETs. The library defaults to `2ch.su`.

The comparison covered all 158 entries from the board list, all routes on `pr`, `hw` and `sci`, and additional samples from `test`, `news`, `sp`, `d` and `abu`. The model check parsed 1,139 summaries, 8,503 post entries and 6,395 attachment entries across responses. Counts include repeated objects from different views. Each observed field was compared with the corresponding model and, where defined, the OpenAPI schema. The observations describe a sample, not a guarantee of future values.

## GET routes

| Method | Path | Observed successful payload |
|---|---|---|
| `boards()` | `/api/mobile/v2/boards` | Top-level array of boards, no `result` wrapper |
| `threads(board)` | `/{board}/threads.json` | Board ID string and `threads` containing summaries |
| `catalog(board)` | `/{board}/catalog.json` | Nested board, `filter="standart"`, opening posts in `threads` |
| `catalog_by_date(board)` | `/{board}/catalog_num.json` | Same structure, `filter="num"` |
| `page(board, 0)` | `/{board}/index.json` | Nested board, `current_page=0`, `pages` and thread previews |
| `page(board, 1)` | `/{board}/1.json` | Same structure, `current_page=1` |
| `thread(board, thread)` | `/{board}/res/{thread}.json` | Nested board, `current_thread`, `threads[0].posts` including the OP |
| `thread_info(board, thread)` | `/api/mobile/v2/info/{board}/{thread}` | `result=1` plus `thread` containing integer `num`, `timestamp` and `posts` |
| `posts_after(board, thread, num)` | `/api/mobile/v2/after/{board}/{thread}/{num}` | `result=1`, `unique_posters` and `posts`. The cursor is inclusive |
| `post(board, num)` | `/api/mobile/v2/post/{board}/{num}` | `result=1` plus `post` |

`boards_by_types()` groups the flat response locally. The mobile `info` and `post` methods unwrap their payloads. Use `api.raw` for the original decoded JSON. Captcha, login, posting, reports and reactions are outside the read-only client. The spec includes state-changing GETs for reactions.

## Differences and omissions in OpenAPI 1.0.31

| Area | Observation | Client policy |
|---|---|---|
| Static routes | The document lists mobile reads but omits the board JSON routes. `threads.json` uses a board ID, while catalogs, pages and full threads embed a complete board object. | Separate typed envelopes and a shared `Board` model |
| `Post.files` | Declared as an optional array without `nullable`. It was explicitly null in 4,542 sampled entries, including mobile reads, full threads, pages and some catalogs. | Missing or null becomes `[]`. Other invalid shapes fail validation |
| `File.type` | The enum omits 9. Observed type 9 on `.webp` attachments. | `FileType.webp` names 9. The field accepts future integer codes |
| Extra post fields | Full thread posts include `number`. Catalog and preview openers include `files_count` and `posts_count`. These keys are absent from the Post schema. | Optional integers. `number` is a one-based ordinal. Use `num` for API reads |
| Thread envelopes | Page threads had `thread_num`, `files_count`, `posts_count` and `posts`. Full thread containers had just `posts`. Top-level counts and presentation fields varied by view. | Require posts, keep the per-thread summary fields optional |
| Presentation | Static JSON included `advert_top_*`, `advert_bottom_*`, `advert_mobile_*` and `board_banner_*` image/link pairs. On `index.json`, `is_index` was false and `current_page` was 0. | Optional presentation fields. Route the first page by page number |
| Optional fields | Board `icons` and `tags`, post `icon`, `tags`, `likes` and `dislikes`, and attachment duration, NSFW and sticker fields varied by board or file. | Empty board collections and nullable metadata. All observed required Board, Post and File fields were present |
| Numeric values | IDs, counts and `unique_posters` were integers in this sample. No numeric-string discrepancy was reproduced. | Accept numeric strings for integer fields. Keep nonnumeric `unique_posters` text if supplied. Preserve unknown keys with Pydantic `extra="allow"` |

Two optional model fields were **not observed**. `Post.trip_style` appears in the spec. `File.tn_size` is a defensive extension absent from that spec. Neither is required for a download. Their handling is covered offline. Reported attachment sizes are KiB metadata and can be zero for stickers. Bound actual streamed bytes separately.

## Cursor and counter semantics

For each of `pr`, `hw` and `sci`, a query from the opening post returned that post first. A second query from a middle reply returned that reply first. A cursor beyond the end returned `result=1` and `posts=[]`. Use `last_processed.num + 1` for incremental updates.

The three sampled full threads contained 38, 37 and 40 posts. Mobile `thread.posts` reported 37, 36 and 39 respectively, counting replies. The `op` author mark was zero even on opening posts. Use `parent == 0` to recognize the opener.

## Link resolution and identity checks in 2.1

A link without an anchor uses the thread ID as the mobile post ID. A numeric anchor selects that exact post. In two live samples on `pr` and `hw`, the full threads held 499 and 459 posts and decoded to 704,922 and 372,824 bytes. The matching mobile openers used 993 and 2,073 bytes. Two individual replies used 1,020 and 632 bytes. The sampled post IDs, boards, parent IDs, subjects, comments, timestamps and attachment lists agreed. Mobile posts omitted `number` and their responses lacked board settings. These measurements describe JSON sizes before parsing, not latency or compressed transfer sizes.

Typed reads check response identities against the requested board and resource where available. Link resolution also checks that the returned post belongs to the specified thread. A mismatch raises `Api2chValidationError`. The raw interface retains the original JSON. Historical mirror names are only accepted by link parsing and never added to the media redirect allowlist.

## Negative responses

| Request for a missing resource | HTTP | Body | Exception and code |
|---|---|---|---|
| Board listing or static thread | 404 | HTML | `Api2chHTTPError(404)` |
| Mobile info or post on missing board | 200 | `result=0` and `error` | `Api2chUpstreamError`, −2 |
| Mobile info on missing thread | 200 | Same envelope | `Api2chUpstreamError`, −3 |
| Mobile post on missing post | 200 | Same envelope | `Api2chUpstreamError`, −31 |
| Mobile after on missing thread | 200 | Same envelope | `Api2chUpstreamError`, −31 |

HTTP status takes precedence over decoding. The mobile envelope carries `error.code` and `error.message`. In particular, `after` can report a missing post even when its thread argument is absent upstream. `/pr/0.json`, `/boards.json` and the legacy `/makaba/mobile.fcgi?task=get_boards` probe returned HTTP 404.

## Media and reproduction

Ordinary `/{board}/thumb/...` and `/{board}/src/...` samples redirected with HTTP 301 from `2ch.hk` to the same path on `2ch.su`. The target was blocked in the probe environment. Two `/stickers/..._thumb.png` paths from actual attachments returned HTTP 200, PNG signatures and 41,912 and 41,808 bytes on `2ch.hk`. The downloader permits one unchanged-path redirect between known HTTPS mirrors without forwarding caller credentials.

Run `uv run pytest -m integration -v` for the full live suite. Set `API2CH_LIVE_BASE_URL=https://2ch.hk` to reproduce the mirror choice. The tests discover current threads, check both clients and cap thumbnail downloads at 256 KiB. Only blocked or unreachable mirror smoke checks skip. The primary host must work. A gateway error is retried once by the suite.

The [offline fixture](../tests/fixtures/current_api.json) preserves sampled structures, nulls, filter values and error envelopes. Post text, user metadata, identifiers and attachment paths are synthetic. No user media is stored.
