from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


def test_unified_install_and_startup_scripts_exist() -> None:
    assert Path("install.ps1").exists()
    assert Path("start.ps1").exists()
    assert Path("stop.ps1").exists()
    assert Path("install.bat").exists()
    assert Path("start.bat").exists()
    assert Path("stop.bat").exists()
    assert Path("install.command").exists()
    assert Path("start.command").exists()
    assert Path("stop.command").exists()

    install_scripts = list(Path(".").glob("*install*.ps1"))
    startup_scripts = list(Path(".").glob("*start*.ps1"))
    shutdown_scripts = list(Path(".").glob("*stop*.ps1"))
    assert install_scripts == [Path("install.ps1")]
    assert startup_scripts == [Path("start.ps1")]
    assert shutdown_scripts == [Path("stop.ps1")]


def test_startup_bootstraps_with_unified_installer() -> None:
    startup = Path("start.ps1").read_text(encoding="utf-8")
    assert "install.ps1" in startup
    assert "apps.api.main:app" in startup
    assert "apps\\web-next" in startup
    # Node runs Next's own start command directly, in production mode, on loopback only.
    assert "node_modules\\next\\dist\\bin\\next" in startup
    assert '"start", "-H", "127.0.0.1"' in startup
    assert "next dev" not in startup
    # After an update the web app is rebuilt and libraries are brought up to date.
    assert "Invoke-WebAppBuild -WebDir $webDir -BuildOnly" in startup
    assert "$readiness.Rebuild" in startup
    assert ".next\\BUILD_ID" in startup
    assert "Find-AvailablePort" in startup
    assert "api_port" in startup
    assert "web_port" in startup
    assert "MUSIC_SUITE_API_URL" in startup


def test_startup_waits_long_enough_for_a_cold_dependency_import() -> None:
    """A cold start imports the whole audio stack, so a 10-second cap fails valid launches."""
    startup = Path("start.ps1").read_text(encoding="utf-8")
    assert "StartupTimeoutSeconds" in startup
    assert "$StartupTimeoutSeconds = 300" in startup
    assert "MUSIC_SUITE_STARTUP_TIMEOUT_SECONDS" in startup
    assert "within 10 seconds" not in startup

    mac_startup = Path("start.command").read_text(encoding="utf-8")
    assert "STARTUP_TIMEOUT_SECONDS" in mac_startup
    assert "MUSIC_SUITE_STARTUP_TIMEOUT_SECONDS:-300" in mac_startup
    # The readiness loop must fail loudly instead of falling through to a broken instance.
    assert "wait_for_url" in mac_startup
    assert 'wait_for_url "http://127.0.0.1:$API_PORT/health"' in mac_startup


def test_startup_records_service_logs_for_diagnosis() -> None:
    startup = Path("start.ps1").read_text(encoding="utf-8")
    assert "RedirectStandardOutput" in startup
    assert "RedirectStandardError" in startup
    assert "Get-LogTail" in startup

    mac_startup = Path("start.command").read_text(encoding="utf-8")
    assert 'LOG_DIR="$ROOT/logs"' in mac_startup
    assert 'tail -n 20 "$log_file"' in mac_startup

    assert "logs/" in Path(".gitignore").read_text(encoding="utf-8")


def test_port_scan_falls_back_to_an_os_assigned_port() -> None:
    startup = Path("start.ps1").read_text(encoding="utf-8")
    assert "Get-EphemeralPort" in startup
    # Exhausting the preferred window must not abort startup.
    assert "No available loopback port was found from" not in startup

    mac_startup = Path("start.command").read_text(encoding="utf-8")
    assert "free(0)" in mac_startup


def test_installers_offer_the_ai_engine_without_ever_failing_the_install() -> None:
    mac = Path("install.command").read_text(encoding="utf-8")
    assert "audioqi.generation.setup --ask || true" in mac
    assert "audioqi.generation.setup --yes || true" in mac
    assert "MUSIC_SUITE_INSTALL_AI" in mac
    # The core install (Python packages and the web build) finishes before the optional engine.
    assert mac.index("pnpm build") < mac.index("audioqi.generation.setup")

    windows = Path("install.ps1").read_text(encoding="utf-8")
    assert "audioqi.generation.setup" in windows
    assert "MUSIC_SUITE_INSTALL_AI" in windows
    assert '"dev", "editor"' in windows
    assert windows.index("Invoke-WebAppBuild") < windows.index("audioqi.generation.setup")


