#!/usr/bin/env python3
"""Run the real pinned Lean parser; fixtures need no package or compiled outputs."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "check_imports", Path(__file__).with_name("check-imports.py"))
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)
LEAN = os.environ.get("LEAN", "lean")


class ImportHeadersTests(unittest.TestCase):
    def run_check(self, sources, *, raw=None, symlinks=None):
        with tempfile.TemporaryDirectory(prefix="project-imports-") as temporary:
            root = Path(temporary)
            (root / "EpsilonEridani").mkdir()
            (root / "EpsilonEridani.lean").write_text("module\n")
            for name, source in sources.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source)
            for name, source in (raw or {}).items():
                (root / name).write_bytes(source)
            for name, target in (symlinks or {}).items():
                (root / name).symlink_to(target)
            with contextlib.redirect_stdout(io.StringIO()) as output:
                status = check.main(["--root", str(root), "--lean", LEAN])
            return status, output.getvalue()

    def test_historical_missing_import_names(self):
        cases = [
            ("EpsilonEridani/AlgebraicTopology/DGLocalSystem/PathBimodule.lean",
             "EpsilonEridani.Topology.PathSpace.Moore.Between"),
            ("EpsilonEridani/Algebra/Category/GradedModuleCat/CartanMap/Duality.lean",
             "EpsilonEridani.Algebra.Category.GradedModuleCat.CartanMap.ExtEuler"),
            ("EpsilonEridani/AlgebraicGeometry/ModularCurve/LegendreLine.lean",
             "EpsilonEridani.AlgebraicGeometry.EllipticCurve.FreyCurve"),
        ]
        sources = {file: f"module\npublic import {module}\n" for file, module in cases}
        status, output = self.run_check(sources)
        self.assertEqual(status, 1, output)
        for file, module in cases:
            self.assertIn(file, output)
            self.assertIn(f"missing project import {module}", output)
            self.assertIn(module.replace(".", "/") + ".lean", output)

    def test_same_candidate_root_orphans_and_external_packages(self):
        # No root imports: both importer and newly supplied dependency are orphans.
        status, output = self.run_check({
            "EpsilonEridani/Importer.lean": "module\npublic import EpsilonEridani.New\n"
                                     "import EpsilonEridani\nimport Mathlib.Tactic\nimport Std\n",
            "EpsilonEridani/New.lean": "module\n",
        })
        self.assertEqual(status, 0, output)
        self.assertIn("3 exact-candidate source(s)", output)

    def test_unchanged_importer_loses_dependency(self):
        status, output = self.run_check({
            "EpsilonEridani/Unchanged.lean": "module\nimport EpsilonEridani.Deleted\n"})
        self.assertEqual(status, 1, output)
        self.assertIn("missing project import EpsilonEridani.Deleted", output)

    def test_root_importer_is_checked(self):
        status, output = self.run_check({"EpsilonEridani.lean": "module\nimport EpsilonEridani.Gone\n"})
        self.assertEqual(status, 1, output)
        self.assertIn("EpsilonEridani.lean:", output)

    def test_pinned_lean_public_and_private_import_forms(self):
        # Plain `import` and `import all` are the pinned module system's private imports.
        # There is no `private import` keyword form at this pin.
        status, output = self.run_check({
            "EpsilonEridani/Forms.lean": "module\nprelude\npublic import EpsilonEridani.Dep\n"
                                  "import EpsilonEridani.Dep\nimport all EpsilonEridani.Dep\n",
            "EpsilonEridani/Dep.lean": "module\n",
        })
        self.assertEqual(status, 0, output)

    def test_public_import_all_is_rejected_by_the_pinned_frontend(self):
        status, output = self.run_check({
            "EpsilonEridani/Bad.lean": "module\npublic import all EpsilonEridani.Dep\n",
            "EpsilonEridani/Dep.lean": "module\n",
        })
        self.assertEqual(status, 1, output)
        self.assertIn("cannot use", output)
        self.assertIn("Lean import header does not parse at 2:", output)

    def test_comments_multiline_and_literals(self):
        status, output = self.run_check({
            "EpsilonEridani/Comments.lean": """module
