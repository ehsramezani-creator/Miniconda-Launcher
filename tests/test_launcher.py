import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import launcher as launcher_module
from conda_manager import CondaEnvironment
from launcher import (
    PROGRAM_BY_KEY,
    PROGRAMS,
    Launcher,
    LauncherError,
    ProgramState,
)


class FakeProcess:
    def __init__(self, returncode=None, pid=4000):
        self.returncode = returncode
        self.pid = pid
        self.terminated = False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        if self.returncode is None:
            self.returncode = 1


class LauncherTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.folder = self.root / "project"
        self.folder.mkdir()
        self.logs = self.root / "logs"

        self.conda_root = self.root / "miniconda"
        self.conda_exe, self.hook = self._create_conda(self.conda_root)

        self.env_dir = self.conda_root / "envs" / "science"
        self.env_dir.mkdir(parents=True)
        self.environment = CondaEnvironment(
            name="science", prefix=str(self.env_dir), label="science"
        )
        self.launcher_refs = []

    def _create_conda(self, root, *, hook=True):
        scripts = root / "Scripts"
        scripts.mkdir(parents=True, exist_ok=True)
        conda_exe = scripts / "conda.exe"
        conda_exe.write_text("", encoding="utf-8")
        hook_path = root / "shell" / "condabin" / "conda-hook.ps1"
        if hook:
            hook_path.parent.mkdir(parents=True, exist_ok=True)
            hook_path.write_text("# conda hook", encoding="utf-8")
        return conda_exe, hook_path

    def make_launcher(self, *, conda=True, environment=True, folder=None):
        launcher = Launcher(
            str(self.conda_exe) if conda else None,
            log_dir=self.logs,
            folder=folder if folder is not None else self.folder,
        )
        if environment:
            launcher.set_environment(self.environment)
        self.launcher_refs.append(launcher)
        self.addCleanup(launcher.shutdown)
        return launcher

    def make_env(self, name, *, scripts=()):
        prefix = self.conda_root / "envs" / name
        scripts_dir = prefix / "Scripts"
        scripts_dir.mkdir(parents=True, exist_ok=True)
        for script in scripts:
            (scripts_dir / script).write_text("", encoding="utf-8")
        return CondaEnvironment(name=name, prefix=str(prefix), label=name)

    def start(self, launcher, key, process):
        with patch.object(launcher_module.subprocess, "Popen", return_value=process) as popen:
            managed = launcher.launch(key)
        return managed, popen


class ProgramCatalogTests(unittest.TestCase):
    def test_programs_are_declared_once_with_expected_keys(self):
        keys = [spec.key for spec in PROGRAMS]
        self.assertEqual(keys, ["jupyterlab", "notebook", "vscode", "powershell"])
        self.assertEqual(set(PROGRAM_BY_KEY), set(keys))
        for spec in PROGRAMS:
            self.assertEqual(PROGRAM_BY_KEY[spec.key], spec)
            self.assertTrue(spec.label)
            self.assertTrue(spec.description)

    def test_icons_exist_for_every_program(self):
        icon_dir = Path(launcher_module.__file__).resolve().parent / "icons"
        for spec in PROGRAMS:
            with self.subTest(program=spec.key):
                self.assertTrue((icon_dir / spec.icon).is_file())


