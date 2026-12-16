"""Exercise real MCP tool calls with private error sentinels and no network."""

import os

import httpx
import pytest
from mcp import Client

from yoast_mcp import runtime, server, setup

SENTINEL = "private-vendor-detail-DO-NOT-EXPOSE"


class FailingClient:
    def __init__(self, error):
        self.error = error

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        pass

    async def aclose(self):
        pass

    def __getattr__(self, _name):
        async def fail(*_args, **_kwargs):
            raise self.error

        return fail


def app_with(monkeypatch, client):
    monkeypatch.setattr(server, "YoastClient", lambda *_a, **_kw: client)
    monkeypatch.setattr(server.Settings, "from_env", lambda: None)
    return server.mcp


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 422, 429, 500, 503])
async def test_vendor_error_is_actionable_and_private(monkeypatch, caplog, status):
    error = runtime.YoastAPIError(status_code=status, message=SENTINEL)
    app = app_with(monkeypatch, FailingClient(error))
    async with Client(app) as client:
        result = await client.call_tool("get_recent_seo_scores", {})
    assert result.is_error
    text = result.content[0].text
    assert SENTINEL not in text + caplog.text
    assert "Error executing tool" not in text
    assert any(word in text.lower() for word in ("check", "wait"))
    # A read-only server has no half-finished change to look for after a failure.
    assert "write" not in text.lower()
    if status == 403:
        assert "permissions" in text
    if status == 429:
        assert text == (
            "RATE_LIMITED: Rate limit reached. Wait before retrying; reads are safe to repeat."
        )
    if status in (500, 503):
        assert text == (
            "UPSTREAM_ERROR: Service unavailable. "
            "Check that the site is up, then retry once; reads are safe to repeat."
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError(SENTINEL),
        httpx.ReadTimeout(SENTINEL),
        ValueError(SENTINEL),
        RuntimeError(SENTINEL),
    ],
)
async def test_non_http_failure_does_not_leak(monkeypatch, caplog, error):
    app = app_with(monkeypatch, FailingClient(error))
    async with Client(app) as client:
        result = await client.call_tool("get_recent_seo_scores", {})
    assert result.is_error
    text = result.content[0].text
    assert SENTINEL not in text + caplog.text
    assert "check" in text.lower()
    assert "write" not in text.lower()
    if isinstance(error, httpx.ConnectError):
        assert text == (
            "UPSTREAM_ERROR: Connection failed before a response arrived. "
            "Check that the site is reachable, then retry once; reads are safe to repeat."
        )
    if isinstance(error, RuntimeError):
        assert text == (
            "UPSTREAM_ERROR: The operation could not be completed. "
            "Check configuration and service availability, then retry once; "
            "reads are safe to repeat."
        )


def clear_configuration(monkeypatch):
    for key in list(os.environ):
        if key.startswith(
            (
                "VLEX_",
                "DOCKETWISE_",
                "HOTDOCS_",
                "WORDPRESS_",
                "YOAST_",
                "WHITESPARK_",
                "LEX_MACHINA_",
                "ELITE3E_",
                "NEXTDOOR_",
            )
        ):
            monkeypatch.delenv(key)


@pytest.mark.asyncio
async def test_missing_configuration_tool_error(monkeypatch, caplog):
    clear_configuration(monkeypatch)
    app = server.mcp
    async with Client(app) as client:
        result = await client.call_tool("get_recent_seo_scores", {})
    assert result.is_error
    assert "yoast-mcp-setup" in result.content[0].text
    assert "Traceback" not in caplog.text


def test_setup_and_verify_do_not_claim_vendor_authentication(monkeypatch, capsys):
    clear_configuration(monkeypatch)
    assert setup.setup() == 0
    assert setup.verify() == 2
    output = capsys.readouterr()
    assert "yoast-mcp-setup" in output.err
    assert "Traceback" not in output.err


def test_verify_valid_local_configuration(monkeypatch, capsys):
    monkeypatch.setattr(setup.Settings, "from_env", lambda: object())
    assert setup.verify() == 0
    assert "Vendor authentication has not been tested" in capsys.readouterr().out
