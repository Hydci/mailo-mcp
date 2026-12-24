"""Mailo MCP, served directly by Home Assistant."""
from aiohttp import web
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.http import HomeAssistantView
from homeassistant.helpers.storage import Store
from .bridge import MCP, ROUTES, forward
from .endpoint import Endpoint

DOMAIN = "mailo_mcp"


class MailoView(HomeAssistantView):
    url = MCP
    extra_urls = [p for p in ROUTES if p != MCP]
    name = "api:mailo_mcp"
    requires_auth = False  # Endpoint validates Mailo-specific OAuth credentials.

    def __init__(self, hass):
        self.hass = hass
        self.enabled = False
        self.endpoint = None

    async def get(self, request):
        if not self.enabled:
            return web.Response(status=404)
        if self.endpoint:
            return await self.endpoint.handle(request)
        # Only existing 0.1.1 entries have empty data, until reconfigured.
        return await forward(request, async_get_clientsession(self.hass))

    post = get
    delete = get


def storage(hass, entry):
    return Store(hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True)


async def async_setup_entry(hass, entry):
    if DOMAIN not in hass.data:
        view = MailoView(hass)
        hass.http.register_view(view)
        hass.data[DOMAIN] = view
    view = hass.data[DOMAIN]
    if entry.data:
        store = storage(hass, entry)
        data = await store.async_load()
        if not data or data.get("generation") != entry.data["generation"]:
            data = {"generation": entry.data["generation"]}
            await store.async_save(data)
        view.endpoint = Endpoint(entry.data, hass.async_add_executor_job, data, store.async_save)
    view.enabled = True
    return True


async def async_unload_entry(hass, entry):
    view = hass.data[DOMAIN]
    view.enabled = False
    if view.endpoint:
        view.endpoint.active = False
        async with view.endpoint.lock:
            view.endpoint = None
    return True


async def async_remove_entry(hass, entry):
    await storage(hass, entry).async_remove()
