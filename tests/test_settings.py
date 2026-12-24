"""Exercise the v2 environment contract without network access or real credentials."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dotenv import dotenv_values

from backend import log
from backend.settings import database_login, load_settings


class Settings(unittest.TestCase):
    def test_example_has_no_keys_and_defaults_to_local(self):
        env = dotenv_values(Path(__file__).resolve().parents[1] / ".env.example")
        self.assertEqual({k for k, v in env.items() if v}, {"MODEL"})
        self.assertFalse(any(database_login(env).values()))

    def test_partial_cloud_config_stops_startup(self):
        for key in (
            "SUPABASE_URL",
            "SUPABASE_SECRET_KEY",
            "SUPABASE_DB_HOST",
            "SUPABASE_DB_USER",
            "SUPABASE_DB_PASSWORD",
            "WIZARD_DATABASE_ENV",
        ):
            with (
                self.subTest(key=key),
                self.assertRaisesRegex(RuntimeError, "SUPABASE_DB_HOST"),
            ):
                database_login({key: "example"})

    @patch.dict(os.environ, {}, clear=True)
    def test_single_file_preserves_literals_and_shell_overrides(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".env").write_text(
                "SUPABASE_DB_HOST=host\nSUPABASE_DB_USER=user\n"
                "SUPABASE_DB_PASSWORD='test@${VARIABLE}#'\n"
                "OPENROUTER_API_KEY=test\nGEMINI_API_KEY=other\n"
            )
            os.environ["SUPABASE_DB_USER"] = "shell"
            self.assertEqual(
                load_settings(root),
                {"host": "host", "user": "shell", "password": "test@${VARIABLE}#"},
            )
            self.assertEqual(os.getenv("OPENROUTER_API_KEY"), "test")
            self.assertEqual(os.getenv("GEMINI_API_KEY"), "other")

    @patch.dict(os.environ, {}, clear=True)
    def test_previous_mac_split_files_and_missing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            primary, private = root / "local.env", root / "private.env"
            primary.write_text("MODEL=example\n")
            os.environ.update(WIZARD_ENV=str(primary), WIZARD_DATABASE_ENV=str(private))
            with self.assertRaisesRegex(RuntimeError, "missing"):
                load_settings(root)
            private.write_text(
                "SUPABASE_DB_HOST=host\nSUPABASE_DB_USER=user\nSUPABASE_DB_PASSWORD=pw\n"
            )
            self.assertEqual(load_settings(root)["host"], "host")
            self.assertEqual(os.getenv("MODEL"), "example")

    def test_provider_keys_are_redacted(self):
        for prefix in ("AQ.", "sb_secret_", "sb_publishable_", "sk-or-v1-"):
            self.assertEqual(log.safe(prefix + "x" * 20), "[hidden]")
