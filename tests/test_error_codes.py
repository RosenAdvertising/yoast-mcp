"""Every failed tool call leads with one of eight codes and withholds vendor text."""

from __future__ import annotations

import logging
import re

import httpx
import pytest
import respx
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError

from yoast_mcp import runtime, server
from yoast_mcp.errors import SafeToolError

SENTINEL = "private-vendor-detail-DO-NOT-EXPOSE"
UNKNOWN_TOOL = "zz_unlisted_probe_tool_5c1e"
POST_URL = "https://law.example/wp-json/wp/v2/posts/42"
HEAD_URL = "https://law.example/wp-json/yoast/v1/get_head"
PAGE_URL = "https://law.example/practice/tax"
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


@respx.mock
@pytest.mark.parametrize(
    "name",
    [
        "get_post_seo_by_id",
        "get_post_seo_by_slug",
        "get_post_type_schema",
        "get_custom_post_archive_seo",
        "get_url_seo_metadata",
    ],
)
async def test_omitted_arguments_are_a_validation_error_before_any_request(name: str) -> None:
    sent = respx.route().mock(return_value=httpx.Response(200, json={}))

    # In process, an omitted arguments object arrives as None.
    with pytest.raises(ToolError) as exc_info:
        await server.mcp.call_tool(name, None)
    assert _code(str(exc_info.value)) == "VALIDATION_ERROR"

    # Over the protocol, the client leaves the arguments member out of the request.
    async with Client(server.mcp) as client:
        result = await client.call_tool(name)
    assert result.is_error
    assert _code(result.content[0].text) == "VALIDATION_ERROR"

    assert not sent.called


@respx.mock
async def test_omitted_arguments_still_run_a_tool_that_needs_none() -> None:
    route = respx.get("https://law.example/wp-json/yoast/v1/schema-aggregator/get-xml").mock(
        return_value=httpx.Response(
            200, headers={"Content-Type": "application/xml"}, text="<schemamap />"
        )
    )
    result = await server.mcp.call_tool("get_schema_map", None)
    assert result.is_error is False
    assert route.call_count == 1


async def test_unknown_tool_name_is_not_echoed_in_the_result_or_the_log(
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # INFO is the level the server logs at when it runs, and its log goes to stderr.
    caplog.set_level(logging.INFO)

    async with Client(server.mcp) as client:
        known = await client.call_tool("get_post_seo_by_id", {"id": "../users"})
        unknown = await client.call_tool(UNKNOWN_TOOL, {"note": UNKNOWN_TOOL})

    # Control: the server's failure log for a registered tool is being captured, so the
    # absence of the unknown name below is not an empty capture.
    assert known.is_error
    assert any(
        record.name.startswith("mcp.server") and "get_post_seo_by_id" in record.getMessage()
        for record in caplog.records
    )

    assert unknown.is_error
    text = unknown.content[0].text
    assert text == (
        "VALIDATION_ERROR: Unknown tool name. Check the tool list and call a registered tool."
    )
    assert _code(text) == "VALIDATION_ERROR"
    captured = capsys.readouterr()
    assert UNKNOWN_TOOL not in text + caplog.text + captured.err + captured.out


async def test_unknown_tool_called_in_process_returns_the_same_fixed_error() -> None:
    result = await server.mcp.call_tool(UNKNOWN_TOOL, None)
    assert result.is_error is True
    assert UNKNOWN_TOOL not in result.content[0].text
    assert _code(result.content[0].text) == "VALIDATION_ERROR"


@pytest.mark.parametrize(
    "error",
    [
        ToolError(f"Unknown tool: {UNKNOWN_TOOL}"),
        ToolError(f"Error executing tool {UNKNOWN_TOOL}: {SENTINEL}"),
        ToolError(SENTINEL),
        UnexpectedToolError(f"Error executing tool {UNKNOWN_TOOL}"),
    ],
)
def test_tool_error_text_from_outside_this_package_is_never_forwarded(error: ToolError) -> None:
    text = str(runtime.safe_error(error))
    assert _code(text) in ("VALIDATION_ERROR", "UPSTREAM_ERROR")
    assert UNKNOWN_TOOL not in text
    assert SENTINEL not in text


def test_validation_text_written_by_this_package_is_kept() -> None:
    authored = SafeToolError("Page URL host must equal the configured WORDPRESS_SITE_URL host.")
    assert str(runtime.safe_error(authored)) == (
        "VALIDATION_ERROR: Page URL host must equal the configured WORDPRESS_SITE_URL host."
    )


async def test_plain_tool_error_raised_inside_a_tool_is_replaced(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    app = runtime.SafeMCPServer("redaction-regression")

    @app.tool()
    async def get_probe(note: str = "") -> dict[str, str]:
        raise ToolError(f"{SENTINEL} for {note}")

    async with Client(app) as client:
        result = await client.call_tool("get_probe", {"note": "private-note-DO-NOT-EXPOSE"})

    assert result.is_error
    text = result.content[0].text
    assert text == (
        "VALIDATION_ERROR: The tool call was rejected. "
        "Check the tool name and arguments against the tool list."
    )
    assert SENTINEL not in text + caplog.text
    assert "private-note-DO-NOT-EXPOSE" not in text + caplog.text


@respx.mock
async def test_missing_page_metadata_is_returned_for_http_404() -> None:
    body = {"html": "", "json": {"robots": {"index": "noindex"}}, "status": 404}
    respx.get(HEAD_URL).mock(return_value=httpx.Response(404, json=body))

    async with Client(server.mcp) as client:
        result = await client.call_tool("get_url_seo_metadata", {"url": PAGE_URL})

    assert result.is_error is False
    assert result.structured_content == {"metadata": body}


@respx.mock
@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (503, "UPSTREAM_ERROR"),
        (502, "UPSTREAM_ERROR"),
        (500, "UPSTREAM_ERROR"),
        (429, "RATE_LIMITED"),
        (403, "PERMISSION_DENIED"),
        (401, "AUTH_FAILED"),
        (400, "VALIDATION_ERROR"),
    ],
)
async def test_metadata_shaped_body_on_any_other_failed_status_is_a_coded_error(
    status: int, expected: str
) -> None:
    body = {"html": f"<title>{SENTINEL}</title>", "json": {"title": SENTINEL}, "status": status}
    route = respx.get(HEAD_URL).mock(return_value=httpx.Response(status, json=body))

    text = await _call("get_url_seo_metadata", {"url": PAGE_URL})

    assert _code(text) == expected
    assert SENTINEL not in text
    assert route.call_count == 1
