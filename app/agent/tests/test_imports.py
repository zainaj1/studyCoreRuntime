"""Exercise imports in fresh processes, including the deployed CodeZip layout."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]


class ImportTests(unittest.TestCase):
    def run_import_check(self, root):
        code = '''
import importlib
import pkgutil
import sys
import types
from pathlib import Path

root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root))
# Another project may already own any of these generic top-level names.
for name in ("tools", "agents", "config", "models", "model", "services", "memory", "parse"):
    sys.modules[name] = types.ModuleType(name)
import studycore_runtime
for info in pkgutil.walk_packages(studycore_runtime.__path__, studycore_runtime.__name__ + "."):
    module = importlib.import_module(info.name)
    assert Path(module.__file__).is_relative_to(root), module.__file__
import main
from studycore_runtime.runtime import app, invoke
assert main.app is app
assert main.invoke is invoke
'''
        env = os.environ.copy()
        env.pop('GATEWAY_URL', None)
        result = subprocess.run(
            [sys.executable, '-I', '-c', code, str(root)],
            cwd=root, env=env, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_imports_do_not_use_other_projects_top_level_packages(self):
        self.run_import_check(APP_ROOT)

    def test_codezip_entrypoint_with_only_shipped_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copy2(APP_ROOT / 'main.py', root)
            shutil.copytree(
                APP_ROOT / 'studycore_runtime', root / 'studycore_runtime',
                ignore=shutil.ignore_patterns('__pycache__'),
            )
            self.run_import_check(root)