class AvailabilityTests(LauncherTestBase):
    def test_conda_not_configured(self):
        launcher = self.make_launcher(conda=False, environment=False)
        self.assertEqual(launcher.availability("jupyterlab"), "Conda not configured")
        self.assertEqual(launcher.availability("powershell"), "Conda not configured")

    def test_conda_executable_missing(self):
        launcher = self.make_launcher(environment=False)
        launcher.set_conda_executable(str(self.root / "missing" / "conda.exe"))
        self.assertEqual(launcher.availability("jupyterlab"), "Conda executable not found")

    def test_environment_not_selected(self):
        launcher = self.make_launcher(environment=False)
        for key in ("jupyterlab", "notebook", "powershell"):
            with self.subTest(key=key):
                self.assertEqual(launcher.availability(key), "Select an environment first")

    def test_environment_folder_missing(self):
        launcher = self.make_launcher()
        launcher.set_environment(
            CondaEnvironment(name="gone", prefix=str(self.root / "missing-env"))
        )
        for key in ("jupyterlab", "notebook", "powershell"):
            with self.subTest(key=key):
                self.assertEqual(launcher.availability(key), "Environment folder is missing")

    def test_jupyter_packages_missing(self):
        launcher = self.make_launcher()
        self.assertEqual(
            launcher.availability("jupyterlab"),
            "JupyterLab is not installed in this environment",
        )
        self.assertEqual(
            launcher.availability("notebook"),
            "Jupyter Notebook is not installed in this environment",
        )

    def test_jupyterlab_script_enables_only_jupyterlab(self):
        launcher = self.make_launcher()
        launcher.set_environment(self.make_env("lab", scripts=["jupyter-lab.exe"]))
        self.assertEqual(launcher.availability("jupyterlab"), "")
        self.assertEqual(
            launcher.availability("notebook"),
            "Jupyter Notebook is not installed in this environment",
        )

    def test_notebook_script_enables_only_notebook(self):
        launcher = self.make_launcher()
        launcher.set_environment(self.make_env("notebook", scripts=["jupyter-notebook.exe"]))
        self.assertEqual(
            launcher.availability("jupyterlab"),
            "JupyterLab is not installed in this environment",
        )
        self.assertEqual(launcher.availability("notebook"), "")

    def test_shared_jupyter_script_enables_both(self):
        launcher = self.make_launcher()
        launcher.set_environment(self.make_env("legacy", scripts=["jupyter.exe"]))
        self.assertEqual(launcher.availability("jupyterlab"), "")
        self.assertEqual(launcher.availability("notebook"), "")

    def test_powershell_requires_conda_hook(self):
        launcher = self.make_launcher()
        launcher.set_environment(self.make_env("shell"))
        self.assertEqual(launcher.availability("powershell"), "")

        alt_root = self.root / "conda-no-hook"
        alt_conda, _ = self._create_conda(alt_root, hook=False)
        launcher.set_conda_executable(str(alt_conda))
        self.assertEqual(launcher.availability("powershell"), "Conda PowerShell hook not found")

    def test_vscode_availability_depends_only_on_command(self):
        launcher = self.make_launcher(conda=False, environment=False)
        with patch.object(launcher_module, "find_vscode_command", return_value=None):
            self.assertEqual(launcher.availability("vscode"), "VS Code command not found on PATH")
        with patch.object(launcher_module, "find_vscode_command", return_value=r"C:\Code\code.cmd"):
            self.assertEqual(launcher.availability("vscode"), "")

    def test_unknown_program_raises(self):
        launcher = self.make_launcher()
        with self.assertRaisesRegex(LauncherError, "Unknown program"):
            launcher.availability("missing")


class FindVSCodeTests(unittest.TestCase):
    def test_uses_command_on_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            code_file = Path(tmp) / "code.cmd"
            code_file.write_text("@echo off\n", encoding="utf-8")
            with patch.object(
                launcher_module.shutil, "which", return_value=str(code_file)
            ) as which:
                self.assertEqual(launcher_module.find_vscode_command(), str(code_file))
            which.assert_any_call("code")
            which.assert_any_call("code.cmd")

    def test_falls_back_to_standard_install_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local = root / "local"
            code_file = local / "Programs" / "Microsoft VS Code" / "bin" / "code.cmd"
            code_file.parent.mkdir(parents=True)
            code_file.write_text("@echo off\n", encoding="utf-8")
            env = {
                "LOCALAPPDATA": str(local),
                "ProgramFiles": str(root / "program-files"),
                "ProgramFiles(x86)": str(root / "program-files-x86"),
            }
            with (
                patch.dict(os.environ, env, clear=True),
                patch.object(launcher_module.shutil, "which", return_value=None),
            ):
                self.assertEqual(launcher_module.find_vscode_command(), str(code_file))

    def test_returns_none_when_not_installed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {
                "LOCALAPPDATA": str(root / "local"),
                "ProgramFiles": str(root / "program-files"),
                "ProgramFiles(x86)": str(root / "program-files-x86"),
            }
            with (
                patch.dict(os.environ, env, clear=True),
                patch.object(launcher_module.shutil, "which", return_value=None),
            ):
                self.assertIsNone(launcher_module.find_vscode_command())


