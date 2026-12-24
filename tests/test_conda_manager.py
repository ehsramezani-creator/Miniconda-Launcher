import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from conda_manager import (
    NO_WINDOW,
    CondaEnvironment,
    CondaError,
    CondaManager,
    CondaSnapshot,
    parse_environments,
    prefix_key,
)

ROOT = r"C:\Users\ehsra\miniconda3"
LAB = r"C:\Users\ehsra\miniconda3\envs\science"
WORK = r"D:\Work\envs\science"


def make_existing_checker(paths):
    allowed = {os.path.normcase(os.path.normpath(str(path))) for path in paths}

    def is_file(path):
        return os.path.normcase(os.path.normpath(str(path))) in allowed

    return is_file


def env(name, prefix, *, base=False, active=False, label=""):
    return CondaEnvironment(name=name, prefix=prefix, is_base=base, active=active, label=label)


def ok_snapshot(environments, executable=r"C:\Tools\conda.exe", info=None):
    return CondaSnapshot(
        ok=True,
        conda_executable=executable,
        info=info if info is not None else {"conda_version": "26.5.3"},
        environments=tuple(environments),
    )


class PrefixKeyTests(unittest.TestCase):
    def test_normalizes_redundant_segments(self):
        self.assertEqual(
            prefix_key(r"C:\Miniconda3\envs\..\envs\science"),
            prefix_key(r"C:\Miniconda3\envs\science"),
        )

    def test_mixed_separators_are_normalized(self):
        self.assertEqual(
            prefix_key("C:/Miniconda3\\envs\\science"),
            prefix_key(r"C:\Miniconda3\envs\science"),
        )

    @unittest.skipUnless(os.name == "nt", "Windows paths are case-insensitive")
    def test_case_insensitive_on_windows(self):
        self.assertEqual(
            prefix_key(r"C:\Miniconda3\envs\Science"),
            prefix_key(r"c:\miniconda3\envs\science"),
        )


class ParseEnvironmentsTests(unittest.TestCase):
    def test_empty_info_returns_empty_tuple(self):
        self.assertEqual(parse_environments({}), ())
        self.assertEqual(parse_environments({"envs": ["", 5, None]}), ())

    def test_modern_envs_details_dict(self):
        environments = parse_environments(
            {
                "root_prefix": ROOT,
                "active_prefix": LAB,
                "envs": [ROOT, LAB, WORK],
                "envs_details": {
                    ROOT: {"name": "base", "base": True, "active": False},
                    LAB: {"name": "science", "base": False, "active": False},
                    WORK: {"name": "science", "base": False, "active": False},
                },
            }
        )
        self.assertEqual(len(environments), 3)
        base, lab, work = environments
        self.assertEqual(base.name, "base")
        self.assertEqual(base.label, "base (root)")
        self.assertTrue(base.is_base)
        self.assertFalse(base.active)
        self.assertEqual(lab.prefix, LAB)
        self.assertEqual(lab.label, "science (miniconda3)")
        self.assertTrue(lab.active)
        self.assertEqual(work.prefix, WORK)
        self.assertEqual(work.label, "science (Work)")
        self.assertFalse(work.active)

    def test_active_prefix_is_authoritative_over_detail_flags(self):
        environments = parse_environments(
            {
                "root_prefix": ROOT,
                "active_prefix": ROOT,
                "envs": [ROOT, LAB],
                "envs_details": {
                    ROOT: {"name": "base", "base": True, "active": False},
                    LAB: {"name": "science", "active": True},
                },
            }
        )
        self.assertEqual([item.prefix for item in environments if item.active], [ROOT])

    def test_active_prefix_name_fallback(self):
        environments = parse_environments(
            {
                "root_prefix": ROOT,
                "active_prefix": None,
                "active_prefix_name": "science",
                "envs": [ROOT, LAB],
            }
        )
        self.assertEqual([item.prefix for item in environments if item.active], [LAB])

    def test_modern_envs_details_list(self):
        environments = parse_environments(
            {
                "root_prefix": ROOT,
                "active_prefix": LAB,
                "envs_details": [
                    {"prefix": ROOT, "name": "base"},
                    {"prefix": LAB, "name": "science"},
                ],
            }
        )
        self.assertEqual([item.prefix for item in environments], [ROOT, LAB])
        self.assertEqual([item.label for item in environments], ["base (root)", "science"])
        self.assertEqual(environments[1].name, "science")
        self.assertTrue(environments[1].active)

    def test_envs_details_dict_without_prefix_falls_back_to_key(self):
        environments = parse_environments(
            {
                "root_prefix": ROOT,
                "envs_details": {
                    ROOT: {"name": "base", "base": True},
                    r"C:\Custom\envs\data": {"name": "data", "active": True},
                },
            }
        )
        self.assertEqual([item.prefix for item in environments], [ROOT, r"C:\Custom\envs\data"])
        self.assertTrue(environments[1].active)

    def test_legacy_envs_list_uses_root_and_basenames(self):
        data_env = r"D:\envs\data"
        environments = parse_environments(
            {
                "root_prefix": ROOT,
                "active_prefix": data_env,
                "envs": [ROOT, LAB, data_env],
            }
        )
        self.assertEqual(
            [(item.name, item.label, item.active) for item in environments],
            [
                ("base", "base (root)", False),
                ("science", "science", False),
                ("data", "data", True),
            ],
        )
        self.assertTrue(environments[0].is_base)
        self.assertFalse(environments[1].is_base)

    def test_duplicate_names_with_identical_parents_use_full_prefix(self):
        first = r"C:\One\Shared\envs\science"
        second = r"D:\Two\Shared\envs\science"
        environments = parse_environments(
            {
                "root_prefix": ROOT,
                "envs": [ROOT, first, second],
                "envs_details": [
                    {"prefix": ROOT, "name": "base", "base": True},
                    {"prefix": first, "name": "science"},
                    {"prefix": second, "name": "science"},
                ],
            }
        )
        self.assertEqual(
            [item.label for item in environments],
            [
                "base (root)",
                f"science ({first})",
                f"science ({second})",
            ],
        )

    def test_duplicate_environment_in_envs_details_and_envs_is_deduped(self):
        environments = parse_environments(
            {
                "root_prefix": ROOT,
                "envs": [ROOT, LAB, LAB],
                "envs_details": [
                    {"prefix": ROOT, "name": "base"},
                    {"prefix": LAB, "name": "science", "active": True},
                ],
            }
        )
        self.assertEqual([item.prefix for item in environments], [ROOT, LAB])
        self.assertTrue(environments[1].active)

    def test_custom_label_is_preserved_by_dataclass(self):
        environment = CondaEnvironment(name="x", prefix="/x", label="custom")
        self.assertEqual(environment.label, "custom")


