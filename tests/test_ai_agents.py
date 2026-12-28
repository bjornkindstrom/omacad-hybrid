"""Finding and starting the user's coding agent, on Linux and on Windows (the Windows half also runs for real in the
exe's self test, `ai_agents.selftest_windows`)."""
import shutil
import subprocess

import pytest

from omacad import ai_agents


def only(monkeypatch, *programs):
    monkeypatch.setattr(shutil, "which", lambda name, path=None: f"/bin/{name}" if name in programs else None)


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(ai_agents.sys, "platform", "win32")


def test_omarchy_opens_its_own_agent_unless_another_is_chosen(monkeypatch):
    only(monkeypatch, "omarchy", "claude", "foot")
    assert ai_agents.command("hi", "omarchy") == ["omarchy", "agent", "prompt", "hi"]
    assert ai_agents.command("hi", "claude") == ["/bin/foot", "--", "claude", "--permission-mode", "auto", "--", "hi"]
    assert ai_agents.command("hi", "codex")[0] == "omarchy"             # chosen once, no longer installed


def test_without_omarchy_the_first_installed_agent_is_used(monkeypatch):
    only(monkeypatch, "codex", "opencode")
    assert ai_agents.command("hi", "omarchy") == ["codex", "--approve-for-me", "--", "hi"]
    assert ai_agents.command("hi", "opencode") == ["opencode", "--prompt", "hi"]
    assert ai_agents.available_agents() == [("omarchy", "Automatic (Codex CLI)"), ("codex", "Codex CLI"), ("opencode", "OpenCode")]
    only(monkeypatch)
    assert ai_agents.command("hi", "omarchy") is None and ai_agents.command("hi", "gone") is None
    assert not ai_agents.launch("hi", ".", "omarchy")


def test_windows_takes_the_file_it_can_run(monkeypatch, windows):
    only(monkeypatch, "codex", "codex.cmd", "claude.exe", "claude.cmd", "gemini")
    assert ai_agents.find("codex") == "/bin/codex.cmd" and ai_agents.find("claude") == "/bin/claude.exe"
    assert ai_agents.find("gemini") is None                             # only the Unix script
    assert ai_agents.command("hi", "omarchy")[0] == "/bin/claude.exe"


def test_windows_also_looks_where_installers_put_agents(monkeypatch, windows, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("PATH", "")
    seen = []
    monkeypatch.setattr(shutil, "which", lambda name, path=None: seen.append(path))
    ai_agents.find("codex")
    assert str(tmp_path / "npm") in seen[0]


def test_windows_opens_a_console_that_stays(monkeypatch, windows, tmp_path):
    only(monkeypatch, "claude.exe")
    monkeypatch.setattr(subprocess, "CREATE_NEW_CONSOLE", 16, raising=False)
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda line, **k: started.append((line, k)))
    assert ai_agents.launch(r"Read C:\A & B\PROMPT.md", tmp_path)
    (line, kw), = started
    assert line == r'cmd.exe /d /k ""/bin/claude.exe" "--permission-mode" "auto" "--" "Read C:\A & B\PROMPT.md""'
    assert kw["creationflags"] == 16 and "stdout" not in kw and kw["cwd"] == str(tmp_path)


def test_an_agent_that_cannot_start_is_told_not_raised(monkeypatch, tmp_path):
    only(monkeypatch, "claude")
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("claude")))
    assert ai_agents.launch("hi", tmp_path, "claude") is False


def test_the_agent_does_not_inherit_the_exes_own_environment(monkeypatch):
    monkeypatch.setattr(ai_agents.sys, "_MEIPASS", "/tmp/_MEI1", raising=False)
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "Omacad.exe")
    monkeypatch.setenv("QT_PLUGIN_PATH", "/tmp/_MEI1/PySide6/plugins")
    monkeypatch.setenv("PATH", "/tmp/_MEI1:/usr/bin")
    env = ai_agents.clean_env()
    assert "_PYI_ARCHIVE_FILE" not in env and "QT_PLUGIN_PATH" not in env
    assert env["PATH"].split(":")[0] == "/usr/bin" and "_MEI1" not in env["PATH"]
    monkeypatch.setattr(ai_agents.sys, "frozen", True, raising=False)
    from omacad import feedback
    assert not feedback.can_fix_here()
