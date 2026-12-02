import random
import unittest
from datetime import date, timedelta
from types import SimpleNamespace

from voetbalbot import ai, analyse, backtest, data
from voetbalbot.model import Model

CSV = """﻿Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,HxG,AxG,HS,AS,AvgH,AvgD,AvgA,MaxH,MaxD,MaxA,PSH,PSD,PSA,Avg>2.5,Avg<2.5,Max>2.5,Max<2.5
N1,07/08/2026,19:00,Ajax,PSV,1,2,A,1.1,1.9,10,14,2.5,3.6,2.6,2.6,3.8,2.7,2.55,3.7,2.65,1.6,2.3,1.65,2.4
N1,08/08/2026,20:00,Twente,AZ,,,,,,,,2.1,3.4,3.3,2.2,3.5,3.4,,,,1.8,2.0,1.85,2.05
"""


def nep_competitie(n_rondes=40, seed=1):
    """Synthetische competitie waarin 'Sterk' duidelijk de beste ploeg is."""
    rnd = random.Random(seed)
    kracht = {"Sterk": 0.6, "Goed": 0.2, "Gemiddeld": 0.0, "Matig": -0.2, "Zwak": -0.5, "Slecht": -0.6}
    ploegen = list(kracht)
    start = date(2025, 8, 1)
    wedstrijden = []
    for r in range(n_rondes):
        rnd.shuffle(ploegen)
        for i in range(0, len(ploegen), 2):
            t, u = ploegen[i], ploegen[i + 1]
            import math
            lh = math.exp(0.3 + 0.2 + kracht[t] - kracht[u] / 2)
            la = math.exp(0.3 + kracht[u] - kracht[t] / 2)

            def poisson(lam):
                k, p, l = 0, 1.0, math.exp(-lam)
                while True:
                    p *= rnd.random()
                    if p < l:
                        return k
                    k += 1
            gh, ga = poisson(lh), poisson(la)
            w = data.Wedstrijd("XX", start + timedelta(days=7 * r), "", t, u, gh, ga)
            w.odds = {"1": {"gem": 2.4, "max": 2.6}, "X": {"gem": 3.4, "max": 3.5},
                      "2": {"gem": 2.9, "max": 3.0}}
            wedstrijden.append(w)
    return wedstrijden


class TestData(unittest.TestCase):
    def test_lees_csv(self):
        w = data.lees_csv(CSV)
        self.assertEqual(len(w), 2)
        self.assertTrue(w[0].gespeeld)
        self.assertFalse(w[1].gespeeld)
        self.assertEqual(w[0].xg_uit, 1.9)
        self.assertEqual(w[0].odds["1"]["pinnacle"], 2.55)
        self.assertEqual(w[0].odds["Over 2.5"]["max"], 1.65)
        self.assertNotIn("pinnacle", w[1].odds["1"])

    def test_seizoen_code(self):
        self.assertEqual(data.seizoen_code(date(2026, 12, 2)), "2627")
        self.assertEqual(data.seizoen_code(date(2027, 3, 1)), "2627")
        self.assertEqual(data.vorige_seizoenen(2, date(2026, 12, 2)), ["2526", "2627"])


class TestModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.historie = nep_competitie()
        cls.model = Model().fit(cls.historie)

    def test_kansen_tellen_op(self):
        v = self.model.voorspel("Goed", "Matig")
        self.assertAlmostEqual(v["1"] + v["X"] + v["2"], 1.0, places=6)
        self.assertAlmostEqual(v["Over 2.5"] + v["Under 2.5"], 1.0, places=6)

    def test_sterke_ploeg_favoriet(self):
        v = self.model.voorspel("Sterk", "Slecht")
        self.assertGreater(v["1"], 0.6)
        self.assertEqual(self.model.ranglijst()[0][0], "Sterk")
        self.assertEqual(self.model.ranglijst()[-1][0] in ("Slecht", "Zwak"), True)

    def test_thuisvoordeel(self):
        self.assertGreater(self.model.thuis, 0)


class TestAnalyse(unittest.TestCase):
    def test_marktkansen_en_kelly(self):
        p = analyse.marktkansen([2.0, 3.5, 4.0])
        self.assertAlmostEqual(sum(p), 1.0)
        self.assertGreater(analyse.marge([2.0, 3.5, 4.0]), 0)
        self.assertEqual(analyse.kelly(0.4, 2.0), 0.0)        # geen value
        self.assertGreater(analyse.kelly(0.55, 2.0), 0.0)     # wel value
        self.assertLessEqual(analyse.kelly(0.9, 5.0), analyse.MAX_INZET_FRACTIE)

    def test_zoek_ploeg(self):
        ploegen = ["Ajax", "PSV Eindhoven", "AZ Alkmaar", "Man City", "Man United"]
        self.assertEqual(analyse.zoek_ploeg("psv", ploegen), "PSV Eindhoven")
        self.assertEqual(analyse.zoek_ploeg("ajax", ploegen), "Ajax")
        self.assertEqual(analyse.zoek_ploeg("Man Utd", ploegen), "Man United")

    def test_analyse_en_rapport(self):
        h = nep_competitie()
        m = Model().fit(h)
        w = data.Wedstrijd("XX", date(2026, 1, 1), "20:00", "Sterk", "Slecht",
                           odds={"1": {"gem": 1.5, "max": 1.6, "pinnacle": 1.52},
                                 "X": {"gem": 4.0, "max": 4.2, "pinnacle": 4.1},
                                 "2": {"gem": 6.0, "max": 6.5, "pinnacle": 6.2}})
        a = analyse.analyseer(w, m)
        k = {x.markt: x for x in a["kansen"]}
        self.assertAlmostEqual(sum(k[x].gecombineerd for x in "1X2"), 1.0, places=6)
        self.assertIsNone(k["Over 2.5"].edge)  # geen over/under-odds
        tekst = analyse.rapport(a, h, bankroll=100)
        self.assertIn("Sterk - Slecht", tekst)
        self.assertIn("Vorm Sterk", tekst)

    def test_backtest(self):
        res = backtest.backtest(nep_competitie(), testdagen=100)
        self.assertGreater(res["wedstrijden"], 0)
        self.assertIn("Log-loss", backtest.rapport(res))


class NepStream:
    def __init__(self, stop):
        self.text_stream = iter(["Geen ", "bet."])
        self.stop = stop

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return SimpleNamespace(stop_reason=self.stop, content=[])


class TestAI(unittest.TestCase):
    def test_onderzoek_met_pause_turn(self):
        try:
            import anthropic  # noqa: F401
        except ImportError:
            self.skipTest("anthropic niet geinstalleerd")
        aanroepen = []
        stops = iter(["pause_turn", "end_turn"])

        def stream(**kwargs):
            aanroepen.append(kwargs)
            return NepStream(next(stops))

        client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)))
        uit = []
        tekst = ai.onderzoek("Ajax - PSV", client=client, schrijf=uit.append)
        self.assertEqual(len(aanroepen), 2)
        self.assertEqual(aanroepen[0]["model"], ai.AI_MODEL)
        self.assertEqual(aanroepen[0]["tools"][0]["type"], "web_search_20260209")
        self.assertEqual(aanroepen[1]["messages"][-1]["role"], "assistant")
        self.assertIn("Geen bet.", tekst)


if __name__ == "__main__":
    unittest.main()