class BuildCommandTests(LauncherTestBase):
    def test_jupyterlab_command(self):
        launcher = self.make_launcher()
        argv, new_console = launcher.build_command("jupyterlab")
        self.assertEqual(
            argv,
            [
                str(self.conda_exe),
                "run",
                "--no-capture-output",
                "-p",
                str(self.env_dir),
                "jupyter",
                "lab",
            ],
        )
        self.assertFalse(new_console)

    def test_notebook_command(self):
        launcher = self.make_launcher()
        argv, new_console = launcher.build_command("notebook")
        self.assertEqual(
            argv,
            [
                str(self.conda_exe),
                "run",
                "--no-capture-output",
                "-p",
                str(self.env_dir),
                "jupyter",
                "notebook",
            ],
        )
        self.assertFalse(new_console)

    def test_missing_project_folder_is_rejected(self):
        launcher = self.make_launcher(folder=self.root / "missing-folder")
        with self.assertRaisesRegex(LauncherError, "Project folder was not found"):
            launcher.build_command("jupyterlab")

    def test_missing_conda_is_rejected(self):
        launcher = self.make_launcher(conda=False)
        with self.assertRaisesRegex(LauncherError, "Conda is unavailable"):
            launcher.build_command("jupyterlab")

    def test_missing_condition_environment_is_rejected(self):
        launcher = self.make_launcher(environment=False)
        with self.assertRaisesRegex(LauncherError, "Select a Conda environment first"):
            launcher.build_command("jupyterlab")

    def test_vscode_opens_folder_in_new_window_and_waits(self):
        launcher = self.make_launcher()
        code_cmd = r"C:\Microsoft VS Code\bin\code.cmd"
        with patch.object(launcher_module, "find_vscode_command", return_value=code_cmd):
            argv, new_console = launcher.build_command("vscode")
        self.assertEqual(argv, [code_cmd, "--new-window", "--wait", str(self.folder)])
        self.assertFalse(new_console)

    def test_vscode_missing_command_is_rejected(self):
        launcher = self.make_launcher()
        with (
            patch.object(launcher_module, "find_vscode_command", return_value=None),
            self.assertRaisesRegex(LauncherError, "VS Code command \\(code\\) was not found"),
        ):
            launcher.build_command("vscode")

    def test_powershell_activates_environment_and_sets_location(self):
        launcher = self.make_launcher()
        argv, new_console = launcher.build_command("powershell")
        self.assertEqual(argv[:4], ["powershell.exe", "-NoLogo", "-NoExit", "-Command"])
        self.assertEqual(len(argv), 5)
        script = argv[4]
        self.assertTrue(new_console)
        self.assertIn(f"& '{self.hook}'", script)
        self.assertIn(f"conda activate '{self.env_dir}'", script)
        self.assertIn(f"Set-Location -LiteralPath '{self.folder}'", script)

    def test_powershell_escapes_single_quotes(self):
        weird_root = self.root / "it's conda"
        weird_conda, weird_hook = self._create_conda(weird_root)
        weird_env = weird_root / "envs" / "O'Brien"
        weird_env.mkdir(parents=True)
        weird_folder = self.root / "O'Brien's project"
        weird_folder.mkdir()
        launcher = self.make_launcher(folder=weird_folder)
        launcher.set_conda_executable(str(weird_conda))
        launcher.set_environment(CondaEnvironment(name="O'Brien", prefix=str(weird_env)))
        argv, new_console = launcher.build_command("powershell")
        script = argv[4]
        self.assertTrue(new_console)
        self.assertIn("& '" + str(weird_hook).replace("'", "''") + "'", script)
        self.assertIn("conda activate '" + str(weird_env).replace("'", "''") + "'", script)
        self.assertIn(
            "Set-Location -LiteralPath '" + str(weird_folder).replace("'", "''") + "'",
            script,
        )

    def test_powershell_missing_hook_is_rejected(self):
        alt_root = self.root / "conda-no-hook"
        alt_conda, _ = self._create_conda(alt_root, hook=False)
        launcher = self.make_launcher()
        launcher.set_conda_executable(str(alt_conda))
        with self.assertRaisesRegex(LauncherError, "Conda PowerShell hook was not found"):
            launcher.build_command("powershell")

    def test_unknown_program_is_rejected(self):
        launcher = self.make_launcher()
        with self.assertRaisesRegex(LauncherError, "Unknown program"):
            launcher.build_command("missing")


