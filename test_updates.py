"""Обновление. В сеть тест не ходит и чужие программы не запускает."""
import hashlib
import io
import json
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import updates

ADDRESS = f"https://github.com/{updates.REPO}/releases/download/v9.0.0/"


def asset(name, data, **changes):
    return {"name": name, "state": "uploaded", "size": len(data),
            "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
            "browser_download_url": ADDRESS + name, **changes}


def archive():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name in ("DesktopWidget.exe", "_internal/lib.dll", "LICENSE.txt"):
            z.writestr("DesktopWidget/" + name, "новое")
    return out.getvalue()


class UpdateTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / "Мой виджет"
        self.home.mkdir()
        self.base, self.ready = self.home / updates.FOLDER, self.home / "widget.pid"
        for name, value in (("_used", False), ("_start", Mock())):
            change = patch.object(updates, name, value)
            change.start()
            self.addCleanup(change.stop)
        updates._start.return_value = Mock(returncode=0, **{"poll.return_value": 0})

    def net(self, data):
        """Вместо сети: отдаёт data двумя кусками."""
        def fetch(url, write, limit, stopped=lambda: False):
            write(data[:5])
            write(data[5:])
        return patch.object(updates, "fetch", fetch)

    def latest(self, **changes):
        data = {"tag_name": "v9.0.0", "body": "Новое\r\n\r\n---\r\n\r\nУстановка", "assets": [],
                **changes}
        with self.net(json.dumps(data).encode()):
            return updates.latest()

    def prepare(self, one, served=None, **changes):
        data = b"new exe" if one else archive()
        name = "DesktopWidget" + (".exe" if one else ".zip")
        release = self.latest(assets=[asset(name, data, **changes)])
        with self.net(data if served is None else served):
            return updates.prepare(release, self.home, one)

    def old(self, exe="DesktopWidget.exe"):
        """Прежняя версия в папке и настройки рядом."""
        (self.home / "_internal").mkdir()
        for name in (exe, "_internal/lib.dll", "LICENSE.txt", "config.json"):
            (self.home / name).write_text("старое", "utf-8")
        return self.home / exe

    def files(self):
        return {x.relative_to(self.home).as_posix(): x.read_text("utf-8")
                for x in self.home.rglob("*") if x.is_file() and self.base not in x.parents}

    def test_release(self):
        release = self.latest(assets=[asset("DesktopWidget.exe", b"123")])
        self.assertEqual((release.version, release.notes), ((9, 0, 0), "Новое"))
        self.assertEqual(release.files["DesktopWidget.exe"][1], 3)

    def test_strange_answers(self):
        for changes in ({"tag_name": "ночная"}, {"tag_name": None}, {"assets": None}):
            with self.subTest(changes), self.assertRaises(updates.Failed):
                self.latest(**changes)
        with self.net(b"<html>"), self.assertRaises(updates.Failed):
            updates.latest()

    def test_unsafe_files_are_ignored(self):
        for changes in ({"browser_download_url": "https://example.com/DesktopWidget.exe"},
                        {"digest": None}, {"digest": "md5:1"}, {"state": "new"}, {"size": 2**40}):
            with self.subTest(changes):
                found = self.latest(assets=[asset("DesktopWidget.exe", b"123", **changes)])
                self.assertEqual(found.files, {})
                with self.assertRaises(updates.Failed):
                    updates.prepare(found, self.home, True)

    def test_folder_without_write_access(self):
        self.assertEqual(updates.stuck(self.home), "")
        self.assertEqual(list(self.home.iterdir()), [])
        with patch.object(Path, "write_bytes", side_effect=OSError(28, "диск полон")):
            self.assertEqual(updates.stuck(self.home), "")
        with patch.object(Path, "mkdir", side_effect=PermissionError(13, "отказано")), \
                patch.object(Path, "write_bytes", side_effect=PermissionError(13, "отказано")), \
                self.assertRaises(updates.Failed) as caught:
            self.prepare(True)
        self.assertIn(str(self.home), str(caught.exception))
        self.assertNotIn("отказано", str(caught.exception))

    def test_damaged_download(self):
        self.old()
        before = self.files()
        for served in (b"", b"new ex", b"new exE"):
            with self.subTest(served), self.assertRaises(updates.Failed):
                self.prepare(True, served)
            self.assertFalse(self.base.exists())
        updates._start.assert_not_called()
        self.assertEqual(self.files(), before)

    def test_new_version_fails_its_check(self):
        self.old()
        before = self.files()
        updates._start.return_value.returncode = 1
        with self.assertRaises(updates.Failed):
            self.prepare(False)
        self.assertFalse(self.base.exists())
        self.assertEqual(self.files(), before)

    def install(self, one, opens, exe="DesktopWidget.exe"):
        target, new = self.old(exe), self.prepare(one)
        updates._start.side_effect = lambda *_: opens and self.ready.write_text("1") or \
            Mock(**{"poll.return_value": 1})
        updates._start.reset_mock()
        with patch.object(updates, "_start", updates._start):
            return updates.install(new, target, self.ready)

    def started(self):
        return [call.args[0].name for call in updates._start.call_args_list]

    def test_folder(self):
        self.assertTrue(self.install(False, True))
        self.assertEqual(self.files(), {
            "DesktopWidget.exe": "новое", "_internal/lib.dll": "новое", "LICENSE.txt": "новое",
            "config.json": "старое", "widget.pid": "1"})

    def test_renamed_single_file(self):
        self.assertTrue(self.install(True, True, "Мой.exe"))
        files = self.files()
        self.assertEqual((files["Мой.exe"], files["_internal/lib.dll"]), ("new exe", "старое"))
        self.assertNotIn("DesktopWidget.exe", files)
        self.assertEqual(self.started(), ["Мой.exe"])

    def test_old_version_returns(self):
        self.assertFalse(self.install(False, False))
        self.assertEqual(set(self.files().values()), {"старое"})
        self.assertEqual(self.started(), ["DesktopWidget.exe"] * 2)

    def test_old_version_returns_after_failed_rename(self):
        real, calls = updates._rename, []

        def rename(src, dst):
            calls.append(src)
            if len(calls) == 4:
                raise OSError("занят")
            real(src, dst)

        with patch.object(updates, "_rename", rename):
            self.assertFalse(self.install(False, True))
        self.ready.unlink()
        self.assertEqual(set(self.files().values()), {"старое"})
        self.assertEqual(len(self.files()), 4)

    def test_clean(self):
        with patch.object(updates.time, "sleep"):
            self.base.mkdir()
            updates.clean(self.home)
            self.assertFalse(self.base.exists())
            self.prepare(True)  # готовое к установке не трогаем
            updates.clean(self.home)
            self.assertTrue(self.base.exists())


if __name__ == "__main__":
    unittest.main()
