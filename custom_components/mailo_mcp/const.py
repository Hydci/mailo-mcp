"""Public MCP and OAuth paths."""
MCP = "/mailoconnect"
ROUTES = {
    MCP: {"GET", "POST", "DELETE"},
    MCP + "/authorize": {"GET", "POST"},
    MCP + "/confirm": {"GET", "POST"},
    MCP + "/register": {"POST"},
    MCP + "/token": {"POST"},
    "/.well-known/oauth-authorization-server" + MCP: {"GET"},
    "/.well-known/oauth-protected-resource" + MCP: {"GET"},
}
