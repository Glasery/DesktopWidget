import unittest

from winstat import Proc, cpu_delta


class CpuDeltaTests(unittest.TestCase):
    def setUp(self):
        self.old = Proc(42, "app.exe", 100, 0, 1000)

    def test_same_process(self):
        self.assertEqual(cpu_delta(self.old._replace(cpu=160), self.old), 60)
        self.assertEqual(cpu_delta(self.old, self.old), 0)

    def test_first_sample(self):
        self.assertEqual(cpu_delta(self.old, None), 100)

    def test_reused_pid_same_name(self):
        for cpu in (30, 100, 160):
            with self.subTest(cpu=cpu):
                current = self.old._replace(born=2000, cpu=cpu)
                self.assertEqual(cpu_delta(current, self.old), cpu)

    def test_different_pid(self):
        self.assertEqual(cpu_delta(self.old._replace(pid=43), self.old), 100)

    def test_counter_reset(self):
        self.assertEqual(cpu_delta(self.old._replace(cpu=30), self.old), 30)
