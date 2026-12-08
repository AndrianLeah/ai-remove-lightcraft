"""work/: a session's folder (a full-size copy of its photo) removed once not used for 14 days; nothing else."""
import os
import time

import airemove as A


def test_old_session_folders_removed(tmp_path):
    work = tmp_path / "work"
    old = time.time() - 30 * 86400
    for name in ("IMG_1-20261001-101010", "IMG 2 (copy)-20261002-202020", "IMG_3-20261201-090000",
                 "this one-20261001-111111", "raccoon-icon-v2", "notes-2026"):
        (work / name).mkdir(parents=True)
        (work / name / "source.dng").write_bytes(b"x")
    for name in ("last-run.log", "settings.json"):
        (work / name).write_text("x")
    for name in ("IMG_1-20261001-101010", "IMG 2 (copy)-20261002-202020", "this one-20261001-111111",
                 "raccoon-icon-v2", "notes-2026", "last-run.log", "settings.json"):
        os.utime(work / name, (old, old))
    A.clean_work(work, keep=work / "this one-20261001-111111")
    assert sorted(p.name for p in work.iterdir()) == ["IMG_3-20261201-090000", "last-run.log", "notes-2026",
                                                      "raccoon-icon-v2", "settings.json", "this one-20261001-111111"]


def test_no_work_folder_yet(tmp_path):
    A.clean_work(tmp_path / "work")
    assert not (tmp_path / "work").exists()
