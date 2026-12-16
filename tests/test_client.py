"""Fully mocked tests for authentication, retries, errors, and pagination."""

from __future__ import annotations

import base64
from collections.abc import Callable

import httpx
import pytest
import respx
from mcp import Client

from yoast_mcp import server
from yoast_mcp.client import YoastAPIError, YoastClient
from yoast_mcp.config import Settings

ABILITIES_URL = "https://law.example/wp-json/wp-abilities/v1/abilities"
HEAD_URL = "https://law.example/wp-json/yoast/v1/get_head"


@respx.mock
async def test_client_happy_path_sends_basic_auth(settings: Settings) -> None:
    route = respx.get("https://law.example/wp-json/wp/v2/posts/17").mock(
        return_value=httpx.Response(200, json={"id": 17, "yoast_head_json": {"title": "Tax"}})
    )

    async with YoastClient(settings) as client:
        result = await client.get_json("wp/v2/posts/17")

    assert result == {"id": 17, "yoast_head_json": {"title": "Tax"}}
    expected = base64.b64encode(b"seo_auditor:test application password").decode()
    assert route.calls[0].request.headers["Authorization"] == f"Basic {expected}"


@respx.mock
async def test_client_surfaces_vendor_auth_failure(settings: Settings) -> None:
    respx.get("https://law.example/wp-json/wp-abilities/v1/abilities").mock(
        return_value=httpx.Response(
            403,
            json={
                "code": "ability_invalid_permissions",
                "message": "You are not allowed to execute this ability.",
                "data": {"status": 403},
            },
        )
    )

    async with YoastClient(settings) as client:
        with pytest.raises(YoastAPIError) as exc_info:
            await client.get_json("wp-abilities/v1/abilities")

    assert exc_info.value.status_code == 403
    assert exc_info.value.code == "ability_invalid_permissions"
    assert "You are not allowed to execute this ability." in str(exc_info.value)


@respx.mock
async def test_client_retries_429_and_honors_retry_after(settings: Settings) -> None:
    route = respx.get("https://law.example/wp-json/yoast/v1/get_head").mock(
        side_effect=[
            httpx.Response(
                429,
                headers={"Retry-After": "1.25"},
                json={"code": "rest_rate_limited", "message": "Slow down."},
            ),
            httpx.Response(200, json={"html": "&lt;title&gt;", "json": {}, "status": 200}),
        ]
    )
    delays: list[float] = []

    async def record_delay(seconds: float) -> None:
        delays.append(seconds)

    async with YoastClient(settings, sleeper=record_delay) as client:
        result = await client.get_json("yoast/v1/get_head", params={"url": "https://law.example/"})

    assert result == {"html": "&lt;title&gt;", "json": {}, "status": 200}
    assert route.call_count == 2
    assert delays == [1.25]


def _ability_names(first: int, last: int) -> list[str]:
    return [f"yoast-seo/ability-{index}" for index in range(first, last + 1)]


