from helpers import files, settings
from plugins._browser.helpers import sandbox


def test_browser_guest_reads_workdir_and_projects_in_place(monkeypatch, tmp_path):
    workdir = tmp_path / "work"
    monkeypatch.setattr(files, "get_abs_path", lambda *parts: str(tmp_path.joinpath(*parts)))
    monkeypatch.setattr(files, "fix_dev_path", lambda path: path)
    monkeypatch.setattr(settings, "get_settings", lambda: {"workdir_path": str(workdir)})

    mounts = sandbox.local_file_mounts()

    folders = sorted([tmp_path / "usr" / "projects", workdir])
    assert [(m.source, m.destination, m.read_only) for m in mounts] == [(f, str(f), True) for f in folders]
    assert all(folder.is_dir() for folder in folders)
