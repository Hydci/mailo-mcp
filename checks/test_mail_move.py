"""Regression tests for the native integration's UID MOVE operation."""
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

package = types.ModuleType("mailo_move_test")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/mailo_mcp")]
sys.modules[package.__name__] = package
from mailo_move_test import mail


class MailMoveTests(unittest.TestCase):
    def setUp(self):
        self.conn = MagicMock()
        self.conn.capabilities = ("IMAP4REV1", "MOVE")
        self.conn.capability.return_value = ("OK", [b"IMAP4rev1 MOVE UIDPLUS"])
        self.conn.uid.return_value = ("OK", [None])
        self.inbox = MagicMock()
        self.inbox.return_value.__enter__.return_value = self.conn
        self.cfg = {"write": True}
        self.move = mail.register(self.cfg)["mail_move"][0]

    def test_move_refreshes_capabilities_and_targets_one_uid(self):
        # The cached pre-login capabilities can omit MOVE.
        self.conn.capabilities = ("IMAP4REV1",)
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch") as fetch:
            self.assertEqual(self.move(2070, "trash"), {"ok": True})
        self.inbox.assert_called_once_with(self.cfg, "INBOX", True)
        self.conn.capability.assert_called_once_with()
        fetch.assert_called_once_with(self.conn, 2070)
        self.conn.uid.assert_called_once_with("move", "2070", '"trash"')

    def test_move_capabilities_case_insensitive(self):
        self.conn.capability.return_value = ("OK", [b"IMAP4rev1", b"move UIDPLUS"])
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch"):
            self.assertEqual(self.move(2070, "Trash"), {"ok": True})
        self.conn.uid.assert_called_once_with("move", "2070", '"Trash"')

    def test_imap4rev2_includes_move(self):
        self.conn.capability.return_value = ("OK", [b"IMAP4rev2"])
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch"):
            self.assertEqual(self.move(2070, "trash"), {"ok": True})
        self.conn.uid.assert_called_once_with("move", "2070", '"trash"')

    def test_missing_move_never_deletes_or_copies(self):
        self.conn.capability.return_value = ("OK", [b"IMAP4rev1 UIDPLUS"])
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch") as fetch:
            with self.assertRaisesRegex(ValueError, "ne propose pas IMAP MOVE"):
                self.move(2070, "trash")
        fetch.assert_not_called()
        self.conn.uid.assert_not_called()
        self.conn.expunge.assert_not_called()

    def test_failed_move_does_not_claim_success(self):
        self.conn.uid.return_value = ("NO", [b"Mailbox refused"])
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch"):
            with self.assertRaisesRegex(ValueError, "non confirmée"):
                self.move(2070, "trash")
        self.conn.uid.assert_called_once_with("move", "2070", '"trash"')

    def test_read_only_config_hides_move(self):
        self.assertNotIn("mail_move", mail.register({"write": False}))


if __name__ == "__main__":
    unittest.main()
