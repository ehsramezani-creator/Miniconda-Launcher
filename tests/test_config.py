import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from config import (
    MAX_RECENT_FOLDERS,
    AppSettings,
    add_recent_folder,
    config_dir,
    load_settings,
    log_dir,
    save_settings,
    settings_path,
)


class ConfigTests(unittest.TestCase):
    def test_missing_file_returns_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = load_settings(Path(tmp) / "missing" / "settings.json")
        self.assertEqual(settings, AppSettings())
        self.assertEqual(settings.theme, "light")
        self.assertEqual(settings.recent_folders, [])

    def test_round_trip_creates_parent_and_leaves_no_temp_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "settings.json"
            original = AppSettings(
                conda_executable=r"C:\Miniconda3\Scripts\conda.exe",
                project_folder=r"C:\Work\Project",
                recent_folders=[r"C:\Work\Project", r"C:\Work\Other"],
                selected_prefix=r"C:\Miniconda3\envs\science",
                theme="dark",
                window_geometry="1140x720+10+20",
            )
            self.assertTrue(save_settings(original, path))
            self.assertTrue(path.is_file())
            self.assertFalse(path.with_name("settings.json.tmp").exists())

            loaded = load_settings(path)
        self.assertEqual(loaded, original)

    def test_corrupt_or_non_object_json_returns_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            for index, text in enumerate(["{not json", "[]", '"hello"', ""]):
                path = Path(tmp) / f"bad-{index}.json"
                path.write_text(text, encoding="utf-8")
                self.assertEqual(load_settings(path), AppSettings())

    def test_coerces_invalid_fields_and_deduplicates_recent_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(
                """{
                    "conda_executable": 5,
                    "project_folder": "C:/Work",
                    "recent_folders": ["C:/Work", "C:/Work", 7, "", "D:/Other"],
                    "selected_prefix": null,
                    "theme": "neon",
                    "window_geometry": []
                }""",
                encoding="utf-8",
            )
            loaded = load_settings(path)
        self.assertEqual(loaded.conda_executable, "")
        self.assertEqual(loaded.project_folder, "C:/Work")
        self.assertEqual(
            loaded.recent_folders,
            [os.path.normpath("C:/Work"), os.path.normpath("D:/Other")],
        )
        self.assertEqual(loaded.selected_prefix, "")
        self.assertEqual(loaded.theme, "light")
        self.assertEqual(loaded.window_geometry, "")

    def test_dark_theme_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            save_settings(AppSettings(theme="dark"), path)
            self.assertEqual(load_settings(path).theme, "dark")

    def test_add_recent_folder_moves_existing_entry_to_front(self):
        folders = [r"C:\First", r"C:\Second", r"C:\Third"]
        self.assertEqual(
            add_recent_folder(folders, r"C:\Second"),
            [r"C:\Second", r"C:\First", r"C:\Third"],
        )
        # The original list is not mutated.
        self.assertEqual(folders, [r"C:\First", r"C:\Second", r"C:\Third"])

    def test_add_recent_folder_is_case_insensitive_on_windows(self):
        if os.name != "nt":
            self.skipTest("Path case-insensitivity is Windows-specific")
        self.assertEqual(
            add_recent_folder([r"C:\Work\Project"], r"c:\work\project"),
            [r"c:\work\project"],
        )

    def test_add_recent_folder_respects_limit(self):
        folders = [rf"C:\Work\project-{index}" for index in range(MAX_RECENT_FOLDERS)]
        result = add_recent_folder(folders, r"C:\Work\new")
        self.assertEqual(len(result), MAX_RECENT_FOLDERS)
        self.assertEqual(result[0], r"C:\Work\new")
        self.assertNotIn(folders[-1], result)

        many = [rf"C:\Work\project-{index}" for index in range(12)]
        limited = add_recent_folder(many, r"C:\Work\latest")
        self.assertEqual(len(limited), MAX_RECENT_FOLDERS)
        self.assertEqual(limited[0], r"C:\Work\latest")
        self.assertEqual(limited[-1], r"C:\Work\project-6")

    def test_remember_folder_updates_project_and_recent(self):
        settings = AppSettings(recent_folders=[r"C:\Old"])
        settings.remember_folder(r"C:\New")
        self.assertEqual(settings.project_folder, r"C:\New")
        self.assertEqual(settings.recent_folders, [r"C:\New", r"C:\Old"])

    def test_save_failure_returns_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "blocker"
            blocker.write_text("not a directory", encoding="utf-8")
            self.assertFalse(save_settings(AppSettings(), blocker / "settings.json"))

    def test_locations_respect_environment_variables(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"APPDATA": str(Path(tmp) / "roaming"), "LOCALAPPDATA": str(Path(tmp) / "local")}
            with patch.dict(os.environ, env):
                self.assertEqual(config_dir(), Path(tmp) / "roaming" / "MinicondaLauncher")
                self.assertEqual(settings_path(), config_dir() / "settings.json")
                self.assertEqual(log_dir(), Path(tmp) / "local" / "MinicondaLauncher" / "logs")


if __name__ == "__main__":
    unittest.main()
