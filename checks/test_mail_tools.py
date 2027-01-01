"""Tests for Sent copies, flags, and optional RPC arguments."""
import asyncio
import json
import sys
import types
import unittest
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import MagicMock, call, patch

package = types.ModuleType("mailo_tools_test")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/mailo_mcp")]
sys.modules[package.__name__] = package
from mailo_tools_test import mail, rpc


class MailToolsTests(unittest.TestCase):
    def setUp(self):
        self.cfg = {"email": "sender@example.org", "write": True}
        self.conn = MagicMock()
        self.conn.list.return_value = ("OK", [b'(\\HasNoChildren) "/" "INBOX"',
                                              b'(\\HasNoChildren \\Sent) "/" "Sent Items"'])
        self.conn.select.return_value = ("OK", [b"0"])
        self.conn.append.return_value = ("OK", [b"APPEND completed"])
        self.conn.uid.return_value = ("OK", [b""])
        self.inbox = MagicMock()
        self.inbox.return_value.__enter__.return_value = self.conn
        self.tools = {name: pair[0] for name, pair in mail.register(self.cfg).items()}

    def test_sent_copy_preserves_message_id_and_body(self):
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "send") as send:
            result = self.tools["mail_send"]("recipient@example.org", "Test", "Bonjour")
        self.assertTrue(result["accepted_by_smtp"])
        self.assertTrue(result["saved_to_sent"])
        self.assertEqual(result["sent_folder"], "Sent Items")
        self.conn.select.assert_called_once_with('"Sent Items"', readonly=False)
        sent = send.call_args.args[1]
        folder, flags, date, data = self.conn.append.call_args.args
        self.assertEqual(folder, '"Sent Items"')
        self.assertEqual(flags, r"(\Seen)")
        copy = BytesParser(policy=policy.default).parsebytes(data)
        self.assertEqual(copy["Message-ID"], result["message_id"])
        self.assertEqual(copy["Message-ID"], sent["Message-ID"])
        self.assertEqual(copy["Subject"], "Test")
        self.assertEqual(copy.get_content().strip(), "Bonjour")

    def test_send_plain_by_default(self):
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "send") as send:
            result = self.tools["mail_send"]("recipient@example.org", "Test", "Bonjour")
        self.assertFalse(result["html"])
        sent = send.call_args.args[1]
        self.assertEqual(sent.get_content_type(), "text/plain")
        self.assertEqual(sent.get_content().strip(), "Bonjour")

    def test_send_html_builds_multipart_alternative(self):
        body = "<p><b>Bonjour</b></p><ul><li>Un</li><li>Deux</li></ul>"
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "send") as send:
            result = self.tools["mail_send"]("recipient@example.org", "Test", body, html=True)
        self.assertTrue(result["accepted_by_smtp"])
        self.assertTrue(result["html"])
        sent = send.call_args.args[1]
        self.assertTrue(sent.is_multipart())
        self.assertEqual(sent.get_content_type(), "multipart/alternative")
        html_part = sent.get_body(preferencelist=("html",))
        plain_part = sent.get_body(preferencelist=("plain",))
        self.assertEqual(html_part.get_content().strip(), body)
        plain = plain_part.get_content()
        self.assertIn("Bonjour", plain)
        self.assertIn("• Un", plain)
        self.assertIn("• Deux", plain)

    def test_html_sent_copy_keeps_both_parts(self):
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "send"):
            result = self.tools["mail_send"]("recipient@example.org", "Test",
                                             "<p>Bonjour</p>", html=True)
        folder, flags, date, data = self.conn.append.call_args.args
        copy = BytesParser(policy=policy.default).parsebytes(data)
        self.assertEqual(copy.get_content_type(), "multipart/alternative")
        self.assertIsNotNone(copy.get_body(preferencelist=("html",)))
        self.assertIsNotNone(copy.get_body(preferencelist=("plain",)))
        self.assertEqual(copy["Message-ID"], result["message_id"])

    def test_plain_from_html_is_readable(self):
        text = mail.plain_from_html("<p>A</p><p>B<br/>C</p><p>Foie &amp; gras</p>")
        self.assertEqual(text, "A\n\nB\nC\n\nFoie & gras")
        self.assertEqual(mail.plain_from_html(""), "")

    def test_html_is_optional_in_schema(self):
        fn, hints = mail.register(self.cfg)["mail_send"]
        schema = rpc.describe("mail_send", fn, hints)["inputSchema"]
        self.assertNotIn("html", schema["required"])
        self.assertEqual(schema["properties"]["html"]["type"], "boolean")

    def test_sent_folder_fallback_and_no_duplicate(self):
        self.conn.list.return_value = ("OK", [b'(\\HasNoChildren) "/" "sent"'])
        self.conn.uid.return_value = ("OK", [b"42"])
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "send"):
            result = self.tools["mail_send"]("recipient@example.org", "Test", "Bonjour")
        self.assertEqual(result["sent_folder"], "sent")
        self.assertTrue(result["saved_to_sent"])
        self.conn.append.assert_not_called()

    def test_append_failure_does_not_resend(self):
        self.conn.append.return_value = ("NO", [b"Quota exceeded"])
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "send") as send:
            result = self.tools["mail_send"]("recipient@example.org", "Test", "Bonjour")
        send.assert_called_once()
        self.assertTrue(result["accepted_by_smtp"])
        self.assertFalse(result["saved_to_sent"])
        self.assertIn("Ne renvoyez pas", result["warning"])

    def test_smtp_failure_does_not_save_unaccepted_message(self):
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "send", side_effect=ValueError()):
            with self.assertRaises(ValueError):
                self.tools["mail_send"]("recipient@example.org", "Test", "Bonjour")
        self.inbox.assert_not_called()
        self.conn.append.assert_not_called()

    def test_missing_sent_folder_never_appends_elsewhere(self):
        self.conn.list.return_value = ("OK", [b'(\\HasNoChildren) "/" "INBOX"'])
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "send"):
            result = self.tools["mail_send"]("recipient@example.org", "Test", "Bonjour")
        self.assertTrue(result["accepted_by_smtp"])
        self.assertFalse(result["saved_to_sent"])
        self.conn.append.assert_not_called()

    def test_folder_listing_with_space_and_escaped_quote(self):
        self.conn.list.return_value = ("OK", [
            b'(\\HasNoChildren) "/" "INBOX"', b'(\\Sent) "/" "Sent Items"',
            b'() "/" "A \\"quoted\\" folder"'])
        with patch.object(mail, "inbox", self.inbox):
            result = self.tools["mail_list_mailboxes"]()
        self.assertEqual(result["folders"], ["INBOX", "Sent Items", 'A "quoted" folder'])

    def test_star_only_does_not_mark_read(self):
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch"):
            result = self.tools["mail_mark"](42, folder="Archive", flagged=True)
        self.assertEqual(result, {"ok": True, "flagged": True})
        self.inbox.assert_called_once_with(self.cfg, "Archive", True)
        self.conn.uid.assert_called_once_with("store", "42", "+FLAGS.SILENT", r"(\Flagged)")

    def test_remove_star_only(self):
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch"):
            result = self.tools["mail_mark"](42, flagged=False)
        self.assertEqual(result, {"ok": True, "flagged": False})
        self.conn.uid.assert_called_once_with("store", "42", "-FLAGS.SILENT", r"(\Flagged)")

    def test_mark_read_unread_existing_and_both_flags(self):
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch"):
            self.tools["mail_mark"](42, True)
            self.tools["mail_mark"](42, False, flagged=True)
        self.assertEqual(self.conn.uid.call_args_list, [
            call("store", "42", "+FLAGS.SILENT", r"(\Seen)"),
            call("store", "42", "+FLAGS.SILENT", r"(\Flagged)"),
            call("store", "42", "-FLAGS.SILENT", r"(\Seen)")])

    def test_search_only_favorites_reads_metadata_not_message_text(self):
        raw = b"Subject: FLAGGED? test\r\nFrom: a@example.org\r\n\r\n"
        self.conn.uid.side_effect = [
            ("OK", [b"41 42"]),
            ("OK", [(b"2 (UID 42 BODY[HEADER.FIELDS (SUBJECT)] {100}", raw), b" FLAGS (\\Flagged))"]),
            ("OK", [(b"1 (UID 41 FLAGS (\\Seen \\Flagged) BODY[HEADER.FIELDS (SUBJECT)] {100}", raw), b")"])]
        with patch.object(mail, "inbox", self.inbox):
            result = self.tools["mail_search"](folder="Archive", flagged=True)
        self.inbox.assert_called_once_with(self.cfg, "Archive")
        self.assertEqual(self.conn.uid.call_args_list[0], call("search", None, "ALL", "FLAGGED"))
        self.assertEqual([x["uid"] for x in result["messages"]], [42, 41])
        self.assertEqual([(x["read"], x["flagged"]) for x in result["messages"]], [(False, True), (True, True)])
        self.assertIn("BODY.PEEK", self.conn.uid.call_args_list[1].args[2])

    def test_message_body_cannot_fake_flags(self):
        raw = b"Subject: Fake FLAGS (\\Seen \\Flagged)\r\n\r\n"
        self.conn.uid.return_value = ("OK", [(b"1 (UID 42 BODY[HEADER] {40}", raw), b" FLAGS ())"])
        msg, flags = mail.fetch(self.conn, 42, with_flags=True)
        self.assertFalse(mail.intro(msg, 42, flags)["flagged"])
        self.assertFalse(mail.intro(msg, 42, flags)["read"])

    def test_read_only_config_cannot_write(self):
        tools = mail.register({"write": False})
        self.assertNotIn("mail_mark", tools)
        self.assertNotIn("mail_send", tools)
        self.assertNotIn("mail_move", tools)
        self.assertIn("mail_search", tools)


