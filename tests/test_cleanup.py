import datetime as dt
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("cleanup", Path(__file__).resolve().parents[1] / ".github/scripts/cleanup_images.py")
cleanup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cleanup)
NOW = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)


def version(i, tags, age=90):
    return {
        "id": i,
        "name": f"sha256:{i:064x}",
        "created_at": (NOW - dt.timedelta(days=age)).isoformat(),
        "metadata": {"package_type": "container", "container": {"tags": tags}},
    }


class Retention(unittest.TestCase):
    def plan(self, versions, protected=(), release=False):
        return [v[0] for v in cleanup.plan(versions, 1, 30, set(protected), release, NOW)]

    def test_only_old_managed_versions(self):
        rows = [version(1, ["latest", "candidate-1-1"]),
                version(2, ["candidate-2-1"]),
                version(3, ["candidate-3-1"], 5),
                version(4, ["v1.0.0", "candidate-4-1"]),
                version(5, []),
                version(6, ["sha256-" + "0" * 64 + ".sig"]),
                version(7, ["build-7-1"])]
        self.assertEqual(self.plan(rows), [2])
        self.assertEqual(self.plan(rows, release=True), [7, 2])

    def test_explicit_digest_is_protected(self):
        old = version(2, ["candidate-2-1"])
        rows = [version(1, ["latest"]), old, version(3, ["candidate-3-1"], 5)]
        self.assertEqual(self.plan(rows, [old["name"]]), [])

    def test_no_latest_no_cleanup(self):
        self.assertEqual(self.plan([version(1, ["candidate-1-1"]), version(2, ["candidate-2-1"])]), [])

    def test_malformed_and_subject_are_protected(self):
        subject = version(4, ["candidate-4-1"])
        subject["metadata"]["container"]["subject"] = {"digest": version(1, ["latest"])["name"]}
        malformed = version(5, ["candidate-5-1"])
        malformed["created_at"] = "not-a-date"
        self.assertEqual(self.plan([version(1, ["latest"]), subject, malformed, version(3, ["candidate-3-1"], 5)]), [])

    def test_sha_release_requires_opt_in(self):
        rows = [version(1, ["latest"]), version(2, ["sha-" + "a" * 40]), version(3, ["candidate-3-1"], 5)]
        self.assertEqual(self.plan(rows), [])
        self.assertEqual(self.plan(rows, release=True), [2])


if __name__ == "__main__":
    unittest.main()
