import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pynvml

Gpu = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))["Gpu"]


class GpuTests(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        for key in ("NVMLError", "NVML_ERROR_GPU_IS_LOST", "NVML_ERROR_UNINITIALIZED"):
            setattr(self.api, key, getattr(pynvml, key))
        self.api.nvmlDeviceGetName.return_value = "NVIDIA Test"
        self.api.nvmlDeviceGetUtilizationRates.return_value = SimpleNamespace(gpu=18)
        self.api.nvmlDeviceGetPowerUsage.return_value = 12000
        override = patch.dict(Gpu.read.__globals__, pynvml=self.api)
        override.start()
        self.addCleanup(override.stop)

    def test_unsupported_sensor_preserves_device(self):
        gpu = Gpu()
        self.api.nvmlDeviceGetFanSpeed.side_effect = pynvml.NVMLError(pynvml.NVML_ERROR_NOT_SUPPORTED)
        values = gpu.read()
        self.assertIsNone(values["fan"])
        self.assertEqual(values["util"], 18)
        self.api.nvmlShutdown.assert_not_called()

    def test_device_loss_retries_after_delay(self):
        with patch("time.monotonic", return_value=100) as clock:
            gpu = Gpu()
            fn = self.api.nvmlDeviceGetUtilizationRates
            fn.side_effect = pynvml.NVMLError(pynvml.NVML_ERROR_GPU_IS_LOST)
            clock.return_value = 200
            self.assertIsNone(gpu.read())
            self.api.nvmlShutdown.assert_called_once()
            fn.side_effect = None
            clock.return_value = 229
            self.assertIsNone(gpu.read())
            self.api.nvmlInit.assert_called_once()
            clock.return_value = 230
            self.assertEqual(gpu.read()["util"], 18)
            self.assertEqual(self.api.nvmlInit.call_count, 2)