def test_windows_installer_offers_a_complete_install_with_every_model() -> None:
    windows = Path("install.ps1").read_text(encoding="utf-8")
    assert "Complete install? [y/N]" in windows
    assert "at least 45 GB free" in windows
    assert "MUSIC_SUITE_INSTALL_ALL" in windows
    assert "audioqi.generation.setup --quality" in windows
    assert "audioqi.generation.setup --writer-only" in windows
    assert "audioqi.addons install stems --models all" in windows
    assert 'audioqi.editor.instruments install surge-xt' in windows
    assert "Complete installation is not yet 100%" in windows


def test_root_package_json_exposes_the_unified_launchers() -> None:
    """`npm run start` from the project root must work instead of failing with ENOENT."""
    manifest = json.loads(Path("package.json").read_text(encoding="utf-8"))
    scripts = manifest["scripts"]
    assert scripts["start"] == "node scripts/launch.mjs start"
    assert scripts["stop"] == "node scripts/launch.mjs stop"
    assert scripts["install:suite"] == "node scripts/launch.mjs install"

    launcher = Path("scripts/launch.mjs").read_text(encoding="utf-8")
    assert "start.ps1" not in launcher  # the action name is composed, not hard-coded per script
    assert "powershell.exe" in launcher
    assert "win32" in launcher
    assert ".command" in launcher


def test_simple_launchers_delegate_to_one_unified_implementation() -> None:
    assert "install.ps1" in Path("install.bat").read_text(encoding="utf-8")
    assert "start.ps1" in Path("start.bat").read_text(encoding="utf-8")
    assert "stop.ps1" in Path("stop.bat").read_text(encoding="utf-8")
    assert "apps/web-next" in Path("install.command").read_text(encoding="utf-8")
    assert "apps.api.main:app" in Path("start.command").read_text(encoding="utf-8")
    assert "next start" in Path("start.command").read_text(encoding="utf-8")
    assert "next dev" not in Path("start.command").read_text(encoding="utf-8")
    assert "next start -H 127.0.0.1" in Path("start.command").read_text(encoding="utf-8")
    assert ".music-suite-processes.json" in Path("stop.command").read_text(encoding="utf-8")


def test_shutdown_guardrails_verify_processes_and_ports() -> None:
    shutdown = Path("stop.ps1").read_text(encoding="utf-8")
    assert "Test-RecordedMusicSuiteProcess" in shutdown
    assert "recordedIds" in shutdown
    assert "Stop-Process -Id" in shutdown
    assert "No recorded Music Suite instance" in shutdown
    assert "3000" not in shutdown
    assert "8008" not in shutdown


def test_frontend_uses_runtime_same_origin_api_proxy() -> None:
    api_client = Path("apps/web-next/lib/api.ts").read_text(encoding="utf-8")
    proxy = Path("apps/web-next/app/suite-api/[...path]/route.ts").read_text(encoding="utf-8")
    assert 'const API_BASE = "/suite-api"' in api_client
    assert "MUSIC_SUITE_API_URL" in proxy
    assert 'duplex = "half"' in proxy
    assert "127.0.0.1" in proxy


def test_installers_create_production_frontend_build() -> None:
    assert "Invoke-WebAppBuild -WebDir $webDir" in Path("install.ps1").read_text(encoding="utf-8")
    shared = Path("scripts/install-state.ps1").read_text(encoding="utf-8")
    assert '@("build")' in shared and '@("run", "build")' in shared
    assert "pnpm build" in Path("install.command").read_text(encoding="utf-8")


def test_windows_scripts_stay_plain_ascii() -> None:
    """Windows PowerShell 5.1 reads a script without a byte-order mark in the local code
    page, so any non-ASCII character can be misread on a non-English Windows."""
    for name in ("install.ps1", "start.ps1", "stop.ps1", "scripts/install-state.ps1"):
        text = Path(name).read_text(encoding="utf-8")
        assert all(ord(ch) < 128 for ch in text), name


def test_port_detection_does_not_depend_on_the_windows_language() -> None:
    for name in ("start.ps1", "stop.ps1"):
        text = Path(name).read_text(encoding="utf-8")
        assert "Get-NetTCPConnection" in text
        assert r"\s+LISTENING\s+" not in text, name


def test_only_one_readme_exists() -> None:
    # "data" holds user data and the optional AI engine checkout, which ships its own README.
    generated = {".venv", ".next", ".pytest_cache", ".obsolete-cache", "node_modules", "data"}
    readmes = []
    for folder, subfolders, files in os.walk("."):
        # Not entered at all: walking node_modules and .venv only to ignore them took seconds.
        subfolders[:] = [name for name in subfolders if name not in generated]
        if "README.md" in files:
            readmes.append(Path(folder, "README.md"))
    assert readmes == [Path("README.md")]


