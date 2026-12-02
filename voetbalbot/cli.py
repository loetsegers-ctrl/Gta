"""VoetbalBot - onderzoek naar voetbalwedstrijden en value-odds.

Voorbeelden:
    python -m voetbalbot competities
    python -m voetbalbot programma -c N1
    python -m voetbalbot analyse Ajax PSV
    python -m voetbalbot value --dagen 7 --bankroll 200
    python -m voetbalbot ranglijst -c E0
    python -m voetbalbot backtest -c N1
    python -m voetbalbot onderzoek Feyenoord "AZ Alkmaar"   # + AI-nieuwsonderzoek
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta

from . import ai, analyse, backtest, data
from .model import Model

WAARSCHUWING = (
    "Let op: dit zijn kansen, geen zekerheden. Bookmakers winnen op de lange termijn bijna "
    "altijd. Speel alleen met geld dat je kunt missen, zet limieten en stop als het geen "
    "plezier meer is. Hulp nodig? Loket Kansspel: 0800-0200 of loketkansspel.nl."
)

_modellen: dict[str, tuple[Model, list]] = {}


def model_voor(competitie: str, vernieuw: bool = False) -> tuple[Model, list]:
    if competitie not in _modellen:
        historie = data.historie(competitie, seizoenen=2, vernieuw=vernieuw)
        if not historie:
            raise SystemExit(f"Geen data gevonden voor competitie {competitie}.")
        _modellen[competitie] = (Model().fit(historie, peildatum=date.today()), historie)
    return _modellen[competitie]


def _programma(args) -> list[data.Wedstrijd]:
    wedstrijden = data.programma(args.competitie, vernieuw=args.vernieuw)
    if args.dagen:
        grens = date.today() + timedelta(days=args.dagen)
        wedstrijden = [w for w in wedstrijden if w.datum <= grens]
    return [w for w in wedstrijden if w.competitie in data.COMPETITIES]


def cmd_competities(args):
    for code, naam in data.COMPETITIES.items():
        print(f"{code:<4} {naam}")


def cmd_programma(args):
    wedstrijden = _programma(args)
    if not wedstrijden:
        print("Geen komende wedstrijden met odds gevonden (football-data zet ze meestal "
              "een paar dagen vooraf online).")
    for w in wedstrijden:
        o = w.odds
        odds = " ".join(f"{m}:{o[m]['gem']:.2f}" for m in ("1", "X", "2") if m in o and "gem" in o[m])
        print(f"{w.datum:%a %d-%m} {w.tijd:>5}  {w.competitie:<4} {w.thuis} - {w.uit}   {odds}")


def _vind_wedstrijd(thuis: str, uit: str, competitie: str | None, vernieuw: bool):
    try:
        komend = data.programma(competitie, vernieuw=vernieuw)
    except Exception:
        komend = []
    for w in komend:
        if w.competitie not in data.COMPETITIES:
            continue
        ploegen = [w.thuis, w.uit]
        if analyse.zoek_ploeg(thuis, ploegen) == w.thuis and analyse.zoek_ploeg(uit, ploegen) == w.uit:
            return w
    if not competitie:
        # zoek de competitie waarin beide ploegen voorkomen
        for code in data.COMPETITIES:
            try:
                model, _ = model_voor(code, vernieuw)
            except SystemExit:
                continue
            ploegen = list(model.aanval)
            t, u = analyse.zoek_ploeg(thuis, ploegen), analyse.zoek_ploeg(uit, ploegen)
            if t and u and t != u:
                competitie = code
                break
        else:
            raise SystemExit("Ploegen niet gevonden. Geef de competitie mee met -c (zie 'competities').")
    model, _ = model_voor(competitie, vernieuw)
    ploegen = list(model.aanval)
    t, u = analyse.zoek_ploeg(thuis, ploegen), analyse.zoek_ploeg(uit, ploegen)
    if not t or not u:
        raise SystemExit(f"Ploeg niet gevonden in {competitie}. Bekende ploegen: {', '.join(sorted(ploegen))}")
    print("(Geen odds gevonden voor deze wedstrijd: alleen modelkansen.)\n")
    return data.Wedstrijd(competitie, date.today(), "", t, u)


def _analyse_tekst(args) -> str:
    w = _vind_wedstrijd(args.thuis, args.uit, args.competitie, args.vernieuw)
    model, historie = model_voor(w.competitie, args.vernieuw)
    a = analyse.analyseer(w, model, args.model_gewicht)
    return analyse.rapport(a, historie, args.bankroll)


def cmd_analyse(args):
    print(_analyse_tekst(args))
    print("\n" + WAARSCHUWING)


def cmd_onderzoek(args):
    tekst = _analyse_tekst(args)
    print(tekst)
    print("\n--- AI-onderzoek (Claude zoekt het laatste nieuws) ---\n")
    ai.onderzoek(tekst)
    print("\n" + WAARSCHUWING)


def cmd_value(args):
    wedstrijden = _programma(args)
    analyses = []
    for w in wedstrijden:
        try:
            model, _ = model_voor(w.competitie, args.vernieuw)
        except SystemExit:
            continue
        if model.kent(w.thuis) and model.kent(w.uit):
            analyses.append(analyse.analyseer(w, model, args.model_gewicht))
    bets = analyse.value_bets(analyses, args.min_edge)
    print(f"{len(analyses)} wedstrijden geanalyseerd, {len(bets)} mogelijke value bets "
          f"(edge >= {args.min_edge * 100:.0f}%):\n")
    for a, k in bets[: args.top]:
        w = a["wedstrijd"]
        inzet = f"{k.inzet_fractie * 100:.1f}% bankroll"
        if args.bankroll:
            inzet += f" = {args.bankroll * k.inzet_fractie:.2f}"
        print(f"{w.datum:%d-%m} {w.competitie:<4} {w.thuis} - {w.uit}: {k.markt:<9} "
              f"beste odds {k.beste_odds:.2f} (faire odds {k.faire_odds:.2f}, "
              f"edge {k.edge * 100:+.1f}%) -> {inzet}")
    print("\nDe 'beste odds' zijn het hoogste aanbod over alle bookmakers; jouw bookmaker "
          "biedt misschien minder. Check altijd de actuele odds en bereken de edge opnieuw.")
    print(WAARSCHUWING)


def cmd_ranglijst(args):
    model, _ = model_voor(args.competitie or "N1", args.vernieuw)
    print(f"Sterkte volgens het model (thuisvoordeel {model.thuis:+.2f}, rho {model.rho:+.2f})")
    print(f"{'#':>2} {'Ploeg':<20} {'Aanval':>7} {'Verded.':>7} {'Totaal':>7}")
    for i, (p, a, d) in enumerate(model.ranglijst(), 1):
        print(f"{i:>2} {p:<20} {a:+7.2f} {d:+7.2f} {a + d:+7.2f}")


def cmd_backtest(args):
    comp = args.competitie or "N1"
    historie = data.historie(comp, seizoenen=3, vernieuw=args.vernieuw)
    res = backtest.backtest(historie, testdagen=args.dagen or 365, min_edge=args.min_edge,
                            model_gewicht=args.model_gewicht,
                            voortgang=lambda i, n: print(f"\rWeek {i}/{n}", end="", flush=True))
    print("\r" + backtest.rapport(res))


def maak_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="voetbalbot", description="Onderzoek naar voetbalwedstrijden en value-odds.")
    p.add_argument("--vernieuw", action="store_true", help="data opnieuw downloaden")
    sub = p.add_subparsers(dest="opdracht")

    def gemeen(s):
        s.add_argument("-c", "--competitie", help="competitiecode, bv. N1 of E0")
        s.add_argument("--bankroll", type=float, help="je bankroll, om inzetten te berekenen")
        s.add_argument("--model-gewicht", type=float, default=analyse.MODEL_GEWICHT,
                       help="aandeel van het model t.o.v. de markt (0-1)")
        s.add_argument("--min-edge", type=float, default=analyse.MIN_EDGE)
        s.add_argument("--dagen", type=int, help="aantal dagen vooruit (of terug bij backtest)")
        s.add_argument("--vernieuw", action="store_true", help="data opnieuw downloaden")

    sub.add_parser("competities", help="lijst met competitiecodes").set_defaults(fn=cmd_competities)
    s = sub.add_parser("programma", help="komende wedstrijden met odds"); gemeen(s); s.set_defaults(fn=cmd_programma)
    for naam, fn, uitleg in (("analyse", cmd_analyse, "analyse van één wedstrijd"),
                             ("onderzoek", cmd_onderzoek, "analyse + AI-nieuwsonderzoek met Claude")):
        s = sub.add_parser(naam, help=uitleg)
        s.add_argument("thuis"); s.add_argument("uit"); gemeen(s); s.set_defaults(fn=fn)
    s = sub.add_parser("value", help="zoek value bets in het komende programma"); gemeen(s)
    s.add_argument("--top", type=int, default=25); s.set_defaults(fn=cmd_value)
    s = sub.add_parser("ranglijst", help="sterkte van alle ploegen"); gemeen(s); s.set_defaults(fn=cmd_ranglijst)
    s = sub.add_parser("backtest", help="test het model op het verleden"); gemeen(s); s.set_defaults(fn=cmd_backtest)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = maak_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "fn", None):
        parser.print_help()
        print("\nVoorbeeld:  python -m voetbalbot value --dagen 7 --bankroll 100")
        return 0
    args.fn(args)
    return 0
