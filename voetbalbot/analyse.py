"""Wedstrijdanalyse: model + markt combineren, value zoeken, vorm en onderlinge duels."""

from __future__ import annotations

import difflib
from dataclasses import dataclass

from .data import Wedstrijd
from .model import Model

# Hoeveel het eigen model meetelt t.o.v. de marktkansen (de markt is erg sterk).
MODEL_GEWICHT = 0.25
KELLY_FRACTIE = 0.25        # kwart-Kelly: veel veiliger dan volle Kelly
MAX_INZET_FRACTIE = 0.02    # nooit meer dan 2% van je bankroll op één weddenschap
MIN_EDGE = 0.03             # pas vanaf 3% verwacht voordeel tonen als value


# ------------------------------------------------------------ odds-rekenwerk

def marktkansen(odds: list[float]) -> list[float]:
    """Bookmaker-odds -> kansen zonder marge (proportioneel genormaliseerd)."""
    inv = [1 / o for o in odds]
    totaal = sum(inv)
    return [x / totaal for x in inv]


def marge(odds: list[float]) -> float:
    return sum(1 / o for o in odds) - 1


def kelly(kans: float, odds: float) -> float:
    """Fractie van je bankroll volgens (fractionele) Kelly, begrensd."""
    if odds <= 1:
        return 0.0
    f = (kans * odds - 1) / (odds - 1)
    return max(0.0, min(f * KELLY_FRACTIE, MAX_INZET_FRACTIE))


def _beste_bron(odds_markt: dict) -> float | None:
    """Scherpste odds voor de 'echte' kans: Pinnacle, anders gemiddelde."""
    return odds_markt.get("pinnacle") or odds_markt.get("gem")


# ------------------------------------------------------------ ploegnamen

def zoek_ploeg(naam: str, ploegen: list[str]) -> str | None:
    naam_l = naam.lower().strip()
    for p in ploegen:
        if p.lower() == naam_l:
            return p
    bevat = [p for p in ploegen if naam_l in p.lower() or p.lower() in naam_l]
    if len(bevat) == 1:
        return bevat[0]
    match = difflib.get_close_matches(naam, ploegen, n=1, cutoff=0.6)
    if match:
        return match[0]
    lower = {p.lower(): p for p in ploegen}
    match = difflib.get_close_matches(naam_l, list(lower), n=1, cutoff=0.6)
    return lower[match[0]] if match else (bevat[0] if bevat else None)


# ------------------------------------------------------------ vorm & h2h

def vorm(ploeg: str, historie: list[Wedstrijd], n: int = 5) -> dict:
    gespeeld = [w for w in historie if ploeg in (w.thuis, w.uit)][-n:]
    reeks, punten, voor, tegen, xg_v, xg_t, xg_n = [], 0, 0, 0, 0.0, 0.0, 0
    for w in gespeeld:
        thuis = w.thuis == ploeg
        gv = w.doelpunten_thuis if thuis else w.doelpunten_uit
        gt = w.doelpunten_uit if thuis else w.doelpunten_thuis
        voor += gv
        tegen += gt
        if w.xg_thuis is not None:
            xg_v += w.xg_thuis if thuis else w.xg_uit
            xg_t += w.xg_uit if thuis else w.xg_thuis
            xg_n += 1
        if gv > gt:
            reeks.append("W"); punten += 3
        elif gv == gt:
            reeks.append("G"); punten += 1
        else:
            reeks.append("V")
    return {
        "reeks": "".join(reeks), "punten": punten, "voor": voor, "tegen": tegen,
        "xg_voor": xg_v / xg_n if xg_n else None, "xg_tegen": xg_t / xg_n if xg_n else None,
        "wedstrijden": [(w.datum, w.thuis, w.uitslag, w.uit) for w in gespeeld],
    }


def onderling(thuis: str, uit: str, historie: list[Wedstrijd], n: int = 6) -> list[Wedstrijd]:
    return [w for w in historie if {w.thuis, w.uit} == {thuis, uit}][-n:]


# ------------------------------------------------------------ analyse

@dataclass
class Kans:
    markt: str
    model: float
    markt_kans: float | None
    gecombineerd: float
    beste_odds: float | None
    gem_odds: float | None
    edge: float | None
    inzet_fractie: float

    @property
    def faire_odds(self) -> float:
        return 1 / self.gecombineerd if self.gecombineerd > 0 else float("inf")


GROEPEN = [("1", "X", "2"), ("Over 2.5", "Under 2.5")]


