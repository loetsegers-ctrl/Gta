"""Backtest: hoe goed had het model het gedaan op wedstrijden die al gespeeld zijn?

Walk-forward: het model wordt elke week opnieuw getraind met alleen data van
vóór die week, en voorspelt dan de wedstrijden van die week. Zo is er geen
'kijken in de toekomst'. Er wordt gewed tegen de odds die vóór de wedstrijd
beschikbaar waren (niet de slotodds).
"""

from __future__ import annotations

import math
from datetime import timedelta

from .analyse import MODEL_GEWICHT, analyseer
from .data import Wedstrijd
from .model import Instellingen, Model


def backtest(historie: list[Wedstrijd], testdagen: int = 365, min_edge: float = 0.03,
             model_gewicht: float = MODEL_GEWICHT, inst: Instellingen | None = None,
             voortgang=None) -> dict:
    if not historie:
        raise ValueError("Geen data.")
    einde = historie[-1].datum
    start = einde - timedelta(days=testdagen)
    test = [w for w in historie if w.datum > start]
    # per week (maandag als start) groeperen
    weken: dict = {}
    for w in test:
        weken.setdefault(w.datum - timedelta(days=w.datum.weekday()), []).append(w)

    ll = {"model": 0.0, "markt": 0.0, "samen": 0.0}
    n_ll = 0
    bets = []
    for i, (maandag, wedstrijden) in enumerate(sorted(weken.items())):
        if voortgang:
            voortgang(i + 1, len(weken))
        training = [w for w in historie if w.datum < maandag]
        if len(training) < 100:
            continue
        model = Model(inst).fit(training, peildatum=maandag)
        for w in wedstrijden:
            if not (model.kent(w.thuis) and model.kent(w.uit)):
                continue
            a = analyseer(w, model, model_gewicht)
            uitkomst = "1" if w.doelpunten_thuis > w.doelpunten_uit else (
                "X" if w.doelpunten_thuis == w.doelpunten_uit else "2")
            over = w.doelpunten_thuis + w.doelpunten_uit > 2.5
            k = {x.markt: x for x in a["kansen"]}
            if k[uitkomst].markt_kans is not None:
                ll["model"] -= math.log(max(k[uitkomst].model, 1e-9))
                ll["markt"] -= math.log(max(k[uitkomst].markt_kans, 1e-9))
                ll["samen"] -= math.log(max(k[uitkomst].gecombineerd, 1e-9))
                n_ll += 1
            if not a["betrouwbaar"]:
                continue
            for x in a["kansen"]:
                if x.edge is None or x.edge < min_edge:
                    continue
                gewonnen = (x.markt == uitkomst) or (x.markt == "Over 2.5" and over) or (
                    x.markt == "Under 2.5" and not over)
                bets.append({"wedstrijd": w, "markt": x.markt, "odds": x.beste_odds,
                             "gem_odds": x.gem_odds, "edge": x.edge, "gewonnen": gewonnen,
                             "kelly": x.inzet_fractie})

    def roi(kolom):
        geldig = [b for b in bets if b[kolom]]
        if not geldig:
            return 0.0, 0
        winst = sum((b[kolom] - 1) if b["gewonnen"] else -1 for b in geldig)
        return winst / len(geldig), len(geldig)

    roi_max, n_bets = roi("odds")
    roi_gem, _ = roi("gem_odds")
    return {
        "periode": (start, einde),
        "wedstrijden": n_ll,
        "logloss": {k: v / n_ll for k, v in ll.items()} if n_ll else {},
        "bets": n_bets,
        "gewonnen": sum(b["gewonnen"] for b in bets),
        "roi_beste_odds": roi_max,
        "roi_gem_odds": roi_gem,
        "lijst": bets,
    }


def rapport(res: dict) -> str:
    s, e = res["periode"]
    r = [f"Backtest {s:%d-%m-%Y} t/m {e:%d-%m-%Y}: {res['wedstrijden']} wedstrijden"]
    if res["logloss"]:
        ll = res["logloss"]
        r.append("Log-loss 1X2 (lager = beter):  "
                 f"model {ll['model']:.4f} | markt {ll['markt']:.4f} | samen {ll['samen']:.4f}")
    r.append(f"Value bets: {res['bets']} (gewonnen {res['gewonnen']}), "
             f"ROI met beste odds {res['roi_beste_odds'] * 100:+.1f}%, "
             f"met gemiddelde odds {res['roi_gem_odds'] * 100:+.1f}%  (vlakke inzet 1 eenheid)")
    r.append("Een positieve ROI in het verleden is geen garantie voor de toekomst. "
             "Kleine aantallen bets zijn vooral ruis.")
    return "\n".join(r)
