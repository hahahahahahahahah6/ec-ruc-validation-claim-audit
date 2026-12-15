import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ec_ruc_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        self.assertEqual(claims("We validate the Ecuadorian RUC."), (True, False))
        self.assertEqual(claims("RUC validation is supported."), (True, False))
        self.assertEqual(claims("It does not validate RUC numbers."), (False, True))
        self.assertEqual(claims("No RUC checking is performed."), (False, True))
        self.assertEqual(
            claims("Does not validate ruc; verify ruc number."), (True, True))
        self.assertEqual(claims(prose("```\nvalidate ruc\n```")), (False, False))
        self.assertEqual(claims("Unrelated prose."), (False, False))

    def test_evidence(self):
        for source in (
            "import stdnum.ec.ruc\nstdnum.ec.ruc.validate(x)",
            "from stdnum.ec import ruc as card\ncard.is_valid(x)",
            "from stdnum.ec.ruc import validate as check\ncheck(x)",
            "from custom import is_valid_ruc\nis_valid_ruc(x)",
            "obj.check_ecuadorian_tax_number(x)",
        ):
            self.assertTrue(evidence(source), source)
        for source in (
            "from stdnum.ec.ruc import validate\nvalidate = other\nvalidate(x)",
            "from stdnum.ec import ruc\nruc = other\nruc.validate(x)",
            "def validate(x): pass\nvalidate(x)",
            "broken !",
        ):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "README.md").write_text("We validate RUC numbers.\n")
            (root / "tests").mkdir()
            (root / "tests/test_sample.py").write_text(
                "from stdnum.ec.ruc import validate\nvalidate(x)\n")
            self.assertEqual(audit(root)["findings"][0]["severity"], "MEDIUM")
            cmd = [sys.executable, "-m", "ec_ruc_validation_claim_audit",
                   "audit", temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))

            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True,
                                      capture_output=True)

            finding = "documented-ec-ruc-validation-claim-false"
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run("--fail-on", finding).returncode, 1)
            self.assertEqual(run("--ignore", finding).returncode, 0)
            self.assertEqual(
                json.loads(run("--json", "--verbose").stdout)["findings"][0]["id"],
                finding)
            (root / "app.py").write_text(
                "from stdnum.ec.ruc import is_valid\nis_valid(x)\n")
            (root / "README.md").write_text("It does not validate RUC.\n")
            self.assertEqual(audit(root)["findings"][0]["id"],
                             "documented-no-ec-ruc-validation-claim-false")
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run("--bad").returncode, 1)
            self.assertEqual(run(str(root / "missing")).returncode, 1)

    def test_self_audit(self):
        self.assertFalse(audit(ROOT)["findings"])
        self.assertEqual(
            claims(prose((ROOT / "README.md").read_text())), (False, False))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        result = subprocess.run(
            [sys.executable, "-m", "ec_ruc_validation_claim_audit", "--version"],
            env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "0.1.0"))


@unittest.skipUnless(importlib.util.find_spec("stdnum"),
                     "python-stdnum not installed")
class LiveFacts(unittest.TestCase):
    def test_ruc(self):
        from stdnum.ec import ruc
        from stdnum.exceptions import (
            InvalidChecksum, InvalidComponent, InvalidFormat, InvalidLength)
        for name in ("validate", "is_valid", "compact"):
            self.assertTrue(callable(getattr(ruc, name)), name)
        for name in ("format", "clean", "calc_check_digit", "split", "mask",
                     "info", "checksum"):
            self.assertFalse(hasattr(ruc, name), name)
        for value in ("1792060346001", "1010000006001", "1760000008001"):
            self.assertEqual(ruc.validate(value), value)
            self.assertTrue(ruc.is_valid(value))
        self.assertEqual(ruc.validate("1792060346-001"), "1792060346001")
        self.assertEqual(ruc.validate("179 2060346 001"), "1792060346001")
        self.assertEqual(ruc.compact("1792060346-001"), "1792060346001")
        cases = (
            (InvalidLength, ("", "179206034601", "179.2060346001")),
            (InvalidFormat, ("17920603460A1",)),
            (InvalidComponent, ("2510000006001", "1070000006001",
                                "1080000006001", "1792060346000",
                                "1010000006000")),
            (InvalidChecksum, ("1763154690001",)),
        )
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    ruc.validate(value)
                self.assertFalse(ruc.is_valid(value))


if __name__ == "__main__":
    unittest.main()
