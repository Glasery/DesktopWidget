import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import lang
import winstat
from norms import Norms

module = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))


class LanguageTests(unittest.TestCase):
    def test_change_language_without_resampling(self):
        sampler = module["Sampler"].__new__(module["Sampler"])
        sampler.prev, sampler.times, sampler.at = {}, (0, 0), 0
        sampler.freq = Mock()
        sampler.norms = Norms.__new__(Norms)
        sampler.norms.db, sampler.norms.fast, sampler.norms.saved = {}, {}, float("inf")
        proc = SimpleNamespace(pid=42, name="app", cpu=1000, private=4 * 2**30)
        self.addCleanup(lang.use, lang.code)
        lang.use("en")
        with patch.object(winstat, "processes", return_value=[proc]) as read, \
                patch.object(winstat, "cpu_times", return_value=(0, 10**10)), \
                patch.object(winstat, "memory", return_value=(5 * 2**30, 8 * 2**30)), \
                patch.object(winstat, "pagefile", return_value=(0, 0)):
            data = sampler.read()
            data["mem_top"] = data["memory_rows"]()
            english = data["mem_top"][0]
            self.assertEqual(english[1], "4.0 GB")
            w = SimpleNamespace(data=data, cfg={}, reshape=Mock())
            module["Widget"].set_lang(w, "ru")
            self.assertNotIn("mem_top", data)
            russian = data["memory_rows"]()[0]
            self.assertEqual(russian[1], "4,0 ГБ")
            self.assertNotEqual(english[3], russian[3])
            read.assert_called_once()