/- import EpsilonEridani.Fake /- import EpsilonEridani.Nested -/ -/
-- import EpsilonEridani.Fake
-- meta import Lean
public /- nested /- hi -/ -/
import
/- hi -/ EpsilonEridani.Dep
/-! import EpsilonEridani.Fake -/
def text := "import EpsilonEridani.Fake"
def metaText := "meta import Lean"
def raw := r#"import EpsilonEridani.Fake"#
def quotedName := `import
def projection (x : Nat × Nat) := x.1
@[stacks 0B52 "import EpsilonEridani.Fake"]
theorem example' : True := trivial
""",
            "EpsilonEridani/Dep.lean": "module\n",
        })
        self.assertEqual(status, 0, output)

    def test_quoted_semantic_names(self):
        status, output = self.run_check({
            "EpsilonEridani/Quoted.lean": "module\nimport «EpsilonEridani».«Has.Dot»\n"
                                   "import EpsilonEridani.«Two Words»\nimport «EpsilonEridani.External»\n",
            "EpsilonEridani/Has.Dot.lean": "module\n",
            "EpsilonEridani/Two Words.lean": "module\n",
        })
        self.assertEqual(status, 0, output)
        status, output = self.run_check({
            "EpsilonEridani/Quoted.lean": "module\nimport «EpsilonEridani».«Gone.Dot»\n"})
        self.assertEqual(status, 1, output)
        self.assertIn("EpsilonEridani/Gone.Dot.lean", output)

    def test_malformed_and_ambiguous_inputs_fail_closed(self):
        headers = [
            "",
            "\ufeffmodule\nimport EpsilonEridani.Gone\n",
            "import EpsilonEridani.Gone\n",
            "meta import Lean\n",
            "module\nimport\n",
            "module\nimport EpsilonEridani.Gone.\n",
            "module\nimport /- unterminated EpsilonEridani.Gone\n",
            "module\nimport EpsilonEridani.«unterminated\n",
            "module\nimport allEpsilonEridani.Gone\n",
            "module\nimportEpsilonEridani.Gone\n",
            "module\npublic importEpsilonEridani.Gone\n",
        ]
        for header in headers:
            with self.subTest(header=header):
                status, output = self.run_check({"EpsilonEridani/Bad.lean": header})
                self.assertEqual(status, 1, output)
                self.assertIn("EpsilonEridani/Bad.lean", output)
                if "importEpsilonEridani.Gone" in header or "allEpsilonEridani.Gone" in header:
                    self.assertIn("missing project import EpsilonEridani.Gone:", output)

    def test_parser_disagreement_fails_even_when_dependency_exists(self):
        status, output = self.run_check({
            "EpsilonEridani/Bad.lean": "module\nimport allEpsilonEridani.Dep\n",
            "EpsilonEridani/Dep.lean": "module\n",
        })
        self.assertEqual(status, 1, output)
        self.assertIn("Lean and Lake disagree", output)

    def test_body_syntax_is_left_to_lake(self):
        # A core-only command parser cannot understand these valid Mathlib forms. The
        # preflight must read imports without trying to parse/elaborate the body.
        status, output = self.run_check({
            "EpsilonEridani/Lemma.lean": "module\nimport Mathlib\nlemma one : 1 = 1 := by norm_num\n",
            "EpsilonEridani/Variable.lean": "module\nimport Mathlib\nvariable {R : Type*}\n",
        })
        self.assertEqual(status, 0, output)

    def test_all_written_meta_import_forms_are_rejected(self):
        headers = [
            "module\nmeta import Lean\n",
            "module\npublic meta import Lean\n",
            "module\nmeta import all Lean\n",
            "module\nmeta import Init\n",
            "module\nprelude\npublic import Init\npublic meta import Init\n",
            "module\nmeta import «Lean.Odd Name»\n",
            "module\npublic meta import EpsilonEridani.Dep\n",
            "module\nmeta import all EpsilonEridani.Dep\n",
        ]
        sources = {f"EpsilonEridani/Meta{i}.lean": header for i, header in enumerate(headers)}
        sources["EpsilonEridani/Dep.lean"] = "module\n"
        status, output = self.run_check(sources)
        self.assertEqual(status, 1, output)
        self.assertNotIn("header does not parse", output)
        self.assertIn("`meta import Init` is not allowed", output)
        for i in range(len(headers)):
            self.assertIn(f"EpsilonEridani/Meta{i}.lean: `meta import", output)

    def test_root_meta_import_is_rejected_and_implicit_init_is_ignored(self):
        status, output = self.run_check({"EpsilonEridani.lean": "module\nmeta import Lean\n"})
        self.assertEqual(status, 1, output)
        self.assertIn("EpsilonEridani.lean: `meta import Lean` is not allowed", output)
        status, output = self.run_check({})
        self.assertEqual(status, 0, output)

    def test_direct_implementation_imports_are_rejected_in_all_forms(self):
        headers = [
            "module\nimport Lean\n", "module\npublic import Lean.Expr\n",
            "module\nimport all Lean.Elab.Tactic.Omega\n",
            "module\nimport Lake\n", "module\npublic import Lake.DSL\n",
            "module\nimport Mathlib.Lean\n", "module\nimport Mathlib.Lean.Expr.Basic\n",
            "module\npublic /- comment -/ import\n«Lean».«Expr»\n",
            "module\nimport Mathlib.«Lean».Expr.Basic\n",
            "module\nimportLean.Expr\n",
        ]
        sources = {f"EpsilonEridani/Tool{i}.lean": header for i, header in enumerate(headers)}
        status, output = self.run_check(sources)
        self.assertEqual(status, 1, output)
        for i in range(len(headers)):
            self.assertIn(f"EpsilonEridani/Tool{i}.lean: direct metaprogramming import", output)

    def test_semantic_import_prefixes_and_mathlib_tactics_remain_allowed(self):
        status, output = self.run_check({
            "EpsilonEridani/Math.lean": "module\nimport Mathlib\nimport Mathlib.Tactic\n"
                                "import Mathlib.Tactic.Module\nimport Leaning\n"
                                "import Lakefront\nimport Mathlib.Leaning\n"
                                "import «Lean.Expr»\nimport Mathlib.«Lean.Expr»\n",
        })
        self.assertEqual(status, 0, output)

    def test_root_direct_implementation_import_is_rejected(self):
        status, output = self.run_check({"EpsilonEridani.lean": "module\nimport Lean.Expr\n"})
        self.assertEqual(status, 1, output)
        self.assertIn("EpsilonEridani.lean: direct metaprogramming import Lean.Expr", output)

    def test_bad_utf8_and_symlinks_fail_closed(self):
        status, output = self.run_check({}, raw={"EpsilonEridani/Bad.lean": b"module\n\xff"})
        self.assertEqual(status, 1, output)
        status, output = self.run_check({}, symlinks={"EpsilonEridani/Linked.lean": "../EpsilonEridani.lean"})
        self.assertEqual(status, 1, output)
        self.assertIn("symlink", output)

    def test_missing_root_and_unreadable_inventory_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                check.inventory(Path(directory))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "EpsilonEridani").mkdir()
            (root / "EpsilonEridani.lean").write_text("module\n")
            with patch.object(check.os, "walk", side_effect=PermissionError("unreadable")):
                with self.assertRaises(PermissionError):
                    check.inventory(root)

    def test_incomplete_or_malformed_driver_reports_fail_closed(self):
        for stdout in ['{}', '{"checked": 0, "problems": []}',
                       '{"checked": 1, "problems": null}',
                       '{"checked": 1, "problems": [{"file": "other", "message": "bad"}]}',
                       'not JSON']:
            with self.subTest(stdout=stdout):
                result = subprocess.CompletedProcess([], 0, stdout, "")
                with patch.object(check.subprocess, "run", return_value=result):
                    status, output = self.run_check({})
                self.assertEqual(status, 2, output)

    def test_a_driver_panic_cannot_return_a_clean_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "EpsilonEridani").mkdir()
            (root / "EpsilonEridani.lean").write_text("module\n")
            driver = root / "Panic.lean"
            driver.write_text('import Lean\ndef main : IO Unit := do\n'
                              '  if (panic! "fixture" : Nat) == 0 then\n'
                              '    IO.println "{\\"checked\\":1,\\"problems\\":[]}"\n')
            with contextlib.redirect_stdout(io.StringIO()) as output:
                status = check.main(["--root", str(root), "--lean", LEAN,
                                     "--driver", str(driver)])
            self.assertEqual(status, 2, output.getvalue())
            self.assertIn("driver exited", output.getvalue())
            self.assertIn("fixture", output.getvalue())

    # Tools CI sets this while its fixture project still runs its own (not Tools-rendered) workflows.
    @unittest.skipIf(os.environ.get("EPSILONERIDANI_PROJECT_WORKFLOWS") == "own",
                     "the fixture project's pr-build.yml and ci.yml are not Tools-rendered")
    def test_workflow_runs_trusted_full_preflight_before_build_setup(self):
        workflows = Path(__file__).resolve().parent.parent / ".github/workflows"
        text = (workflows / "pr-build.yml").read_text()
        start = text.index("      - name: Preflight exact-candidate import headers")
        end = text.index("      - name:", start + 15)
        step = text[start:end]
        self.assertIn("python3 gate/scripts/check-imports.py --root pr", step)
        self.assertIn('$(cd pr && elan which lean)', step)
        self.assertNotIn("--changed", step)
        self.assertIn("steps.import_headers.outcome", text)
        self.assertIn("import header preflight failed", text)
        self.assertLess(start, text.index("      - name: Fetch Mathlib"))
        self.assertLess(start, text.index("      - name: Build exact candidate"))
        ci = (workflows / "ci.yml").read_text()
        self.assertLess(ci.index("run: python3 scripts/check-imports.py"),
                        ci.index("      - name: Build\n"))


if __name__ == "__main__":
    unittest.main()
