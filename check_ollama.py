"""Optional live integration check. Uses fictional alerts and never opens a workspace."""

import argparse
import json
import unittest

from engine import DEFAULT_PREFS, Invalid, ai_extract, match, parse_import

MODEL = "qwen2.5:1.5b"


class LiveExtraction(unittest.TestCase):
    def test_weekly_room(self):
        rows = ai_extract(
            "Garden room in Trinity. Rent £120 per week. Extra bills £25 per month. "
            "Deposit £500. Commute 18 minutes. https://example.org/rooms/Garden", MODEL
        )
        self.assertEqual(len(rows), 1)
        row = parse_import(json.dumps(rows), "json")[0]
        self.assertEqual(row["area"], "Trinity")
        self.assertEqual(row["url"], "https://example.org/rooms/Garden")
        self.assertEqual((row["deposit"], row["commute"]), (500, 18))
        self.assertEqual(match(row, DEFAULT_PREFS)["known_total"], 545)

    def test_included_bills(self):
        row, = ai_extract(
            "Bright double room in York for £535 per month, all bills included. Deposit £300.", MODEL
        )
        self.assertEqual((row["rent"], row["bills"], row["deposit"]), (535, 0, 300))
        self.assertIsNone(row["commute"])

    def test_unknown_costs(self):
        row, = ai_extract(
            "Loft room in Leith. Rent: £485 pcm. Contact the landlord to ask about bills.", MODEL
        )
        self.assertEqual((row["rent"], row["period"], row["url"]), (485, "monthly", ""))
        for key in ("bills", "commute", "deposit"):
            self.assertIsNone(row[key])

    def test_two_rooms(self):
        rows = ai_extract(
            "1. Single room in Bath. £450 per month, all bills included. Deposit £200.\n"
            "2. Double room in Bristol. £140 per week. Deposit £600. Monthly bills £55.", MODEL
        )
        self.assertEqual(
            [(r["rent"], r["period"], r["bills"], r["deposit"]) for r in rows],
            [(450, "monthly", 0, 200), (140, "weekly", 55, 600)],
        )

    def test_no_price(self):
        with self.assertRaisesRegex(Invalid, "rent and period"):
            ai_extract("Lovely room in Glasgow. Message to arrange a viewing. Price on request.", MODEL)

    def test_no_period(self):
        with self.assertRaisesRegex(Invalid, "rent and period"):
            ai_extract("Attic room in Durham. Rent £460. Bills included.", MODEL)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=MODEL, help="installed local Ollama model")
    MODEL = parser.parse_args().model
    print("Checking local Ollama with", MODEL, flush=True)
    unittest.main(argv=["check_ollama.py"], verbosity=2)
