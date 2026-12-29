"""Unit tests of freecad.CutPlane.report (error reports for the Report view).

Run:  tests/run_unit.sh
"""
import os
import re
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "freecad", "CutPlane"))
import report  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


class Metadata:
    """Stands in for FreeCAD.Metadata, which reads package.xml in FreeCAD (the real one is
    checked in gui_test_panel.py)."""

    def __init__(self, path):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.Version = re.search(r"<version>([^<]+)</version>", text).group(1)
        self.Urls = [{"type": t, "location": u}
                     for t, u in re.findall(r'<url type="(\w+)"[^>]*>([^<]+)</url>', text)]


sys.modules["FreeCAD"] = types.SimpleNamespace(Metadata=Metadata, Version=lambda: ["1", "2", "3"])


class Clock:
    def __init__(self):
        self.t = 100.0
        self.jobs = []                  # (due, fn)

    def __call__(self):
        return self.t

    def later(self, seconds, fn):
        self.jobs.append((self.t + seconds, fn))

    def advance(self, seconds):
        """Move time on, running every job that falls due (and the jobs they schedule)."""
        end = self.t + seconds
        while True:
            due = sorted((j for j in self.jobs if j[0] <= end), key=lambda j: j[0])
            if not due:
                break
            job = due[0]
            self.jobs.remove(job)
            self.t = max(self.t, job[0])
            job[1]()
        self.t = end


def fail(kind=ValueError, msg="boom"):
    raise kind(msg)


def other_line():
    raise ValueError("boom")


class ReporterTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.lines = []
        self.r = report.Reporter(out=self.lines.append, later=self.clock.later, clock=self.clock, quiet=2.0)

    def raise_in(self, where, fn=fail, *args):
        try:
            fn(*args)
        except Exception:
            self.r.error(where)

    def test_first_report_is_full(self):
        self.raise_in("handles", fail, TypeError, "undefined curve type")
        self.assertEqual(len(self.lines), 1)
        text = self.lines[0]
        self.assertTrue(text.startswith("CutPlane handles: TypeError: undefined curve type\n"))
        self.assertIn("Traceback (most recent call last)", text)
        self.assertIn("in fail", text)                      # the line that raised
        version = re.search(r"<version>([^<]+)</version>", open(os.path.join(ROOT, "package.xml")).read()).group(1)
        self.assertIn("CutPlane %s · " % version, text)
        for name in ("Python ", "numpy ", "shapely "):
            self.assertIn(name, text)
        self.assertIn("/issues", text)                      # the bug tracker from package.xml
        self.assertTrue(text.endswith("\n"))

    def test_repeats_are_counted_and_summed_up_once(self):
        for _ in range(40):                                 # a drag: one error per mouse move
            self.raise_in("handles")
            self.clock.advance(0.05)
        self.assertEqual(len(self.lines), 1, "repeats print nothing while they go on")
        self.clock.advance(1.9)
        self.assertEqual(len(self.lines), 1, "not before the burst has been quiet for 2 s")
        self.clock.advance(0.2)
        self.assertEqual(len(self.lines), 2)
        self.assertEqual(self.lines[1], "CutPlane handles: the same error 39 more times (ValueError: boom)\n")
        self.clock.advance(60)
        self.assertEqual(len(self.lines), 2, "summed up once")
        self.raise_in("handles")                            # a later burst gets its own summary
        self.clock.advance(3)
        self.assertEqual(self.lines[2:], ["CutPlane handles: the same error 1 more time (ValueError: boom)\n"])
        self.assertEqual(len(self.clock.jobs), 0)

    def test_same_error_by_place_not_message(self):
        self.raise_in("update", fail, ValueError, "at 1.25 mm")
        self.raise_in("update", fail, ValueError, "at 3.5 mm")          # same line, other numbers
        self.assertEqual(len(self.lines), 1)
        self.raise_in("update", other_line)                              # another line: new
        self.raise_in("handles", fail, ValueError, "at 3.5 mm")          # another caller: new
        self.raise_in("update", fail, KeyError, "x")                     # another type: new
        self.assertEqual(len(self.lines), 4)
        self.r.flush()
        self.assertEqual(self.lines[4:], ["CutPlane update: the same error 1 more time (ValueError: at 1.25 mm)\n"])

    def test_flush(self):
        self.r.flush()
        self.raise_in("update")
        self.r.flush()
        self.assertEqual(len(self.lines), 1, "nothing to sum up without repeats")
        self.raise_in("update")
        self.raise_in("update")
        self.r.flush()
        self.assertEqual(self.lines[1], "CutPlane update: the same error 2 more times (ValueError: boom)\n")
        self.clock.advance(10)                              # the pending timer finds nothing more
        self.assertEqual(len(self.lines), 2)

    def test_never_raises(self):
        def broken(_text):
            raise RuntimeError("no console")
        r = report.Reporter(out=broken, later=self.clock.later, clock=self.clock)
        try:
            fail()
        except Exception:
            r.error("handles")                              # must not raise
        r.error("handles")                                  # no exception being handled: nothing
        self.r.error("handles")
        self.assertEqual(self.lines, [])

    def test_versions_line(self):
        v = report.versions()
        self.assertTrue(v.startswith("CutPlane "))
        self.assertNotIn("CutPlane ?", v)
        self.assertRegex(v, r"numpy \d")
        self.assertRegex(v, r"shapely \d")


if __name__ == "__main__":
    unittest.main()
