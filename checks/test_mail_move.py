"""Regression tests for the native integration's UID MOVE operation."""
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, call, patch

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
            self.assertEqual(self.move(2070, "trash"), {"ok": True, "method": "uid_move"})
        self.inbox.assert_called_once_with(self.cfg, "INBOX", True)
        self.conn.capability.assert_called_once_with()
        fetch.assert_called_once_with(self.conn, 2070)
        self.conn.uid.assert_called_once_with("move", "2070", '"trash"')

    def test_move_capabilities_case_insensitive(self):
        self.conn.capability.return_value = ("OK", [b"IMAP4rev1", b"move UIDPLUS"])
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch"):
            self.assertEqual(self.move(2070, "Trash"), {"ok": True, "method": "uid_move"})
        self.conn.uid.assert_called_once_with("move", "2070", '"Trash"')

    def test_imap4rev2_includes_move(self):
        self.conn.capability.return_value = ("OK", [b"IMAP4rev2"])
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch"):
            self.assertEqual(self.move(2070, "trash"), {"ok": True, "method": "uid_move"})
        self.conn.uid.assert_called_once_with("move", "2070", '"trash"')

    def test_fallback_uidplus_targets_only_requested_uid(self):
        self.conn.capability.return_value = ("OK", [b"IMAP4rev1 UIDPLUS"])
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch") as fetch:
            result = self.move(2070, "trash")
        self.assertTrue(result["ok"])
        self.assertEqual(result["method"], "uid_copy_store_expunge")
        self.assertFalse(result["purge_pending"])
        fetch.assert_called_once_with(self.conn, 2070)
        self.assertEqual(self.conn.uid.call_args_list, [
            call("search", None, "UID", "2070", "DELETED"),
            call("copy", "2070", '"trash"'),
            call("store", "2070", "+FLAGS.SILENT", r"(\Deleted)"),
            call("expunge", "2070"),
        ])
        self.conn.expunge.assert_not_called()
        self.conn.close.assert_not_called()

    def test_without_uidplus_marks_source_but_never_globally_expunges(self):
        self.conn.capability.return_value = ("OK", [b"IMAP4rev1"])
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch"):
            result = self.move(2070, "trash")
        self.assertFalse(result["ok"])
        self.assertTrue(result["copy_confirmed"])
        self.assertTrue(result["source_marked_deleted"])
        self.assertTrue(result["purge_pending"])
        self.assertEqual(self.conn.uid.call_args_list, [
            call("search", None, "UID", "2070", "DELETED"),
            call("copy", "2070", '"trash"'),
            call("store", "2070", "+FLAGS.SILENT", r"(\Deleted)"),
        ])
        self.conn.expunge.assert_not_called()
        self.conn.close.assert_not_called()

    def test_copy_failure_never_changes_source(self):
        self.conn.capability.return_value = ("OK", [b"IMAP4rev1 UIDPLUS"])
        self.conn.uid.side_effect = [("OK", [b""]), ("NO", [b"Copy refused"])]
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch"):
            with self.assertRaisesRegex(ValueError, "non confirmée"):
                self.move(2070, "trash")
        self.assertEqual(self.conn.uid.call_args_list, [
            call("search", None, "UID", "2070", "DELETED"),
            call("copy", "2070", '"trash"'),
        ])

    def test_store_failure_reports_copy_but_never_expunges(self):
        self.conn.capability.return_value = ("OK", [b"IMAP4rev1 UIDPLUS"])
        self.conn.uid.side_effect = [("OK", [b""]), ("OK", [None]), ("NO", [b"Store refused"])]
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch"):
            result = self.move(2070, "trash")
        self.assertFalse(result["ok"])
        self.assertTrue(result["copy_confirmed"])
        self.assertIsNone(result["source_marked_deleted"])
        self.assertEqual(self.conn.uid.call_count, 3)
        self.conn.expunge.assert_not_called()

    def test_targeted_expunge_failure_never_globally_expunges(self):
        self.conn.capability.return_value = ("OK", [b"IMAP4rev1 UIDPLUS"])
        self.conn.uid.side_effect = [
            ("OK", [b""]), ("OK", [None]), ("OK", [None]), ("NO", [b"Expunge refused"]),
        ]
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch"):
            result = self.move(2070, "trash")
        self.assertFalse(result["ok"])
        self.assertTrue(result["purge_pending"])
        self.assertEqual(self.conn.uid.call_count, 4)
        self.conn.expunge.assert_not_called()

    def test_previously_deleted_source_is_not_copied_again(self):
        self.conn.capability.return_value = ("OK", [b"IMAP4rev1 UIDPLUS"])
        self.conn.uid.return_value = ("OK", [b"2070"])
        with patch.object(mail, "inbox", self.inbox), patch.object(mail, "fetch"):
            with self.assertRaisesRegex(ValueError, "déjà marqué supprimé"):
                self.move(2070, "trash")
        self.conn.uid.assert_called_once_with("search", None, "UID", "2070", "DELETED")

    def test_same_folder_rejected_before_connection(self):
        with patch.object(mail, "inbox", self.inbox):
            with self.assertRaisesRegex(ValueError, "identique"):
                self.move(2070, "inbox")
        self.inbox.assert_not_called()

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