class RPCArgumentTests(unittest.IsolatedAsyncioTestCase):
    async def test_optional_filters_and_flags_are_not_dropped(self):
        async def execute(fn, *args):
            return fn(*args)

        def sample_search(query: str = "", folder: str = "INBOX", unread: bool = False,
                          limit: int = 10, flagged: bool = False):
            return {"folder": folder, "limit": limit, "flagged": flagged}

        def sample_mark(uid: int, read: bool = None, folder: str = "INBOX", flagged: bool = None):
            return {"uid": uid, "read": read, "folder": folder, "flagged": flagged}

        service = rpc.RPC({}, execute)
        service.tools = {"search": (sample_search, {}), "mark": (sample_mark, {})}
        request = types.SimpleNamespace(method="POST", content_type="application/json")

        async def call_tool(name, arguments):
            reply = await service.handle(request, json.dumps({
                "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": name, "arguments": arguments}}))
            return json.loads(reply.text)["result"]["structuredContent"]

        self.assertEqual(await call_tool("search", {"folder": "trash", "limit": 1, "flagged": True}),
                         {"folder": "trash", "limit": 1, "flagged": True})
        self.assertEqual(await call_tool("mark", {"uid": 42, "flagged": True}),
                         {"uid": 42, "read": None, "folder": "INBOX", "flagged": True})
        schema = rpc.describe("mark", sample_mark, {})["inputSchema"]
        self.assertEqual(schema["required"], ["uid"])
        self.assertNotIn("default", schema["properties"]["flagged"])


if __name__ == "__main__":
    unittest.main()