def test_installers_require_a_python_that_can_run_the_current_dependencies() -> None:
    """librosa 1.0 and numpy 2.5 need Python 3.12; an older one must not be accepted."""
    windows = Path("install.ps1").read_text(encoding="utf-8")
    assert "$minPythonMinor = 12" in windows
    assert "Python.Python.3.11" not in windows
    assert "Test-PythonVersion $venvPython" in windows  # stale venvs are recreated

    mac = Path("install.command").read_text(encoding="utf-8")
    assert "python@3.12" in mac
    assert "python@3.11" not in mac
    assert 'python_is_supported ".venv/bin/python"' in mac

    pyproject = Path("pyproject.toml").read_text(encoding="utf-8")
    assert 'requires-python = ">=3.12"' in pyproject


def test_installers_reject_end_of_life_node() -> None:
    assert '[version]"22.13.0"' in Path("install.ps1").read_text(encoding="utf-8")
    assert "node_is_supported" in Path("install.command").read_text(encoding="utf-8")
    manifest = json.loads(Path("package.json").read_text(encoding="utf-8"))
    assert manifest["engines"]["node"] == ">=22.13"


def test_windows_core_install_does_not_depend_on_winget() -> None:
    """Broken or missing WinGet must not strand beginners before the app can start."""
    windows = Path("install.ps1").read_text(encoding="utf-8")
    assert "Install-PortableFFmpeg" in windows
    assert "ffmpeg-release-essentials.zip" in windows
    assert '$checksumUrl = "$downloadUrl.sha256"' in windows
    assert "Install-PortableNode" in windows
    assert "SHASUMS256.txt" in windows
    assert "Install-PortablePython" in windows
    assert "Get-AuthenticodeSignature" in windows
    assert "Python Software Foundation" in windows
    assert "Install-PortableGit" in windows
    assert "git-for-windows/git/releases/latest" in windows
    assert "Assert-FileSha256" in windows
    assert "Start-Transcript" in windows
    assert '"install.log"' in windows

    startup = Path("start.ps1").read_text(encoding="utf-8")
    assert 'Join-Path $toolsRoot "ffmpeg\\bin"' in startup
    assert 'Join-Path $toolsRoot "node"' in startup
    assert 'Join-Path $toolsRoot "git\\cmd"' in startup


def test_windows_ai_tool_installs_use_only_the_winget_source() -> None:
    """The Microsoft Store source can fail certificate pinning or create ambiguity."""
    setup = Path("audioqi/generation/setup.py").read_text(encoding="utf-8")
    cmake_command = setup[setup.index('"Kitware.CMake"') : setup.index('"Kitware.CMake"') + 300]
    assert '"--source"' in cmake_command
    assert '"winget"' in cmake_command


def test_windows_install_needs_no_python_on_the_computer() -> None:
    """Like ComfyUI's portable build: Music Suite brings its own Python, so a computer without
    one (or with a broken one) installs the same way. The download is pinned and verified."""
    windows = Path("install.ps1").read_text(encoding="utf-8")
    assert "function Install-PortablePython" in windows
    assert '$portablePythonVersion = "3.12.10"' in windows
    assert "api.nuget.org/v3-flatcontainer" in windows
    # Fixed fingerprints for both Windows architectures, checked before anything is unpacked.
    assert "0EB85C2DFCCCCF1B17352DE4C397F69194035B7D37149EACC16F1147D93DE3B8" in windows
    assert "E397423B13B1F1DB294CD822B13A695B9F95193F2DC4572FF30DD5CD83B99C37" in windows
    assert "Assert-FileSha256 $archive $package.Sha256 $name" in windows
    # The portable Python comes first; a system Python is only the fallback.
    body = windows.split("function Find-SystemPython", 1)[1]
    assert body.index("Install-PortablePython") < body.index("Find-SupportedPython")


def test_windows_launchers_never_vanish_without_an_explanation() -> None:
    """Run from inside the ZIP, or started as a bare .ps1, the window must not just close."""
    for name in ("install", "start", "stop"):
        launcher = Path(f"{name}.bat").read_text(encoding="utf-8")
        assert f'if not exist "%~dp0{name}.ps1"' in launcher
        assert "Extract All" in launcher
        assert "set MUSIC_SUITE_LAUNCHER=bat" in launcher
    shared = Path("scripts/install-state.ps1").read_text(encoding="utf-8")
    assert "function Wait-IfOwnWindow" in shared
    assert 'Wait-IfOwnWindow "install.ps1"' in Path("install.ps1").read_text(encoding="utf-8")
    assert 'Wait-IfOwnWindow "start.ps1"' in Path("start.ps1").read_text(encoding="utf-8")


