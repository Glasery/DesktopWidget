import hashlib
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

import release_feed as feed


def response(data=b"", location=None):
    fp = io.BytesIO(data)
    fp.status = 302 if location else 200
    fp.headers = {"Location": location} if location else {}
    return fp


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder, self.cancelled = Path(tmp.name), Event()
        self.asset = {"name": "DesktopWidget.zip", "size": 3,
                      "digest": "sha256:" + hashlib.sha256(b"zip").hexdigest(),
                      "browser_download_url": feed.DOWNLOAD + "/v1.10.0/DesktopWidget.zip"}
        self.release = {"draft": False, "prerelease": False, "tag_name": "v1.10.0",
                        "assets": [self.asset]}
        opener = patch.object(feed, "build_opener")
        self.open = opener.start().return_value.open
        self.addCleanup(opener.stop)

    def fetch(self, *files, current=(1, 9, 0), single=False):
        self.open.side_effect = [response(json.dumps(self.release).encode()), *files]
        return feed.fetch(current, single, self.folder, self.cancelled)

    def test_numeric_version_and_redirect(self):
        url = "https://release-assets.githubusercontent.com/file?signature=123"
        tag, path = self.fetch(response(location=url), response(b"zip"))
        self.assertEqual((tag, path, path.read_bytes()),
                         ("v1.10.0", self.folder / "DesktopWidget.zip", b"zip"))
        self.assertEqual([c.args[0].full_url for c in self.open.call_args_list],
                         [feed.LATEST, self.asset["browser_download_url"], url])

    def test_keep_installed_format(self):
        self.assertIsNone(self.fetch(current=(1, 10, 0), single=True))
        self.assertIsNone(self.fetch(current=(2, 0, 0)))
        with self.assertRaises(ValueError):
            self.fetch(single=True)
        self.asset["name"] = "DesktopWidget.exe"
        self.asset["browser_download_url"] = feed.DOWNLOAD + "/v1.10.0/DesktopWidget.exe"
        _, path = self.fetch(response(b"zip"), single=True)
        self.assertEqual(path.name, "DesktopWidget.exe")

    def test_invalid_release(self):
        for field in ({"tag_name": "v1.10.0-rc"}, {"draft": True}, {"prerelease": True}):
            with self.subTest(field=field), patch.dict(self.release, field), self.assertRaises(ValueError):
                self.fetch()
        for field in ({"size": feed.MAX_FILE + 1}, {"digest": None},
                      {"browser_download_url": "https://github.com/elsewhere"}):
            with self.subTest(field=field), patch.dict(self.asset, field), self.assertRaises(ValueError):
                self.fetch()

    def test_redirect_must_stay_on_github_assets(self):
        for url in ("http://release-assets.githubusercontent.com/file",
                    "https://release-assets.githubusercontent.com.example.org/file",
                    "https://release-assets.githubusercontent.com@other.example/file"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.fetch(response(location=url))
        self.assertFalse(list(self.folder.iterdir()))

    def test_api_does_not_redirect(self):
        self.open.return_value = response(location="https://release-assets.githubusercontent.com/file")
        with self.assertRaises(OSError):
            feed.fetch((0, 0, 0), False, self.folder, self.cancelled)
        self.open.assert_called_once()

    def test_size_limit_even_without_content_length(self):
        self.open.return_value = response(b"x" * (feed.MAX_JSON + 1))
        with self.assertRaisesRegex(ValueError, "размер"):
            feed.fetch((0, 0, 0), False, self.folder, self.cancelled)

    def test_cleanup_after_transfer_errors(self):
        for data in (b"zi", b"ZIP", b"zip!", TimeoutError()):
            with self.subTest(data=data), self.assertRaises((ValueError, TimeoutError)):
                self.fetch(response(data) if isinstance(data, bytes) else data)
            self.assertFalse(list(self.folder.iterdir()))

    def test_cancel_during_read(self):
        file = response()

        def cancel(size):
            self.cancelled.set()
            return b"zip"

        file.read1 = cancel
        with self.assertRaises(InterruptedError):
            self.fetch(file)
        self.assertFalse(list(self.folder.iterdir()))

    def test_never_overwrite_existing_file(self):
        path = self.folder / self.asset["name"]
        path.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            self.fetch()
        self.assertEqual(path.read_bytes(), b"existing")
