"""Every failed tool call leads with one of eight codes and withholds vendor text."""

from __future__ import annotations

import logging
import re

import httpx
import pytest
import respx
from mcp import Client

from yoast_mcp import runtime, server

SENTINEL = "private-vendor-detail-DO-NOT-EXPOSE"
POST_URL = "https://law.example/wp-json/wp/v2/posts/42"
SHAPE = re.compile(r"(?P<code>[A-Z_]+): [^:\n]+\. [^\n]+[.!]")


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("YOAST_MAX_RETRIES", "0")


async def _call(name: str, arguments: dict[str, object]) -> str:
    async with Client(server.mcp) as client:
        result = await client.call_tool(name, arguments)
    assert result.is_error
    return result.content[0].text


def _code(text: str) -> str:
    match = SHAPE.fullmatch(text)
    assert match, text
    assert match["code"] in runtime.ERROR_CODES
    return match["code"]


@respx.mock
@pytest.mark.parametrize(
    ("status", "vendor_code", "expected"),
    [
        (400, "rest_invalid_param", "VALIDATION_ERROR"),
        (401, "rest_not_logged_in", "AUTH_FAILED"),
        (403, "rest_forbidden", "PERMISSION_DENIED"),
        (404, "rest_post_invalid_id", "NOT_FOUND"),
        (404, "rest_no_route", "UNSUPPORTED"),
        (405, "rest_no_route", "UNSUPPORTED"),
        (422, "rest_invalid_param", "VALIDATION_ERROR"),
        (429, "rest_rate_limited", "RATE_LIMITED"),
        (500, "internal_server_error", "UPSTREAM_ERROR"),
        (501, "not_implemented", "UNSUPPORTED"),
        (503, "service_unavailable", "UPSTREAM_ERROR"),
    ],
)
async def test_http_status_maps_to_code(
    caplog: pytest.LogCaptureFixture, status: int, vendor_code: str, expected: str
) -> None:
    caplog.set_level(logging.DEBUG)
    respx.get(POST_URL).mock(
        return_value=httpx.Response(status, json={"code": vendor_code, "message": SENTINEL})
    )
    text = await _call("get_post_seo_by_id", {"id": 42})
    assert _code(text) == expected
    assert SENTINEL not in text + caplog.text
    assert vendor_code not in text
    assert "law.example" not in caplog.text


@respx.mock
@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (httpx.ReadTimeout(SENTINEL), "TIMEOUT"),
        (httpx.ConnectTimeout(SENTINEL), "TIMEOUT"),
        (httpx.ConnectError(SENTINEL), "UPSTREAM_ERROR"),
    ],
)
async def test_transport_failure_maps_to_code(
    caplog: pytest.LogCaptureFixture, failure: Exception, expected: str
) -> None:
    respx.get(POST_URL).mock(side_effect=failure)
    text = await _call("get_post_seo_by_id", {"id": 42})
    assert _code(text) == expected
    assert SENTINEL not in text + caplog.text


@respx.mock
async def test_unexpected_response_shapes_are_upstream_errors() -> None:
    respx.get(POST_URL).mock(return_value=httpx.Response(200, text=f"<html>{SENTINEL}</html>"))
    text = await _call("get_post_seo_by_id", {"id": 42})
    assert _code(text) == "UPSTREAM_ERROR"
    assert SENTINEL not in text

    respx.get(
        "https://law.example/wp-json/wp-abilities/v1/abilities/yoast-seo/get-seo-scores/run"
    ).mock(return_value=httpx.Response(200, json={"scores": SENTINEL}))
    text = await _call("get_recent_seo_scores", {})
    assert _code(text) == "UPSTREAM_ERROR"
    assert SENTINEL not in text


@respx.mock
@pytest.mark.parametrize(
    ("name", "arguments", "fragment"),
    [
        ("get_post_seo_by_id", {"id": "../users"}, "plain identifier"),
        ("get_custom_post_archive_seo", {"post_type": "Attorney Bios"}, "post_type must"),
        ("get_url_seo_metadata", {"url": "https://other.example/page"}, "host must equal"),
        ("get_url_seo_metadata", {"url": "http://law.example/page"}, "public HTTPS"),
        ("list_yoast_abilities", {"limit": 5000}, "Invalid tool input"),
    ],
)
async def test_refused_input_is_a_validation_error_before_any_request(
    name: str, arguments: dict[str, object], fragment: str
) -> None:
    sent = respx.route().mock(return_value=httpx.Response(200, json={}))
    text = await _call(name, arguments)
    assert text.startswith("VALIDATION_ERROR: ")
    assert fragment in text
    assert not sent.called


async def test_missing_configuration_is_auth_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WORDPRESS_APPLICATION_PASSWORD")
    text = await _call("get_schema_map", {})
    assert _code(text) == "AUTH_FAILED"
    assert text == f"AUTH_FAILED: {runtime.CONFIGURATION_HELP}"


def test_codes_are_not_doubled_when_an_error_is_mapped_twice() -> None:
    first = runtime.safe_error(runtime.YoastAPIError(status_code=403, message=SENTINEL))
    assert str(runtime.safe_error(first)) == str(first)
    assert str(first).count("PERMISSION_DENIED") == 1