class FindCondaExecutableTests(unittest.TestCase):
    def test_conda_exe_wins_over_everything_else(self):
        explicit = r"C:\Explicit\conda.exe"
        root_exe = os.path.join(r"C:\Root", "Scripts", "conda.exe")
        path_exe = r"C:\Path\conda.exe"
        found = CondaManager.find_conda_executable(
            environ={"CONDA_EXE": explicit, "CONDA_ROOT": r"C:\Root"},
            which=lambda name: path_exe,
            is_file=make_existing_checker([explicit, root_exe, path_exe]),
        )
        self.assertEqual(found, explicit)

    def test_conda_root_candidate_precedes_path(self):
        root_exe = os.path.join(r"C:\PortableConda", "Scripts", "conda.exe")
        path_exe = r"C:\Path\conda.exe"
        found = CondaManager.find_conda_executable(
            environ={"CONDA_ROOT": r"C:\PortableConda"},
            which=lambda name: path_exe,
            is_file=make_existing_checker([root_exe, path_exe]),
        )
        self.assertEqual(found, root_exe)

    def test_path_used_when_other_candidates_do_not_exist(self):
        path_exe = r"C:\Path\conda.exe"
        calls = []

        def which(name):
            calls.append(name)
            return path_exe

        found = CondaManager.find_conda_executable(
            environ={"CONDA_EXE": r"C:\Stale\conda.exe", "CONDA_ROOT": r"C:\StaleRoot"},
            which=which,
            is_file=make_existing_checker([path_exe]),
        )
        self.assertEqual(found, path_exe)
        self.assertEqual(calls, ["conda"])

    def test_finds_per_user_miniconda(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            candidate = home / "miniconda3" / "Scripts" / "conda.exe"
            found = CondaManager.find_conda_executable(
                environ={"USERPROFILE": str(home)},
                which=lambda name: None,
                is_file=make_existing_checker([candidate]),
            )
            self.assertEqual(found, str(candidate))

    def test_finds_per_user_anaconda_and_local_installations(self):
        cases = [
            ("USERPROFILE", "home", Path("anaconda3")),
            ("USERPROFILE", "home", Path("Miniconda3")),
            ("LOCALAPPDATA", "local", Path("miniconda3")),
            ("LOCALAPPDATA", "local", Path("anaconda3")),
            (
                "LOCALAPPDATA",
                "local",
                Path("Continuum") / "anaconda3",
            ),
            ("PROGRAMDATA", "programdata", Path("miniconda3")),
            ("PROGRAMDATA", "programdata", Path("anaconda3")),
            ("ProgramFiles", "programfiles", Path("miniconda3")),
            ("ProgramFiles", "programfiles", Path("anaconda3")),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for env_key, dirname, relative_root in cases:
                with self.subTest(env_key=env_key, root=str(relative_root)):
                    install = base / dirname / relative_root
                    candidate = install / "Scripts" / "conda.exe"
                    environ = {env_key: str(base / dirname)}
                    found = CondaManager.find_conda_executable(
                        environ=environ,
                        which=lambda name: None,
                        is_file=make_existing_checker([candidate]),
                    )
                    self.assertIsNotNone(found)
                    self.assertEqual(
                        os.path.normcase(os.path.normpath(found)),
                        os.path.normcase(os.path.normpath(candidate)),
                    )

    def test_prefers_per_user_root_order_when_multiple_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            local = Path(tmp) / "local"
            profile_exe = home / "miniconda3" / "Scripts" / "conda.exe"
            local_exe = local / "miniconda3" / "Scripts" / "conda.exe"
            found = CondaManager.find_conda_executable(
                environ={"USERPROFILE": str(home), "LOCALAPPDATA": str(local)},
                which=lambda name: None,
                is_file=make_existing_checker([profile_exe, local_exe]),
            )
            self.assertEqual(found, str(profile_exe))

    def test_returns_none_when_nothing_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            found = CondaManager.find_conda_executable(
                environ={
                    "USERPROFILE": str(root / "home"),
                    "LOCALAPPDATA": str(root / "local"),
                    "PROGRAMDATA": str(root / "programdata"),
                    "ProgramFiles": str(root / "programfiles"),
                },
                which=lambda name: None,
                is_file=make_existing_checker([]),
            )
        self.assertIsNone(found)

    def test_defaults_use_real_environment_and_os_modules(self):
        with patch("conda_manager.os.environ", {"CONDA_EXE": r"C:\Chosen\conda.exe"}):
            found = CondaManager.find_conda_executable(
                which=lambda name: None,
                is_file=make_existing_checker([r"C:\Chosen\conda.exe"]),
            )
        self.assertEqual(found, r"C:\Chosen\conda.exe")


class CondaManagerSnapshotTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.conda_file = self.root / "conda.exe"
        self.conda_file.write_text("", encoding="utf-8")
        self.executable = str(self.conda_file)

    def test_query_snapshot_success_is_pure(self):
        info = {
            "root_prefix": ROOT,
            "active_prefix": LAB,
            "conda_version": "26.5.3",
            "python_version": "3.12.13.final.0",
            "envs": [ROOT, LAB],
            "envs_details": {
                ROOT: {"name": "base", "base": True, "active": False},
                LAB: {"name": "science", "active": True},
            },
        }
        completed = subprocess.CompletedProcess(["conda"], 0, stdout=json.dumps(info), stderr="")
        manager = CondaManager(conda_executable=self.executable)
        with patch.object(manager, "_run", return_value=completed) as run:
            snapshot = manager.query_snapshot()
        run.assert_called_once_with(self.executable, "info", "--json")
        self.assertTrue(snapshot.ok)
        self.assertEqual(snapshot.error, "")
        self.assertEqual(snapshot.conda_executable, self.executable)
        self.assertEqual(snapshot.info, info)
        self.assertEqual(snapshot.environments, parse_environments(info))
        self.assertEqual(snapshot.active_prefix, LAB)
        # Querying must not mutate the manager.
        self.assertEqual(manager.environments, [])
        self.assertEqual(manager.info, {})
        self.assertEqual(manager.selected_prefix, "")
        self.assertEqual(manager.last_error, "")

    def test_query_snapshot_can_auto_detect_without_mutating_manager(self):
        info = {"root_prefix": ROOT, "envs": [ROOT]}
        completed = subprocess.CompletedProcess(["conda"], 0, stdout=json.dumps(info), stderr="")
        with patch.object(CondaManager, "find_conda_executable", return_value=None):
            manager = CondaManager()
        with (
            patch.object(manager, "find_conda_executable", return_value=self.executable),
            patch.object(manager, "_run", return_value=completed),
        ):
            snapshot = manager.query_snapshot()
        self.assertTrue(snapshot.ok)
        self.assertEqual(snapshot.conda_executable, self.executable)
        self.assertIsNone(manager.conda_executable)
        self.assertEqual(manager.environments, [])

    def test_query_snapshot_reports_when_conda_is_not_found(self):
        with patch.object(CondaManager, "find_conda_executable", return_value=None):
            manager = CondaManager()
        with (
            patch.object(manager, "find_conda_executable", return_value=None),
            patch.object(manager, "_run") as run,
        ):
            snapshot = manager.query_snapshot()
        run.assert_not_called()
        self.assertFalse(snapshot.ok)
        self.assertIsNone(snapshot.conda_executable)
        self.assertIn("Conda was not found", snapshot.error)

    def test_query_snapshot_reports_missing_configured_executable(self):
        missing = str(self.root / "missing" / "conda.exe")
        manager = CondaManager(conda_executable=missing)
        with patch.object(manager, "_run") as run:
            snapshot = manager.query_snapshot()
        run.assert_not_called()
        self.assertFalse(snapshot.ok)
        self.assertEqual(snapshot.conda_executable, missing)
        self.assertIn("Configured Conda executable was not found", snapshot.error)
        self.assertIn(missing, snapshot.error)

    def test_query_snapshot_reports_clean_stderr_on_failure(self):
        manager = CondaManager(conda_executable=self.executable)
        completed = subprocess.CompletedProcess(
            ["conda"], 1, stdout="", stderr="  first line\n\nsecond line  \n"
        )
        with patch.object(manager, "_run", return_value=completed):
            snapshot = manager.query_snapshot()
        self.assertFalse(snapshot.ok)
        self.assertEqual(snapshot.error, "Conda info failed: first line second line")

    def test_query_snapshot_uses_stdout_or_unknown_when_stderr_empty(self):
        manager = CondaManager(conda_executable=self.executable)
        for stdout, stderr, expected in [
            ("", "", "Conda info failed: unknown error"),
            ("detail on stdout", "", "Conda info failed: detail on stdout"),
        ]:
            with self.subTest(stdout=stdout):
                completed = subprocess.CompletedProcess(["conda"], 2, stdout=stdout, stderr=stderr)
                with patch.object(manager, "_run", return_value=completed):
                    snapshot = manager.query_snapshot()
                self.assertFalse(snapshot.ok)
                self.assertEqual(snapshot.error, expected)

    def test_query_snapshot_rejects_invalid_json(self):
        manager = CondaManager(conda_executable=self.executable)
        completed = subprocess.CompletedProcess(["conda"], 0, stdout="not json", stderr="")
        with patch.object(manager, "_run", return_value=completed):
            snapshot = manager.query_snapshot()
        self.assertFalse(snapshot.ok)
        self.assertEqual(snapshot.error, "Conda returned invalid JSON information.")

    def test_query_snapshot_rejects_non_object_json(self):
        manager = CondaManager(conda_executable=self.executable)
        completed = subprocess.CompletedProcess(["conda"], 0, stdout="[1, 2, 3]", stderr="")
        with patch.object(manager, "_run", return_value=completed):
            snapshot = manager.query_snapshot()
        self.assertFalse(snapshot.ok)
        self.assertEqual(snapshot.error, "Conda returned an unexpected information format.")

    def test_clean_error_truncates_long_messages(self):
        manager = CondaManager(conda_executable=self.executable)
        message = ("x" * 1000) + "\n"
        completed = subprocess.CompletedProcess(["conda"], 1, stdout="", stderr=message)
        with patch.object(manager, "_run", return_value=completed):
            snapshot = manager.query_snapshot()
        self.assertFalse(snapshot.ok)
        self.assertLessEqual(len(snapshot.error), len("Conda info failed: ") + 700)
        self.assertTrue(snapshot.error.endswith("…"))

    def test_run_wraps_timeout(self):
        manager = CondaManager(conda_executable=self.executable, timeout=3)
        with (
            patch(
                "conda_manager.subprocess.run",
                side_effect=subprocess.TimeoutExpired(["conda"], 3),
            ),
            self.assertRaisesRegex(CondaError, "did not respond within 3 seconds"),
        ):
            manager.run("info", "--json")

    def test_run_wraps_os_error(self):
        manager = CondaManager(conda_executable=self.executable)
        with (
            patch("conda_manager.subprocess.run", side_effect=OSError("cannot execute")),
            self.assertRaisesRegex(CondaError, "Could not start Conda: cannot execute"),
        ):
            manager.run("info", "--json")

    def test_run_requires_configured_executable(self):
        with patch.object(CondaManager, "find_conda_executable", return_value=None):
            manager = CondaManager()
        with self.assertRaisesRegex(CondaError, "Conda was not found"):
            manager.run("info", "--json")

    def test_run_passes_expected_subprocess_options(self):
        manager = CondaManager(conda_executable=self.executable, timeout=12)
        completed = subprocess.CompletedProcess(["conda"], 0, stdout="{}", stderr="")
        with patch("conda_manager.subprocess.run", return_value=completed) as run:
            result = manager.run("info", "--json")
        self.assertIs(result, completed)
        args, kwargs = run.call_args
        self.assertEqual(args[0], [self.executable, "info", "--json"])
        self.assertTrue(kwargs["capture_output"])
        self.assertTrue(kwargs["text"])
        self.assertEqual(kwargs["encoding"], "utf-8")
        self.assertEqual(kwargs["errors"], "replace")
        self.assertEqual(kwargs["timeout"], 12)
        self.assertFalse(kwargs["check"])
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual(kwargs["creationflags"], NO_WINDOW)


class CondaManagerStateTests(unittest.TestCase):
    def setUp(self):
        self.first = env("base", ROOT, base=True)
        self.second = env("science", LAB)
        self.third = env("data", WORK)

    def manager(self):
        with patch.object(CondaManager, "find_conda_executable", return_value=r"C:\auto\conda.exe"):
            return CondaManager()

    def test_apply_snapshot_selects_first_when_nothing_is_active(self):
        manager = self.manager()
        self.assertTrue(manager.apply_snapshot(ok_snapshot([self.first, self.second])))
        self.assertEqual(manager.selected_prefix, self.first.prefix)
        self.assertEqual(manager.selected_environment, self.first)

    def test_apply_snapshot_prefers_active_then_preferred(self):
        active = env("science", LAB, active=True)
        manager = self.manager()
        manager.apply_snapshot(ok_snapshot([self.first, active]))
        self.assertEqual(manager.selected_prefix, active.prefix)
        self.assertEqual(manager.active_environment, active)

        preferred = self.third
        manager.apply_snapshot(
            ok_snapshot([self.first, self.second, preferred]),
            preferred_prefix=preferred.prefix.lower() if os.name == "nt" else preferred.prefix,
        )
        self.assertEqual(manager.selected_prefix, preferred.prefix)

    def test_apply_snapshot_preserves_selection_across_refresh(self):
        manager = self.manager()
        manager.apply_snapshot(
            ok_snapshot([self.first, self.second]), preferred_prefix=self.second.prefix
        )
        self.assertEqual(manager.selected_prefix, self.second.prefix)

        manager.apply_snapshot(
            ok_snapshot([self.first, self.second, self.third]),
            preferred_prefix=manager.selected_prefix,
        )
        self.assertEqual(manager.selected_prefix, self.second.prefix)

    def test_apply_snapshot_falls_back_when_preferred_disappears(self):
        manager = self.manager()
        manager.apply_snapshot(
            ok_snapshot([self.first, self.second]), preferred_prefix=self.second.prefix
        )
        manager.apply_snapshot(
            ok_snapshot([self.first, self.third], executable=r"C:\New\conda.exe"),
            preferred_prefix=manager.selected_prefix,
        )
        self.assertEqual(manager.selected_prefix, self.first.prefix)
        self.assertEqual(manager.conda_executable, r"C:\New\conda.exe")

    def test_apply_snapshot_keeps_previous_executable_when_snapshot_has_none(self):
        manager = self.manager()
        manager.apply_snapshot(ok_snapshot([self.first], executable=r"C:\Known\conda.exe"))
        manager.apply_snapshot(
            CondaSnapshot(
                ok=True,
                conda_executable=None,
                info={"conda_version": "2"},
                environments=(self.second,),
            )
        )
        self.assertEqual(manager.conda_executable, r"C:\Known\conda.exe")

    def test_apply_failed_snapshot_keeps_previous_data(self):
        manager = self.manager()
        manager.apply_snapshot(
            ok_snapshot(
                [self.first, self.second],
                executable=r"C:\Known\conda.exe",
                info={"conda_version": "1.0", "python_version": "3.12"},
            ),
            preferred_prefix=self.second.prefix,
        )
        self.assertTrue(manager.last_refresh_succeeded)

        result = manager.apply_snapshot(
            CondaSnapshot(
                ok=False,
                conda_executable=r"C:\Broken\conda.exe",
                error="Conda failed",
            )
        )
        self.assertFalse(result)
        self.assertFalse(manager.last_refresh_succeeded)
        self.assertEqual(manager.last_error, "Conda failed")
        self.assertEqual(manager.conda_executable, r"C:\Known\conda.exe")
        self.assertEqual(manager.environments, [self.first, self.second])
        self.assertEqual(manager.selected_prefix, self.second.prefix)
        self.assertEqual(manager.get_conda_version(), "1.0")

    def test_apply_failed_snapshot_without_message_uses_default(self):
        manager = self.manager()
        self.assertFalse(manager.apply_snapshot(CondaSnapshot(ok=False)))
        self.assertEqual(manager.last_error, "Conda refresh failed.")
        self.assertEqual(manager.environments, [])

    def test_successful_refresh_clears_previous_error(self):
        manager = self.manager()
        manager.apply_snapshot(CondaSnapshot(ok=False, error="transient"))
        self.assertTrue(
            manager.apply_snapshot(ok_snapshot([self.first], executable=r"C:\Good\conda.exe"))
        )
        self.assertEqual(manager.last_error, "")
        self.assertTrue(manager.last_refresh_succeeded)
        self.assertEqual(manager.environments, [self.first])

    def test_set_conda_executable_clears_state_only_when_changed(self):
        manager = self.manager()
        manager.apply_snapshot(
            ok_snapshot([self.first, self.second], executable=r"C:\Old\conda.exe"),
            preferred_prefix=self.second.prefix,
        )
        manager.last_error = "old error"

        self.assertTrue(manager.set_conda_executable(r"C:\New\conda.exe"))
        self.assertEqual(manager.conda_executable, r"C:\New\conda.exe")
        self.assertEqual(manager.environments, [])
        self.assertEqual(manager.info, {})
        self.assertEqual(manager.selected_prefix, "")
        self.assertEqual(manager.last_error, "")
        self.assertFalse(manager.last_refresh_succeeded)

        manager.info = {"conda_version": "1"}
        self.assertFalse(manager.set_conda_executable(r"C:\New\conda.exe"))
        self.assertEqual(manager.info, {"conda_version": "1"})

        self.assertTrue(manager.set_conda_executable(None))
        self.assertIsNone(manager.conda_executable)
        self.assertFalse(manager.set_conda_executable(""))

    def test_select_environment_updates_selection_and_validates(self):
        manager = self.manager()
        manager.apply_snapshot(ok_snapshot([self.first, self.second]))
        selected = manager.select_environment(self.second.prefix)
        self.assertEqual(selected, self.second)
        self.assertEqual(manager.selected_prefix, self.second.prefix)
        self.assertEqual(manager.selected_environment, self.second)
        with self.assertRaisesRegex(CondaError, "Environment was not found"):
            manager.select_environment(WORK)

    def test_environment_accessors_return_copies(self):
        manager = self.manager()
        manager.apply_snapshot(ok_snapshot([self.first, self.second]))
        listed = manager.get_environments()
        self.assertEqual(listed, [self.first, self.second])
        listed.clear()
        self.assertEqual(manager.get_environments(), [self.first, self.second])
        self.assertEqual(manager.get_active_environment(), None)

    def test_versions_come_from_info(self):
        manager = self.manager()
        manager.apply_snapshot(
            ok_snapshot(
                [self.first],
                info={"conda_version": "26.5.3", "python_version": "3.12.13.final.0"},
            )
        )
        self.assertEqual(manager.get_conda_version(), "26.5.3")
        self.assertEqual(manager.get_python_version(), "3.12.13.final.0")

    def test_refresh_applies_snapshot(self):
        manager = self.manager()
        snapshot = ok_snapshot([self.first, self.second])
        with patch.object(manager, "query_snapshot", return_value=snapshot):
            self.assertTrue(manager.refresh())
        self.assertEqual(manager.environments, [self.first, self.second])


if __name__ == "__main__":
    unittest.main()
