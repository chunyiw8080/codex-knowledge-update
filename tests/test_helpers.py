import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

from vpn_helpers import dns_config, normalize_profile, write_manifest


class HelperTests(unittest.TestCase):
    def test_legacy_profile_preserves_inline_private_key(self):
        text = "client\nns-cert-type server\n<key>\nPRIVATE-DUMMY\n</key>\n"
        result = normalize_profile(text)
        self.assertIn("remote-cert-tls server\n", result)
        self.assertIn("<key>\nPRIVATE-DUMMY\n</key>\n", result)
        self.assertNotIn("ns-cert-type", result)

    def test_last_cipher_policy_is_preserved(self):
        result = normalize_profile("data-ciphers AES-256-CBC\ndata-ciphers AES-256-GCM\n")
        self.assertEqual(result, "data-ciphers AES-256-GCM\n")

    def test_dns_options_and_explicit_override(self):
        pushed = {"foreign_option_1": "dhcp-option DNS 10.1.2.3",
                  "foreign_option_2": "dhcp-option DOMAIN example.internal"}
        self.assertIn("nameserver 10.1.2.3", dns_config(pushed))
        result = dns_config(pushed, "10.4.5.6")
        self.assertIn("nameserver 10.4.5.6", result)
        self.assertNotIn("10.1.2.3", result)

    def test_invalid_dns_is_rejected(self):
        with self.assertRaises(ValueError):
            dns_config({"foreign_option_1": "dhcp-option DNS invalid;command"})
        self.assertIsNone(dns_config({}))

    def test_manifest_does_not_follow_external_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repository"
            root.mkdir()
            (root / "doc.md").write_text("document")
            (root / "external").symlink_to("/not/a/real/private/file")
            output = Path(directory) / "manifest.json"
            self.assertEqual(write_manifest(root, output, "a" * 40, "main", "cn"), 2)
            self.assertIn('"type": "symlink"', output.read_text())

    def test_manifest_records_selected_repository_url(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repository"
            root.mkdir()
            (root / "doc.md").write_text("example")
            output = Path(directory) / "manifest.json"
            selected = "git@git.example.com:team/docs.git"
            write_manifest(root, output, "a" * 40, "main", "cn", selected)
            self.assertEqual(json.loads(output.read_text())["repository"], selected)


if __name__ == "__main__":
    unittest.main()
