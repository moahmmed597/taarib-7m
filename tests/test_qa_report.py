import csv
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("qa_report", ROOT / "scripts" / "qa_report.py")
qa = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qa)


def run(tmp: Path, *args) -> tuple[int, list[dict]]:
    out = tmp / "r.html"
    code = qa.main([*map(str, args), "--out", str(out), "--glossary", "none"])
    rows = list(csv.DictReader(open(out.with_suffix(".csv"), encoding="utf-8-sig")))
    return code, rows


def cats(rows):
    return {(r["category"], r["key"]) for r in rows}


class QaReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def write(self, name, text):
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_two_json_files_all_checks(self):
        en = self.write("en.json", json.dumps({
            "a": "You have {0} rounds", "b": "Gold: %d", "c": "<color=red>Run</color>", "d": "Line one\nLine two",
            "e": "Short label", "f": "Options", "g": "Options", "h": "Not here", "i": "OK there", "k": "DLSS4"}))
        ar = self.write("ar.json", json.dumps({
            "a": "لديك طلقات", "b": "الذهب: %s", "c": "<color=red>اهرب", "d": "سطر واحد",
            "e": "تسمية قصيرة جداً جداً جداً", "f": "الخيارات", "g": "الإعدادات", "i": "", "k": "DLSS4",
            "z": "زائد"}, ensure_ascii=False))
        code, rows = run(self.tmp, en, ar)
        found = cats(rows)
        self.assertEqual(code, 1)
        for item in [("tokens", "a"), ("tokens", "b"), ("tokens", "c"), ("newlines", "d"), ("length", "e"),
                     ("inconsistent", "g"), ("missing", "h"), ("untranslated", "i"), ("extra", "z")]:
            self.assertIn(item, found)
        self.assertNotIn(("untranslated", "k"), found)  # acronyms stay as they are
        self.assertTrue((self.tmp / "r.html").read_text(encoding="utf-8").startswith("<!doctype html>"))

    def test_clean_file_exits_zero_and_ratio_is_adjustable(self):
        en = self.write("en.csv", "id,text\n1,Press {0} to continue\n2,Load\n")
        ar = self.write("ar.csv", "id,text\n1,اضغط {0} للمتابعة إلى المرحلة التالية\n2,تحميل\n")
        code, rows = run(self.tmp, en, ar)
        self.assertEqual((code, cats(rows)), (0, {("length", "1")}))
        code, rows = run(self.tmp, en, ar, "--max-ratio", "3")
        self.assertEqual((code, rows), (0, []))
        code, rows = run(self.tmp, en, ar, "--max-ratio", "3", "--max-chars", "10")
        self.assertEqual(cats(rows), {("length", "1")})

    def test_table_mode_and_profiles(self):
        table = self.write("t.csv", "key,en,ar\nx,\\C[4]Hero\\C[0] wins,البطل يفوز\ny,Hi [player],مرحباً [player]\n")
        code, rows = run(self.tmp, "--table", table, "--profile", "rpgmaker")
        self.assertEqual((code, cats(rows)), (1, {("tokens", "x")}))

    def test_ini_and_text_files(self):
        en = self.write("en.ini", "[menu]\nstart=New Game\nquit = Quit\n")
        ar = self.write("ar.ini", "[menu]\nstart=لعبة جديدة\nquit = Quit\n")
        _, rows = run(self.tmp, en, ar)
        self.assertEqual(cats(rows), {("untranslated", "menu.quit")})
        en = self.write("en.txt", "Hello\nWorld\n")
        ar = self.write("ar.txt", "مرحباً\n")
        code, rows = run(self.tmp, en, ar)
        self.assertEqual((code, cats(rows)), (1, {("missing", "line 2")}))

    def test_units_mode_and_nested_tokens(self):
        units = self.write("u.jsonl", "\n".join(json.dumps(u, ensure_ascii=False) for u in [
            {"id": "u1", "source": '{Cost} <img id="{Icon}"></> {Name}', "target": '{Cost} <img id="{Icon}"></> {Name}'},
            {"id": "u2", "source": "Keep this", "target": "", "status": "extracted"},
            {"id": "u3", "source": "Skip", "target": "", "decision": "keep"},
            {"id": "u4", "source": "Short", "target": "نص طويل", "max_length": 5}]))
        _, rows = run(self.tmp, "--units", units)
        self.assertEqual(cats(rows), {("untranslated", "u2"), ("length", "u4")})
        self.assertEqual(qa.visible('<img id="{Icon}"></> {Name} Gold', "generic"), "Gold")

    def test_glossary_terms(self):
        glossary = self.write("g.yaml", "names:\n  Alan Wake: آلان ويك\nkeep_latin:\n  - DirectX\n")
        en = self.write("en.json", json.dumps({"a": "Alan Wake is here", "b": "Hello Alan Wake", "c": "DirectX"}))
        ar = self.write("ar.json", json.dumps({"a": "آلان ويك هنا", "b": "مرحباً ألان وايك", "c": "DirectX"},
                                              ensure_ascii=False))
        out = self.tmp / "g.html"
        qa.main([str(en), str(ar), "--out", str(out), "--glossary", str(glossary)])
        rows = list(csv.DictReader(open(out.with_suffix(".csv"), encoding="utf-8-sig")))
        self.assertEqual(cats(rows), {("glossary", "b")})


if __name__ == "__main__":
    unittest.main()