def test_windows_core_install_never_installs_anything_on_windows() -> None:
    """Portable, like ComfyUI Portable: the core tools are private copies in .tools, caches
    live in .cache, the AI music engine comes ready-built, and nothing is installed
    system-wide (winget is left only for building the engine from source, which a normal
    install never does)."""
    windows = Path("install.ps1").read_text(encoding="utf-8")
    for package in ("Gyan.FFmpeg", "OpenJS.NodeJS", "Git.Git", "Python.Python", "Ollama.Ollama"):
        assert package not in windows
    assert "winget install" not in windows  # Only setup.py uses it, for a source build.
    assert "Install-PythonDirect" not in windows
    assert "corepack enable" not in windows.replace('"corepack enable" is not used', "")
    assert "nothing is installed on Windows" in windows
    assert "build tools" not in windows
    shared = Path("scripts/install-state.ps1").read_text(encoding="utf-8")
    assert "function Set-MusicSuitePortableEnvironment" in shared
    for variable in ("PIP_CACHE_DIR", "npm_config_store_dir", "COREPACK_HOME", "NEXT_TELEMETRY_DISABLED"):
        assert variable in shared
    # pnpm 11+ ignores npm_config_* for its own settings: the store goes on its command line.
    assert r'"--store-dir=$cache\pnpm-store"' in shared
    for script in ("install.ps1", "start.ps1"):
        assert "Set-MusicSuitePortableEnvironment -Root $root" in Path(script).read_text(encoding="utf-8")
    assert ".cache/" in Path(".gitignore").read_text(encoding="utf-8")


def test_music_suites_own_ollama_is_stopped_with_it() -> None:
    """The lyrics writer's Ollama lives in .tools/ollama and never outlives Music Suite; an
    Ollama installed on the computer is never stopped."""
    stop = Path("stop.ps1").read_text(encoding="utf-8")
    assert r'Join-Path $root ".tools\ollama"' in stop
    assert "$_.ExecutablePath.StartsWith($ownOllama" in stop
    # Before the "nothing recorded" early return, so a leftover copy is stopped too.
    assert stop.index("$ownOllama") < stop.index("No recorded Music Suite instance is running")
    api = Path("apps/api/main.py").read_text(encoding="utf-8")
    assert "ollama_runtime.start_in_background()" in api and "ollama_runtime.stop_started()" in api
    windows = Path("install.ps1").read_text(encoding="utf-8")
    assert "Setting up the lyrics writer" in windows


def _powershell(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell only")
@pytest.mark.parametrize(
    ("complete", "choice", "expected"),
    [("$true", "0", "--yes"), ("$false", "1", "--yes"), ("$false", "2", "--ask")],
)
def test_the_ai_engine_installer_gets_its_option_in_one_piece(
    complete: str, choice: str, expected: str
) -> None:
    """Issue #16: the option arrived as "- - y e s", so the engine was never installed."""
    source = Path("install.ps1").read_text(encoding="utf-8")
    line = next(row for row in source.splitlines() if row.strip().startswith("$aiArgs ="))
    done = _powershell(
        f"$completeInstall = {complete}; $aiChoice = '{choice}'; {line.strip()}; "
        f"& '{sys.executable}' -c 'import sys; print(sys.argv[1:])' @aiArgs"
    )
    assert done.stdout.strip() == f"['{expected}']", done.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell only")
def test_stopping_a_process_that_already_exited_does_not_hide_the_real_error() -> None:
    """Issue #18: taskkill's complaint replaced the reason the start had failed."""
    source = Path("start.ps1").read_text(encoding="utf-8")
    function = "function Stop-SpawnedTree" + source.split("function Stop-SpawnedTree", 1)[1]
    function = function.split("\n}", 1)[0] + "\n}"
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait(timeout=30)
    done = _powershell(
        f"$ErrorActionPreference = 'Stop'\n{function}\n"
        f"try {{ throw 'the real reason' }} catch {{ Stop-SpawnedTree {gone.pid}; $_.ToString() }}"
    )
    assert done.stdout.strip() == "the real reason", done.stderr


def test_install_survives_a_numpy_that_does_not_load() -> None:
    """Issue #18: the fallback must be a version that pyproject.toml accepts."""
    windows = Path("install.ps1").read_text(encoding="utf-8")
    fallback = windows.split('"numpy==', 1)[1].split('"', 1)[0]
    floor = Path("pyproject.toml").read_text(encoding="utf-8").split('"numpy>=', 1)[1].split('"', 1)[0]
    assert [int(part) for part in fallback.split(".")] >= [int(part) for part in floor.split(".")]
    check = windows.index('-c "import numpy"')
    assert windows.index('-e ".[${extraSpec}]"') < check < windows.index("Step 3 of 5")
