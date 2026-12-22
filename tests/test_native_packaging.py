"""Native package target selection regressions."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest
from unittest.mock import patch


BUILDER_PATH = Path(__file__).resolve().parents[1] / 'packaging' / 'build_native.py'
SPEC = spec_from_file_location('build_native', BUILDER_PATH)
BUILDER = module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


class NativePackagingTests(unittest.TestCase):
    def test_linux_x64_uses_tar_gz_archive(self):
        with patch.object(BUILDER.sys, 'platform', 'linux'), \
                patch.object(BUILDER.platform, 'machine', return_value='x86_64'):
            self.assertEqual(BUILDER.target(), ('linux-x86_64', 'tar.gz'))

    def test_macos_arm64_uses_zip_archive(self):
        with patch.object(BUILDER.sys, 'platform', 'darwin'), \
                patch.object(BUILDER.platform, 'machine', return_value='arm64'):
            self.assertEqual(BUILDER.target(), ('macos-arm64', 'zip'))

    def test_windows_build_is_rejected_by_native_builder(self):
        with patch.object(BUILDER.sys, 'platform', 'win32'), \
                patch.object(BUILDER.platform, 'machine', return_value='AMD64'), \
                self.assertRaisesRegex(ValueError, 'natively'):
            BUILDER.target()


if __name__ == '__main__':
    unittest.main()