class LaunchTests(LauncherTestBase):
    def test_launches_conda_program_with_log_capture(self):
        launcher = self.make_launcher()
        process = FakeProcess(pid=4242)
        managed, popen = self.start(launcher, "jupyterlab", process)
        expected_command, _ = launcher.build_command("jupyterlab")

        popen.assert_called_once()
        args, kwargs = popen.call_args
        self.assertEqual(args[0], expected_command)
        self.assertEqual(kwargs["cwd"], str(self.folder))
        self.assertEqual(kwargs["creationflags"], launcher_module.NO_WINDOW)
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual(kwargs["stderr"], subprocess.STDOUT)
        self.assertIsNotNone(managed.log_path)
        self.assertEqual(managed.log_path.parent, self.logs)
        self.assertEqual(managed.log_handle, kwargs["stdout"])
        self.assertIs(launcher.get_managed("jupyterlab"), managed)
        self.assertEqual(launcher.get_log_path("jupyterlab"), managed.log_path)
        self.assertEqual(launcher.get_state("jupyterlab"), ProgramState.RUNNING)
        self.assertEqual(launcher.poll(), [])

        launcher.shutdown()
        self.assertIsNone(managed.log_handle)
        text = managed.log_path.read_text(encoding="utf-8")
        self.assertIn("Miniconda Launcher Pro", text)
        self.assertIn("Program     : JupyterLab", text)
        self.assertIn(f"Folder      : {self.folder}", text)
        self.assertIn(f"Environment : science ({self.env_dir})", text)
        self.assertIn("Command     : " + subprocess.list2cmdline(expected_command), text)

    def test_launches_powershell_in_new_console_without_log(self):
        launcher = self.make_launcher()
        process = FakeProcess(pid=5151)
        managed, popen = self.start(launcher, "powershell", process)
        args, kwargs = popen.call_args
        expected_command, new_console = launcher.build_command("powershell")
        self.assertEqual(args[0], expected_command)
        self.assertTrue(new_console)
        self.assertEqual(
            kwargs,
            {
                "cwd": str(self.folder),
                "creationflags": launcher_module.NEW_CONSOLE,
            },
        )
        self.assertIsNone(managed.log_path)
        self.assertIsNone(managed.log_handle)
        self.assertIsNone(launcher.get_log_path("powershell"))
        self.assertFalse(self.logs.exists())

    def test_duplicate_running_program_is_rejected(self):
        launcher = self.make_launcher()
        process = FakeProcess(pid=777)
        with patch.object(launcher_module.subprocess, "Popen", return_value=process) as popen:
            launcher.launch("jupyterlab")
            with self.assertRaisesRegex(LauncherError, "already running"):
                launcher.launch("jupyterlab")
            self.assertEqual(popen.call_count, 1)

    def test_relaunch_after_exit_closes_old_log_and_creates_new_one(self):
        launcher = self.make_launcher()
        first = FakeProcess(returncode=0, pid=1001)
        second = FakeProcess(pid=1002)
        with patch.object(launcher_module.subprocess, "Popen", side_effect=[first, second]):
            managed_first = launcher.launch("jupyterlab")
            managed_second = launcher.launch("jupyterlab")
        self.assertIsNone(managed_first.log_handle)
        self.assertIsNotNone(managed_second.log_handle)
        self.assertNotEqual(managed_first.log_path, managed_second.log_path)
        self.assertEqual(
            sorted(path.name for path in self.logs.glob("jupyterlab-*.log")),
            sorted([managed_first.log_path.name, managed_second.log_path.name]),
        )

    def test_launch_failure_records_error_in_log_and_closes_it(self):
        launcher = self.make_launcher()
        with (
            patch.object(launcher_module.subprocess, "Popen", side_effect=OSError("denied")),
            self.assertRaisesRegex(LauncherError, "Could not launch JupyterLab: denied"),
        ):
            launcher.launch("jupyterlab")
        log_files = list(self.logs.glob("jupyterlab-*.log"))
        self.assertEqual(len(log_files), 1)
        text = log_files[0].read_text(encoding="utf-8")
        self.assertIn("Launch error: denied", text)
        self.assertIsNone(launcher.get_managed("jupyterlab"))
        self.assertIsNone(launcher.get_log_path("jupyterlab"))
        self.assertEqual(launcher.get_state("jupyterlab"), ProgramState.NOT_STARTED)
        # The handle was closed, so the file can be removed on Windows too.
        log_files[0].unlink()

    def test_unwritable_log_folder_raises_launcher_error(self):
        self.logs.write_text("blocked", encoding="utf-8")
        launcher = self.make_launcher()
        with (
            patch.object(launcher_module.subprocess, "Popen") as popen,
            self.assertRaisesRegex(LauncherError, "Could not create log folder"),
        ):
            launcher.launch("jupyterlab")
        popen.assert_not_called()
        self.assertIsNone(launcher.get_managed("jupyterlab"))

    def test_unknown_program_cannot_launch(self):
        launcher = self.make_launcher()
        with (
            patch.object(launcher_module.subprocess, "Popen") as popen,
            self.assertRaisesRegex(LauncherError, "Unknown program"),
        ):
            launcher.launch("missing")
        popen.assert_not_called()

    def test_new_environment_executable_and_folder_are_used(self):
        launcher = self.make_launcher()
        new_folder = self.root / "another project"
        new_folder.mkdir()
        launcher.set_folder(new_folder)
        argv, _ = launcher.build_command("jupyterlab")
        self.assertEqual(argv[4], str(self.env_dir))
        with patch.object(launcher_module.subprocess, "Popen", return_value=FakeProcess()) as popen:
            launcher.launch("jupyterlab")
        self.assertEqual(popen.call_args.kwargs["cwd"], str(new_folder))


