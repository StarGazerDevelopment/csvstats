import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from csvstats.cli import main
from csvstats.profile import drop_null_rows, infer_type, profile_path, profile_rows, quantile


def _write(tmp, name, text):
    path = os.path.join(tmp, name)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    return path


class TestInference(unittest.TestCase):
    def test_types(self):
        self.assertEqual(infer_type(["1", "2", "3"]), ("int", False))
        self.assertEqual(infer_type(["1", "2.5", "3"]), ("float", False))
        self.assertEqual(infer_type(["1.5", "2.5"]), ("float", False))
        self.assertEqual(infer_type(["2024-01-01", "2024-02-03"]), ("date", False))
        self.assertEqual(infer_type(["true", "FALSE", "yes"]), ("bool", False))
        self.assertEqual(infer_type(["", "  "]), ("empty", False))
        self.assertEqual(infer_type(["abc", "def"]), ("string", False))
        t, mixed = infer_type(["1", "2", "x", "4"])
        self.assertEqual(t, "string")
        self.assertTrue(mixed)
        self.assertEqual(infer_type(["1.0", "2.5", "x"]), ("string", True))

    def test_quantile(self):
        self.assertEqual(quantile([1, 2, 3, 4, 5], 0.5), 3.0)
        self.assertEqual(quantile([10], 0.25), 10.0)
        with self.assertRaises(ValueError):
            quantile([], 0.5)
        with self.assertRaises(ValueError):
            quantile([1, 2], 1.5)


class TestProfile(unittest.TestCase):
    def test_profile_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "data.csv", (
                "name,x,y,flag\n"
                "a,1,2.5,true\n"
                "b,2,4.5,false\n"
                "c,3,6.5,true\n"
                "a,1,2.5,true\n"
                ",5,,\n"
            ))
            result = profile_path(path)
            self.assertEqual(result["row_count"], 5)
            self.assertEqual(result["duplicate_rows"], 1)
            cols = {c["name"]: c for c in result["columns"]}
            self.assertEqual(cols["x"]["type"], "int")
            self.assertEqual(cols["y"]["type"], "float")
            self.assertEqual(cols["flag"]["type"], "bool")
            self.assertEqual(cols["name"]["nulls"], 1)
            self.assertAlmostEqual(cols["y"]["mean"], (2.5 + 4.5 + 6.5 + 2.5) / 4)
            self.assertEqual(cols["x"]["median"], 2.0)
            self.assertEqual(cols["flag"]["top_values"][0], {"value": "true", "count": 3})
            # x and y are perfectly correlated on complete rows
            corr = result["pairwise_corr"][0]
            self.assertEqual({corr["a"], corr["b"]}, {"x", "y"})
            self.assertAlmostEqual(corr["r"], 1.0, places=6)

    def test_flags_and_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "d.csv", (
                "const,sparse,padded,num\n"
                "1,,a ,1\n"
                "1,,b ,2\n"
                "1,,c,3\n"
            ))
            result = profile_path(path)
            cols = {c["name"]: c for c in result["columns"]}
            self.assertIn("constant", cols["const"]["flags"])
            self.assertIn("high_null", cols["sparse"]["flags"])
            self.assertIn("whitespace_padded", cols["padded"]["flags"])
            sampled = profile_path(path, sample=1)
            self.assertEqual(sampled["row_count"], 1)

    def test_tsv_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "data.tsv", "a\tb\n1\t2\n3\t4\n")
            result = profile_path(path, delimiter="tab")
            self.assertEqual(result["row_count"], 2)
            self.assertEqual(result["columns"][0]["type"], "int")
            with self.assertRaises(ValueError):
                profile_path(os.path.join(tmp, "missing.csv"))
            empty = _write(tmp, "empty.csv", "")
            with self.assertRaises(ValueError):
                profile_path(empty)

    def test_drop_null_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "in.csv", "a,b\n1,2\n3,\n,5\n6,7\n")
            out = os.path.join(tmp, "out.csv")
            res = drop_null_rows(path, out)
            self.assertEqual(res["kept"], 2)
            self.assertEqual(res["dropped"], 2)
            with open(out, encoding="utf-8") as fh:
                lines = fh.read().strip().splitlines()
            self.assertEqual(len(lines), 3)
            out2 = os.path.join(tmp, "out2.csv")
            res2 = drop_null_rows(path, out2, min_non_null=1)
            self.assertEqual(res2["kept"], 4)

    def test_profile_rows_without_file(self):
        rows = [{"a": "1", "b": "x"}, {"a": "2", "b": "y"}]
        result = profile_rows(rows, ["a", "b"])
        self.assertEqual(result["row_count"], 2)
        self.assertEqual(result["columns"][0]["type"], "int")


class TestCli(unittest.TestCase):
    def test_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write(tmp, "data.csv", "x,y\n1,2\n2,4\n3,6\n")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["profile", "--path", path, "--json"])
            self.assertEqual(rc, 0)
            result = json.loads(buf.getvalue())
            self.assertEqual(result["row_count"], 3)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["corr", "--path", path, "--json"])
            self.assertEqual(rc, 0)
            pairs = json.loads(buf.getvalue())
            self.assertAlmostEqual(pairs[0]["r"], 1.0, places=6)

            out = os.path.join(tmp, "clean.csv")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["nulls", "--path", path, "--drop-out", out])
            self.assertEqual(rc, 0)
            self.assertIn("kept 3", buf.getvalue())

            self.assertEqual(main(["profile", "--path", os.path.join(tmp, "nope.csv")]), 2)


if __name__ == "__main__":
    unittest.main()
