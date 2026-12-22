"""Platform-specific application data directory regressions."""
import os
from pathlib import PurePosixPath
import unittest
from unittest.mock import patch

from endoscopy import ui


class PosixPathFactory:
    def __new__(cls, value):
        return PurePosixPath(value)

    @staticmethod
    def home():
        return PurePosixPath('/home/test-user')


class PlatformPathTests(unittest.TestCase):
    def test_linux_uses_absolute_xdg_data_home(self):
        with patch.object(ui.sys, 'platform', 'linux'), \
                patch.object(ui, 'Path', PosixPathFactory), \
                patch.dict(os.environ, {'XDG_DATA_HOME': '/mnt/user-data'}, clear=True):
            self.assertEqual(
                ui.library_location(False),
                PurePosixPath('/mnt/user-data/Equine Endoscopy'),
            )

    def test_linux_ignores_relative_xdg_data_home(self):
        with patch.object(ui.sys, 'platform', 'linux'), \
                patch.object(ui, 'Path', PosixPathFactory), \
                patch.dict(os.environ, {'XDG_DATA_HOME': 'relative/data'}, clear=True):
            self.assertEqual(
                ui.library_location(True),
                PurePosixPath('/home/test-user/.local/share/Equine Endoscopy Demo'),
            )

    def test_macos_uses_application_support(self):
        with patch.object(ui.sys, 'platform', 'darwin'), \
                patch.object(ui, 'Path', PosixPathFactory), \
                patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                ui.library_location(False),
                PurePosixPath('/home/test-user/Library/Application Support/Equine Endoscopy'),
            )


if __name__ == '__main__':
    unittest.main()