class ProcessTrackingTests(LauncherTestBase):
    def test_zero_exit_reports_once_and_marks_stopped(self):
        launcher = self.make_launcher()
        process = FakeProcess(pid=2001)
        managed, _ = self.start(launcher, "jupyterlab", process)
        self.assertEqual(launcher.get_state("jupyterlab"), ProgramState.RUNNING)

        process.returncode = 0
        events = launcher.poll()
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event.key, "jupyterlab")
        self.assertEqual(event.label, "JupyterLab")
        self.assertEqual(event.returncode, 0)
        self.assertEqual(event.log_path, managed.log_path)
        self.assertFalse(event.stopped_by_user)
        self.assertIsNone(managed.log_handle)
        self.assertEqual(launcher.get_state("jupyterlab"), ProgramState.STOPPED)
        self.assertEqual(launcher.poll(), [])

    def test_nonzero_exit_reports_failure_once(self):
        launcher = self.make_launcher()
        process = FakeProcess(pid=2002)
        self.start(launcher, "notebook", process)
        process.returncode = 2
        events = launcher.poll()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].key, "notebook")
        self.assertEqual(events[0].label, "Jupyter Notebook")
        self.assertEqual(events[0].returncode, 2)
        self.assertEqual(launcher.get_state("notebook"), ProgramState.FAILED)
        self.assertEqual(launcher.poll(), [])

    def test_powershell_exit_event_has_no_log_path(self):
        launcher = self.make_launcher()
        process = FakeProcess(pid=2003)
        self.start(launcher, "powershell", process)
        process.returncode = 3
        events = launcher.poll()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].key, "powershell")
        self.assertEqual(events[0].label, "PowerShell")
        self.assertEqual(events[0].returncode, 3)
        self.assertIsNone(events[0].log_path)
        self.assertEqual(launcher.get_state("powershell"), ProgramState.FAILED)

    def test_stop_calls_taskkill_and_suppresses_exit_event(self):
        launcher = self.make_launcher()
        process = FakeProcess(pid=2222)
        managed, _ = self.start(launcher, "jupyterlab", process)
        completed = subprocess.CompletedProcess(["taskkill"], 0, stdout="", stderr="")
        with patch.object(launcher_module.subprocess, "run", return_value=completed) as run:
            self.assertTrue(launcher.stop("jupyterlab"))
        run.assert_called_once_with(
            ["taskkill", "/PID", "2222", "/T", "/F"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
            creationflags=launcher_module.NO_WINDOW,
        )
        self.assertTrue(managed.stop_requested)
        self.assertTrue(process.terminated)
        self.assertEqual(process.returncode, 1)
        self.assertEqual(launcher.poll(), [])
        self.assertIsNone(managed.log_handle)
        self.assertEqual(launcher.get_state("jupyterlab"), ProgramState.STOPPED)
        self.assertFalse(launcher.stop("jupyterlab"))

    def test_stop_falls_back_to_terminate_when_taskkill_fails(self):
        launcher = self.make_launcher()
        process = FakeProcess(pid=2223)
        self.start(launcher, "jupyterlab", process)
        with patch.object(launcher_module.subprocess, "run", side_effect=OSError("no taskkill")):
            self.assertTrue(launcher.stop("jupyterlab"))
        self.assertTrue(process.terminated)
        self.assertEqual(process.returncode, 1)
        self.assertEqual(launcher.poll(), [])
        self.assertEqual(launcher.get_state("jupyterlab"), ProgramState.STOPPED)

    def test_stop_returns_false_for_unknown_or_finished_program(self):
        launcher = self.make_launcher()
        self.assertFalse(launcher.stop("jupyterlab"))
        process = FakeProcess(returncode=0, pid=2224)
        self.start(launcher, "jupyterlab", process)
        with patch.object(launcher_module.subprocess, "run") as run:
            self.assertFalse(launcher.stop("jupyterlab"))
        run.assert_not_called()

    def test_shutdown_closes_handles_without_stopping_programs(self):
        launcher = self.make_launcher()
        process = FakeProcess(pid=3000)
        managed, _ = self.start(launcher, "jupyterlab", process)
        launcher.shutdown()
        self.assertIsNone(managed.log_handle)
        self.assertFalse(process.terminated)
        self.assertIsNone(process.returncode)
        self.assertEqual(launcher.get_state("jupyterlab"), ProgramState.RUNNING)
        launcher.shutdown()  # idempotent

    def test_getters_for_unknown_program(self):
        launcher = self.make_launcher()
        self.assertEqual(launcher.get_state("jupyterlab"), ProgramState.NOT_STARTED)
        self.assertIsNone(launcher.get_managed("jupyterlab"))
        self.assertIsNone(launcher.get_log_path("jupyterlab"))
        self.assertEqual(launcher.read_log("jupyterlab"), "")
        self.assertEqual(launcher.log_tail("jupyterlab"), "")


class LogReadingTests(LauncherTestBase):
    def _launcher_with_log(self):
        launcher = self.make_launcher()
        managed, _ = self.start(launcher, "jupyterlab", FakeProcess(pid=3100))
        launcher.shutdown()
        return launcher, managed.log_path

    def test_read_log_and_tail(self):
        launcher, path = self._launcher_with_log()
        path.write_text("first\nsecond\nthird\n", encoding="utf-8")
        self.assertEqual(launcher.read_log("jupyterlab"), "first\nsecond\nthird\n")
        self.assertEqual(launcher.log_tail("jupyterlab", max_lines=2), "second\nthird")
        self.assertEqual(launcher.log_tail("jupyterlab", max_lines=10), "first\nsecond\nthird")
        self.assertEqual(launcher.read_log("jupyterlab", limit=100), "first\nsecond\nthird\n")

    def test_read_log_limit_returns_tail_with_marker(self):
        launcher, path = self._launcher_with_log()
        path.write_text("abcdefghij", encoding="utf-8")
        self.assertEqual(launcher.read_log("jupyterlab", limit=4), "…\nghij")
        self.assertEqual(launcher.read_log("jupyterlab", limit=10), "abcdefghij")

    def test_log_tail_respects_max_chars(self):
        launcher, path = self._launcher_with_log()
        path.write_text("one\ntwo\nthree\nfour\n", encoding="utf-8")
        limited = launcher.log_tail("jupyterlab", max_lines=2, max_chars=8)
        self.assertEqual(len(limited), 8)
        self.assertTrue(limited.startswith("…"))
        self.assertTrue(limited.endswith("four"))

    def test_blank_log_has_empty_tail(self):
        launcher, path = self._launcher_with_log()
        path.write_text("   \n\n", encoding="utf-8")
        self.assertEqual(launcher.log_tail("jupyterlab"), "")

    def test_invalid_utf8_is_replaced(self):
        launcher, path = self._launcher_with_log()
        path.write_bytes(b"ok \xff bad\n")
        self.assertEqual(launcher.read_log("jupyterlab"), "ok \ufffd bad\n")

    def test_missing_log_file_returns_message(self):
        launcher, path = self._launcher_with_log()
        path.unlink()
        self.assertTrue(launcher.read_log("jupyterlab").startswith("Could not read log file:"))


if __name__ == "__main__":
    unittest.main()