def _wordpress_collection(
    total: int, *, total_pages_header: bool = True
) -> Callable[[httpx.Request], httpx.Response]:
    """Answer the way WordPress does: ``page`` is an offset of ``(page - 1) * per_page``.

    A canned list of responses cannot show an overlap, because it returns the same rows
    whatever the request asks for. This handler slices one fixed data set by the query
    it receives, so a request for page 2 at 50 per page really returns rows 51 to 100.
    """
    rows = [{"name": name} for name in _ability_names(1, total)]

    def respond(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        per_page = int(request.url.params["per_page"])
        assert page >= 1
        assert 1 <= per_page <= 100
        offset = (page - 1) * per_page
        headers = {"X-WP-Total": str(total)}
        if total_pages_header:
            headers["X-WP-TotalPages"] = str(max(1, -(-total // per_page)))
        return httpx.Response(200, headers=headers, json=rows[offset : offset + per_page])

    return respond


def _queries(route: respx.Route) -> list[tuple[str, str]]:
    return [
        (call.request.url.params["page"], call.request.url.params["per_page"])
        for call in route.calls
    ]


@respx.mock
async def test_limit_150_reads_150_distinct_rows_across_the_page_boundary(
    settings: Settings,
) -> None:
    route = respx.get(ABILITIES_URL).mock(side_effect=_wordpress_collection(150))

    async with YoastClient(settings) as client:
        result = await client.paginate(
            "wp-abilities/v1/abilities",
            limit=150,
            params={"category": "yoast-seo"},
        )

    names = [row["name"] for row in result]
    # Every row once, in order: no duplicates (51 to 100 twice) and no omissions (101 to 150).
    assert names == _ability_names(1, 150)
    assert len(set(names)) == 150
    # The page size is the same on both requests; a smaller second page would overlap.
    assert _queries(route) == [("1", "100"), ("2", "100")]
    assert route.calls[0].request.url.params["category"] == "yoast-seo"


@respx.mock
async def test_last_batch_is_trimmed_locally_to_the_limit(settings: Settings) -> None:
    route = respx.get(ABILITIES_URL).mock(side_effect=_wordpress_collection(400))

    async with YoastClient(settings) as client:
        result = await client.paginate("wp-abilities/v1/abilities", limit=250)

    assert [row["name"] for row in result] == _ability_names(1, 250)
    assert _queries(route) == [("1", "100"), ("2", "100"), ("3", "100")]


@respx.mock
async def test_maximum_limit_stops_at_the_last_page_without_repeats(settings: Settings) -> None:
    route = respx.get(ABILITIES_URL).mock(side_effect=_wordpress_collection(150))

    async with YoastClient(settings) as client:
        result = await client.paginate("wp-abilities/v1/abilities", limit=500)

    assert [row["name"] for row in result] == _ability_names(1, 150)
    assert _queries(route) == [("1", "100"), ("2", "100")]


@respx.mock
async def test_short_page_ends_the_walk_when_wordpress_sends_no_page_count(
    settings: Settings,
) -> None:
    route = respx.get(ABILITIES_URL).mock(
        side_effect=_wordpress_collection(130, total_pages_header=False)
    )

    async with YoastClient(settings) as client:
        result = await client.paginate("wp-abilities/v1/abilities", limit=300)

    assert [row["name"] for row in result] == _ability_names(1, 130)
    assert _queries(route) == [("1", "100"), ("2", "100")]


@respx.mock
async def test_start_page_counts_pages_of_the_requested_limit(settings: Settings) -> None:
    route = respx.get(ABILITIES_URL).mock(side_effect=_wordpress_collection(150))

    async with YoastClient(settings) as client:
        result = await client.paginate("wp-abilities/v1/abilities", limit=50, page=2)

    assert [row["name"] for row in result] == _ability_names(51, 100)
    assert _queries(route) == [("2", "50")]


@respx.mock
async def test_list_yoast_abilities_tool_returns_150_distinct_abilities() -> None:
    route = respx.get(ABILITIES_URL).mock(side_effect=_wordpress_collection(150))

    async with Client(server.mcp) as client:
        result = await client.call_tool("list_yoast_abilities", {"limit": 150})

    assert result.is_error is False
    assert result.structured_content is not None
    names = [row["name"] for row in result.structured_content["abilities"]]
    assert names == _ability_names(1, 150)
    assert result.structured_content["count"] == 150
    assert _queries(route) == [("1", "100"), ("2", "100")]


@respx.mock
async def test_get_head_preserves_metadata_body_on_transport_404(settings: Settings) -> None:
    body = {"html": "&lt;meta name=robots content=noindex&gt;", "json": {}, "status": 404}
    respx.get(HEAD_URL).mock(return_value=httpx.Response(404, json=body))

    async with YoastClient(settings) as client:
        result = await client.get_json(
            "yoast/v1/get_head",
            params={"url": "https://law.example/missing"},
            accept_yoast_metadata_404=True,
        )

    assert result == body


@respx.mock
@pytest.mark.parametrize(
    ("status", "requests_sent"),
    # 429 and 5xx are retried twice by these settings before the failure is raised.
    [(400, 1), (401, 1), (403, 1), (429, 3), (500, 3), (502, 3), (503, 3)],
)
async def test_get_head_metadata_shaped_body_is_an_error_for_every_other_status(
    settings: Settings, status: int, requests_sent: int
) -> None:
    body = {"html": "&lt;title&gt;Maintenance&lt;/title&gt;", "json": {}, "status": status}
    route = respx.get(HEAD_URL).mock(return_value=httpx.Response(status, json=body))

    async with YoastClient(settings) as client:
        with pytest.raises(YoastAPIError) as exc_info:
            await client.get_json(
                "yoast/v1/get_head",
                params={"url": "https://law.example/practice/tax"},
                accept_yoast_metadata_404=True,
            )

    assert exc_info.value.status_code == status
    assert route.call_count == requests_sent


@respx.mock
@pytest.mark.parametrize(
    "body",
    [
        # The body must be Yoast's own answer for a missing page, not merely any JSON.
        {"html": "", "json": {}, "status": 200},
        {"html": "", "json": {}},
        {"code": "rest_no_route", "message": "No route was found.", "data": {"status": 404}},
    ],
)
async def test_get_head_404_without_a_matching_metadata_body_is_an_error(
    settings: Settings, body: dict[str, object]
) -> None:
    respx.get(HEAD_URL).mock(return_value=httpx.Response(404, json=body))

    async with YoastClient(settings) as client:
        with pytest.raises(YoastAPIError) as exc_info:
            await client.get_json(
                "yoast/v1/get_head",
                params={"url": "https://law.example/missing"},
                accept_yoast_metadata_404=True,
            )

    assert exc_info.value.status_code == 404


@respx.mock
async def test_metadata_404_is_an_error_unless_the_caller_asks_for_it(settings: Settings) -> None:
    body = {"html": "", "json": {}, "status": 404}
    respx.get(HEAD_URL).mock(return_value=httpx.Response(404, json=body))

    async with YoastClient(settings) as client:
        with pytest.raises(YoastAPIError) as exc_info:
            await client.get_json(
                "yoast/v1/get_head", params={"url": "https://law.example/missing"}
            )

    assert exc_info.value.status_code == 404
