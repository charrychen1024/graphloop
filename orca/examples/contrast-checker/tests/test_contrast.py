import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "contrast.py"


class ContrastCliTest(unittest.TestCase):
    def run_cli(self, *args):
        with tempfile.TemporaryDirectory() as workdir:
            return subprocess.run(
                [sys.executable, str(SCRIPT)] + list(args),
                capture_output=True,
                text=True,
                encoding="utf-8",
                cwd=workdir,
            )

    def expected_output(self, ratio, aa_normal, aa_large, aaa_normal, aaa_large):
        return (
            "ratio=" + ratio + "\n"
            "aa_normal=" + aa_normal + "\n"
            "aa_large=" + aa_large + "\n"
            "aaa_normal=" + aaa_normal + "\n"
            "aaa_large=" + aaa_large + "\n"
        )

    def assert_success(self, result, expected):
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout, expected)

    def assert_valid(self, *args):
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertTrue(result.stdout.startswith("ratio="))
        return result

    def assert_invalid(self, *args):
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertNotEqual(result.stderr, "")
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(result.stderr.startswith("usage:"))
        self.assertIn("contrast:", result.stderr)

    def test_black_on_white_all_pass(self):
        result = self.run_cli("#000000", "#ffffff")
        self.assert_success(result, self.expected_output("21.00", "PASS", "PASS", "PASS", "PASS"))

    def test_gray_777_on_white(self):
        result = self.run_cli("#777777", "#ffffff")
        self.assert_success(result, self.expected_output("4.48", "FAIL", "PASS", "FAIL", "FAIL"))

    def test_short_hex_equivalence(self):
        short = self.run_cli("#fff", "#000")
        long = self.run_cli("#ffffff", "#000000")
        self.assert_success(short, self.expected_output("21.00", "PASS", "PASS", "PASS", "PASS"))
        self.assertEqual(short.stdout, long.stdout)
        short_abc = self.run_cli("#abc", "#000")
        long_abc = self.run_cli("#aabbcc", "#000000")
        self.assert_success(short_abc, self.expected_output("10.69", "PASS", "PASS", "PASS", "PASS"))
        self.assertEqual(short_abc.stdout, long_abc.stdout)

    def test_argument_order_symmetry(self):
        for foreground, background in (
            ("#777777", "#ffffff"),
            ("#ff0000", "#ffffff"),
            ("#123456", "#abcdef"),
        ):
            with self.subTest(foreground=foreground, background=background):
                forward = self.assert_valid(foreground, background)
                backward = self.assert_valid(background, foreground)
                self.assertEqual(forward.stdout, backward.stdout)

    def test_known_wcag_thresholds(self):
        cases = (
            ("#ff0000", "#ffffff", "4.00", "FAIL", "PASS", "FAIL", "FAIL"),
            ("#0000ff", "#ffffff", "8.59", "PASS", "PASS", "PASS", "PASS"),
            ("#767676", "#ffffff", "4.54", "PASS", "PASS", "FAIL", "PASS"),
            ("#595959", "#ffffff", "7.00", "PASS", "PASS", "PASS", "PASS"),
            ("#aaaaaa", "#ffffff", "2.32", "FAIL", "FAIL", "FAIL", "FAIL"),
            ("#808080", "#ffffff", "3.95", "FAIL", "PASS", "FAIL", "FAIL"),
        )
        for foreground, background, ratio, aa_normal, aa_large, aaa_normal, aaa_large in cases:
            with self.subTest(foreground=foreground, background=background):
                result = self.run_cli(foreground, background)
                expected = self.expected_output(ratio, aa_normal, aa_large, aaa_normal, aaa_large)
                self.assert_success(result, expected)

    def test_exact_output_format(self):
        result = self.run_cli("#000000", "#ffffff")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 5)
        keys = [line.split("=", 1)[0] for line in lines]
        self.assertEqual(keys, ["ratio", "aa_normal", "aa_large", "aaa_normal", "aaa_large"])
        ratio_value = lines[0].split("=", 1)[1]
        self.assertRegex(ratio_value, r"^\d+\.\d{2}$")
        for line in lines[1:]:
            self.assertIn(line.split("=", 1)[1], ("PASS", "FAIL"))
        self.assertTrue(result.stdout.endswith("\n"))
        self.assertFalse(result.stdout.endswith("\n\n"))

    def test_invalid_lengths_and_missing_hash(self):
        self.assert_valid("#000000", "#ffffff")
        for value in ("#12", "#1234", "#12345", "#1234567", "000000", "ffffff", "#", ""):
            with self.subTest(value=value):
                self.assert_invalid(value, "#ffffff")

    def test_invalid_hex_digits(self):
        self.assert_valid("#000000", "#ffffff")
        for value in ("#GGGGGG", "#gggggg", "#12g456", "#12345g", "#-12345", "#+12345"):
            with self.subTest(value=value):
                self.assert_invalid(value, "#ffffff")

    def test_invalid_whitespace_and_extra_arguments(self):
        self.assert_valid("#000000", "#ffffff")
        cases = (
            (" #fff", "#000"),
            ("#fff ", "#000"),
            ("\t#fff", "#000"),
            ("#fff\n", "#000"),
            (),
            ("#fff",),
            ("#fff", "#000", "#fff"),
        )
        for args in cases:
            with self.subTest(args=args):
                self.assert_invalid(*args)

    def test_case_insensitive_hex(self):
        mixed = self.assert_valid("#AbCdEf", "#000000")
        lower = self.assert_valid("#abcdef", "#000000")
        self.assertEqual(mixed.stdout, lower.stdout)
        short_mixed = self.assert_valid("#AbC", "#000")
        short_lower = self.assert_valid("#aabbcc", "#000000")
        self.assertEqual(short_mixed.stdout, short_lower.stdout)
        upper = self.run_cli("#FFF", "#000")
        self.assert_success(upper, self.expected_output("21.00", "PASS", "PASS", "PASS", "PASS"))


if __name__ == "__main__":
    unittest.main()