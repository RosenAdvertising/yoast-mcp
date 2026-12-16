"""The one error type whose text this server may return to a caller."""

from mcp.server.mcpserver.exceptions import ToolError


class SafeToolError(ToolError):
    """A tool failure whose message this server wrote.

    The text is fixed wording from this package. It never holds a caller's value, a
    tool name supplied by the peer, vendor text or an SDK message, so the error
    boundary returns it as written. A plain ``ToolError`` gets no such trust and is
    replaced with a fixed message.
    """