def analyseer(w: Wedstrijd, model: Model, model_gewicht: float = MODEL_GEWICHT) -> dict:
    voorspelling = model.voorspel(w.thuis, w.uit)
    kansen: list[Kans] = []
    for groep in GROEPEN:
        bron = [_beste_bron(w.odds.get(m, {})) for m in groep]
        mk = marktkansen(bron) if all(bron) else [None] * len(groep)
        for markt, p_markt in zip(groep, mk):
            p_model = voorspelling[markt]
            p = p_model if p_markt is None else model_gewicht * p_model + (1 - model_gewicht) * p_markt
            beste = w.odds.get(markt, {}).get("max")
            gem = w.odds.get(markt, {}).get("gem")
            edge = p * beste - 1 if beste else None
            kansen.append(Kans(markt, p_model, p_markt, p, beste, gem, edge,
                               kelly(p, beste) if beste else 0.0))
    return {"wedstrijd": w, "voorspelling": voorspelling, "kansen": kansen,
            "betrouwbaar": min(model.aantal.get(w.thuis, 0), model.aantal.get(w.uit, 0)) >= 10}


def value_bets(analyses: list[dict], min_edge: float = MIN_EDGE) -> list[tuple[dict, Kans]]:
    gevonden = [(a, k) for a in analyses for k in a["kansen"]
                if k.edge is not None and k.edge >= min_edge and a["betrouwbaar"]]
    return sorted(gevonden, key=lambda x: -x[1].edge)


# ------------------------------------------------------------ tekstrapport

def _pct(x: float | None) -> str:
    return f"{x * 100:5.1f}%" if x is not None else "   -  "


def _o(x: float | None) -> str:
    return f"{x:5.2f}" if x else "  -  "


def rapport(a: dict, historie: list[Wedstrijd], bankroll: float | None = None) -> str:
    w: Wedstrijd = a["wedstrijd"]
    v = a["voorspelling"]
    r = []
    r.append(f"{w.thuis} - {w.uit}   ({w.competitie}, {w.datum:%d-%m-%Y} {w.tijd})")
    if w.scheidsrechter:
        r.append(f"Scheidsrechter: {w.scheidsrechter}")
    r.append("")
    r.append(f"Verwachte goals (model): {w.thuis} {v['xg_thuis']:.2f} - {v['xg_uit']:.2f} {w.uit}")
    r.append("Meest waarschijnlijke uitslagen: "
             + ", ".join(f"{s} ({p * 100:.0f}%)" for p, s in v["scores"][:5]))
    r.append(f"Beide teams scoren: {v['BTTS ja'] * 100:.0f}%   Over 1.5: {v['Over 1.5'] * 100:.0f}%"
             f"   Over 3.5: {v['Over 3.5'] * 100:.0f}%")
    r.append("")
    r.append("Markt       Model   Markt   Samen  Faire  Gem.   Beste  Edge    Inzet")
    for k in a["kansen"]:
        edge = f"{k.edge * 100:+5.1f}%" if k.edge is not None else "   -  "
        inzet = ""
        if k.inzet_fractie > 0:
            inzet = f"{k.inzet_fractie * 100:.1f}%"
            if bankroll:
                inzet += f" = {bankroll * k.inzet_fractie:.2f}"
        r.append(f"{k.markt:<10} {_pct(k.model)} {_pct(k.markt_kans)} {_pct(k.gecombineerd)}"
                 f"  {_o(k.faire_odds)}  {_o(k.gem_odds)}  {_o(k.beste_odds)}  {edge}  {inzet}")
    if not a["betrouwbaar"]:
        r.append("\nLet op: weinig data voor een van beide ploegen; neem dit met een korrel zout.")
    r.append("")
    for ploeg in (w.thuis, w.uit):
        f = vorm(ploeg, historie)
        xg = ""
        if f["xg_voor"] is not None:
            xg = f", xG {f['xg_voor']:.2f}-{f['xg_tegen']:.2f} per duel"
        r.append(f"Vorm {ploeg}: {f['reeks'] or '-'} ({f['punten']} pnt, doelsaldo "
                 f"{f['voor']}-{f['tegen']}{xg})")
    h2h = onderling(w.thuis, w.uit, historie)
    if h2h:
        r.append("Onderling: " + ", ".join(f"{x.datum:%d-%m-%y} {x.thuis} {x.uitslag} {x.uit}"
                                           for x in h2h))
    return "\n".join(r)
