"""Check reproducibility and exclusions with local, disposable directories."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from tools import package_source as source


class SourcePackageTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_archive_matches_public_sources(self):
        source.package(source.ROOT, self.root / "first")
        first = self.root / "first"
        inventory = json.loads((first / "FILES.json").read_bytes())
        names = (source.ROOT / source.LIST).read_text(encoding="ascii").splitlines()
        self.assertEqual([item["path"] for item in inventory], names)
        self.assertEqual(sum("/evidence/" in name for name in names), 30)
        with ZipFile(first / source.ARCHIVE) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.namelist(), sorted("hpc-mcp/" + n for n in [*names, "MANIFEST.sha256"]))
            for item in inventory:
                data = archive.read("hpc-mcp/" + item["path"])
                self.assertEqual(data, (source.ROOT / item["path"]).read_bytes())
                self.assertEqual(item["bytes"], len(data))
                self.assertEqual(item["sha256"], sha256(data).hexdigest())
            self.assertEqual(archive.read("hpc-mcp/MANIFEST.sha256"), (first / "MANIFEST.sha256").read_bytes())
            archive.extractall(self.root / "extraction")
        extracted = self.root / "extraction" / "hpc-mcp"
        (extracted / "tests" / "unlisted.py").write_text("unlisted", encoding="ascii")
        (extracted / ".local").mkdir()
        (extracted / ".local" / "excluded.txt").write_bytes(b"test")
        second = self.root / "second"
        source.package(extracted, second)
        for path in first.iterdir():
            self.assertEqual(path.read_bytes(), (second / path.name).read_bytes())
        with self.assertRaises(FileExistsError):
            source.package(extracted, first)

    def test_unsafe_and_missing_paths(self):
        (self.root / "tests").mkdir()
        (self.root / "README.md").write_bytes(b"sample")
        (self.root / "tests" / "other.py").write_bytes(b"sample")
        (self.root / "tests" / "alias.py").symlink_to(self.root / "README.md")
        (self.root / "cases").symlink_to(self.root / "tests", target_is_directory=True)
        for path in ("tests/alias.py", "cases/other.py", "tests/absent.py", "tests/../README.md",
                     "/README.md", "profiles/user", "tests/.env", "cases/runs/record.json",
                     "tools/__pycache__/file.pyc", ".venv/bin/python", "tests\\alias.py"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                source.read_source(self.root, path)

    def test_invalid_lists_never_publish(self):
        for names in (["LICENSE"], ["README.md", "LICENSE"], ["LICENSE", "LICENSE"], ["LICENSE", "license"]):
            with self.subTest(names=names):
                (self.root / source.LIST).write_text("\n".join(names), encoding="ascii")
                destination = self.root / "output"
                with self.assertRaises(ValueError):
                    source.package(self.root, destination)
                self.assertFalse(destination.exists())
