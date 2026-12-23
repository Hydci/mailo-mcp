"""Expose the Mailo MCP app through Home Assistant without external proxy changes."""
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.http import HomeAssistantView
from .bridge import MCP, ROUTES, forward
from aiohttp import web

DOMAIN = "mailo_mcp"


class MailoView(HomeAssistantView):
    url = MCP
    extra_urls = [p for p in ROUTES if p != MCP]
    name = "api:mailo_mcp"
    # ChatGPT authenticates against the app's own OAuth server, not HA users.
    requires_auth = False

    def __init__(self, hass):
        self.hass = hass
        self.enabled = False

    async def get(self, request):
        if not self.enabled:
            return web.Response(status=404)
        return await forward(request, async_get_clientsession(self.hass))

    post = get
    delete = get


async def async_setup_entry(hass, entry):
    if DOMAIN not in hass.data:
        view = MailoView(hass)
        hass.http.register_view(view)
        hass.data[DOMAIN] = view
    hass.data[DOMAIN].enabled = True
    return True


async def async_unload_entry(hass, entry):
    hass.data[DOMAIN].enabled = False
    return True
