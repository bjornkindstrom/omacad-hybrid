"""File > Open in Slicer: which slicers are found, and how they are started."""
from omacad import slicers


def which_of(*present):
    return lambda name: f"/usr/bin/{name}" if name in present or name in {f"/usr/bin/{p}" for p in present} else None


def test_the_users_own_desktop_file_wins_over_the_bare_program(tmp_path):
    apps = tmp_path / ".local/share/applications"
    apps.mkdir(parents=True)
    env = {"HOME": str(tmp_path), "XDG_DATA_DIRS": str(tmp_path / "none")}
    which = lambda n: n if n in ("/usr/bin/bambu-studio", "bambu-studio") else None
    assert slicers.find_slicers(env, "linux", which)["Bambu Studio"] == ["bambu-studio"]
    (apps / "BambuStudio.desktop").write_text(
        "[Desktop Entry]\nExec=env GDK_BACKEND=wayland /usr/bin/bambu-studio %U\n[Desktop Action x]\nExec=other\n")
    assert slicers.find_slicers(env, "linux", which) == {
        "Bambu Studio": ["env", "GDK_BACKEND=wayland", "/usr/bin/bambu-studio"]}


def test_a_desktop_file_for_a_removed_program_is_ignored(tmp_path):
    apps = tmp_path / ".local/share/applications"
    apps.mkdir(parents=True)
    (apps / "OrcaSlicer.desktop").write_text("[Desktop Entry]\nExec=/gone/orca-slicer %F\n")
    assert slicers.find_slicers({"HOME": str(tmp_path), "XDG_DATA_DIRS": "/none"}, "linux", lambda n: None) == {}


def test_windows_program_folder(tmp_path):
    exe = tmp_path / "Bambu Studio" / "bambu-studio.exe"
    exe.parent.mkdir()
    exe.touch()
    assert slicers.find_slicers({"ProgramFiles": str(tmp_path)}, "win32") == {"Bambu Studio": [str(exe)]}


def test_file_names_are_safe_everywhere():
    assert slicers.file_name('Låda 10/2: "A"') == "Låda 10_2_ _A.3mf"
    assert slicers.file_name("...") == "model.3mf"
