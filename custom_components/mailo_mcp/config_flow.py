"""Account validation and private pairing in Home Assistant."""
import secrets
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from . import DOMAIN, mail
from .bridge import MCP
from .endpoint import origin


async def account(flow, step, user_input, current):
    errors = {}
    if user_input is not None:
        try:
            cfg = dict(user_input)
            cfg["email"] = mail.address(cfg["email"].strip())
            cfg["origin"] = origin(cfg["origin"])
            if not cfg["password"] or not cfg["password"].isprintable():
                raise ValueError()
        except ValueError:
            errors["base"] = "invalid"
        else:
            try:
                await flow.hass.async_add_executor_job(mail.verify, cfg)
            except Exception:
                errors["base"] = "cannot_connect"
            else:
                cfg["generation"] = secrets.token_hex(16)
                return cfg
    values = user_input or current
    return flow.async_show_form(step_id=step, errors=errors, data_schema=vol.Schema({
        vol.Required("email", default=values.get("email", "")): str,
        vol.Required("password"): selector.TextSelector(selector.TextSelectorConfig(
            type=selector.TextSelectorType.PASSWORD)),
        vol.Required("origin", default=values.get("origin", flow.hass.config.external_url or "")): str,
        vol.Required("write", default=values.get("write", False)): bool,
    }))


class MailoFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return Options()

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        result = await account(self, "user", user_input, {})
        if "generation" not in result:
            return result
        return self.async_create_entry(title="Mailo MCP", data=result)


class Options(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if not self.config_entry.data:
            return await self.async_step_account()
        return self.async_show_menu(step_id="init", menu_options=["pair", "account", "revoke"])

    async def async_step_account(self, user_input=None):
        entry = self.config_entry
        result = await account(self, "account", user_input, entry.data)
        if "generation" not in result:
            return result
        self.hass.config_entries.async_update_entry(entry, data=result)
        await self.hass.config_entries.async_reload(entry.entry_id)
        return self.async_create_entry(title="", data={})

    async def async_step_pair(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data={})
        service = self.hass.data[DOMAIN].endpoint
        if not service:
            return self.async_abort(reason="unavailable")
        return self.async_show_form(step_id="pair", data_schema=vol.Schema({}),
            description_placeholders={"url": self.config_entry.data["origin"] + MCP,
                                      "pin": service.pairing()})

    async def async_step_revoke(self, user_input=None):
        if user_input is None:
            return self.async_show_form(step_id="revoke", data_schema=vol.Schema({}))
        service = self.hass.data[DOMAIN].endpoint
        if not service:
            return self.async_abort(reason="unavailable")
        await service.revoke()
        return self.async_create_entry(title="", data={})
