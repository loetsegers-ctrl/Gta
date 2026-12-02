"""Statistisch model: Dixon-Coles (Poisson met correctie voor lage scores).

- Elke ploeg krijgt een aanvals- en verdedigingssterkte, plus een thuisvoordeel.
- Recente wedstrijden tellen zwaarder (halfwaardetijd instelbaar).
- Als er expected goals (xG) zijn, mengt het model doelpunten en xG; xG is
  stabieler en voorspelt beter dan alleen uitslagen.
- Uit de verwachte doelpunten volgt een kansmatrix voor elke uitslag, en
  daaruit de kansen op 1/X/2, over/under en beide teams scoren.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

from .data import Wedstrijd

MAX_GOALS = 10


@dataclass
class Instellingen:
    halfwaardetijd_dagen: float = 365.0
    xg_gewicht: float = 0.5        # 0 = alleen doelpunten, 1 = alleen xG
    regularisatie: float = 4.0     # trekt ploegen met weinig data naar het gemiddelde
    iteraties: int = 60
    nieuwkomer_prior: float = -0.15  # gepromoveerde ploegen zijn meestal zwakker


class Model:
    def __init__(self, instellingen: Instellingen | None = None):
        self.inst = instellingen or Instellingen()
        self.mu = 0.0
        self.thuis = 0.25
        self.aanval: dict[str, float] = {}
        self.verdediging: dict[str, float] = {}
        self.rho = 0.0
        self.aantal: dict[str, int] = {}

    # ------------------------------------------------------------ fitten
    def fit(self, wedstrijden: list[Wedstrijd], peildatum: date | None = None) -> "Model":
        wedstrijden = [w for w in wedstrijden if w.gespeeld
                       and (peildatum is None or w.datum < peildatum)]
        if not wedstrijden:
            raise ValueError("Geen gespeelde wedstrijden om het model op te trainen.")
        peildatum = peildatum or max(w.datum for w in wedstrijden)
        xi = math.log(2) / self.inst.halfwaardetijd_dagen
        g = self.inst.xg_gewicht

        rijen = []
        for w in wedstrijden:
            gewicht = math.exp(-xi * max(0, (peildatum - w.datum).days))
            yh, ya = float(w.doelpunten_thuis), float(w.doelpunten_uit)
            if w.xg_thuis is not None and w.xg_uit is not None:
                yh = (1 - g) * yh + g * w.xg_thuis
                ya = (1 - g) * ya + g * w.xg_uit
            rijen.append((w.thuis, w.uit, yh, ya, gewicht, w.doelpunten_thuis, w.doelpunten_uit))

        ploegen = sorted({r[0] for r in rijen} | {r[1] for r in rijen})
        self.aantal = {p: 0 for p in ploegen}
        for r in rijen:
            self.aantal[r[0]] += 1
            self.aantal[r[1]] += 1
        # Nieuwkomers: ploegen die pas recent in deze data opduiken terwijl de data
        # verder teruggaat (meestal promovendi). Die trekken we naar een zwakkere prior.
        eerste = {}
        for w in wedstrijden:
            for p in (w.thuis, w.uit):
                eerste.setdefault(p, w.datum)
        begin = min(eerste.values())
        self.prior = {p: (self.inst.nieuwkomer_prior
                          if (eerste[p] - begin).days > 200 else 0.0) for p in ploegen}
        att = {p: 0.0 for p in ploegen}
        dfn = {p: 0.0 for p in ploegen}
        totaal_w = sum(r[4] for r in rijen)
        gem = sum(r[4] * (r[2] + r[3]) for r in rijen) / (2 * totaal_w)
        mu, thuis = math.log(max(gem, 0.1)), 0.2
        lam = self.inst.regularisatie

        # Blok-gewijze Newton-stappen op de gewogen Poisson-log-likelihood:
        # om de beurt niveau+thuisvoordeel, aanval en verdediging bijwerken.
        def lambdas():
            return [(math.exp(mu + thuis + att[th] - dfn[ui]), math.exp(mu + att[ui] - dfn[th]))
                    for th, ui, *_ in rijen]

        for _ in range(self.inst.iteraties):
            lam_ = lambdas()
            sy = sum(r[4] * (r[2] + r[3]) for r in rijen)
            sl = sum(r[4] * (lh + la) for r, (lh, la) in zip(rijen, lam_))
            mu += math.log(sy / sl)
            lam_ = lambdas()
            syh = sum(r[4] * r[2] for r in rijen)
            slh = sum(r[4] * lh for r, (lh, _) in zip(rijen, lam_))
            thuis += 0.5 * math.log(syh / slh)

            for blok in ("aanval", "verdediging"):
                lam_ = lambdas()
                grad = {p: 0.0 for p in ploegen}
                hess = {p: 0.0 for p in ploegen}
                for (th, ui, yh, ya, w, _, _), (lh, la) in zip(rijen, lam_):
                    if blok == "aanval":
                        grad[th] += w * (yh - lh); hess[th] += w * lh
                        grad[ui] += w * (ya - la); hess[ui] += w * la
                    else:
                        grad[ui] -= w * (yh - lh); hess[ui] += w * lh
                        grad[th] -= w * (ya - la); hess[th] += w * la
                doel = att if blok == "aanval" else dfn
                for p in ploegen:
                    doel[p] += (grad[p] - lam * (doel[p] - self.prior[p])) / (hess[p] + lam)
            # centreren (identificeerbaarheid): niveau zit in mu
            ma = sum(att.values()) / len(att)
            md = sum(dfn.values()) / len(dfn)
            for p in ploegen:
                att[p] -= ma
                dfn[p] -= md
            mu += ma - md

        self.mu, self.thuis, self.aanval, self.verdediging = mu, thuis, att, dfn

        # rho (correctie voor 0-0, 1-0, 0-1, 1-1) via rasterzoektocht op echte uitslagen
        beste, beste_ll = 0.0, -math.inf
        for i in range(-25, 11):
            rho = i / 100
            ll = 0.0
            for th, ui, _, _, w, gh, ga in rijen:
                if gh <= 1 and ga <= 1:
                    lh, la = self.verwachte_goals(th, ui)
                    t = _tau(gh, ga, lh, la, rho)
                    if t <= 0:
                        ll = -math.inf
                        break
                    ll += w * math.log(t)
            if ll > beste_ll:
                beste, beste_ll = rho, ll
        self.rho = beste
        return self

    # ------------------------------------------------------------ voorspellen
    def kent(self, ploeg: str) -> bool:
        return ploeg in self.aanval

    def verwachte_goals(self, thuis: str, uit: str) -> tuple[float, float]:
        a_t, d_t = self.aanval.get(thuis, 0.0), self.verdediging.get(thuis, 0.0)
        a_u, d_u = self.aanval.get(uit, 0.0), self.verdediging.get(uit, 0.0)
        return (math.exp(self.mu + self.thuis + a_t - d_u),
                math.exp(self.mu + a_u - d_t))

    def score_matrix(self, thuis: str, uit: str) -> list[list[float]]:
        lh, la = self.verwachte_goals(thuis, uit)
        ph = [_poisson(k, lh) for k in range(MAX_GOALS + 1)]
        pa = [_poisson(k, la) for k in range(MAX_GOALS + 1)]
        m = [[ph[i] * pa[j] * _tau(i, j, lh, la, self.rho) for j in range(MAX_GOALS + 1)]
             for i in range(MAX_GOALS + 1)]
        totaal = sum(map(sum, m))
        return [[x / totaal for x in rij] for rij in m]

    def voorspel(self, thuis: str, uit: str) -> dict:
        m = self.score_matrix(thuis, uit)
        n = len(m)
        p1 = sum(m[i][j] for i in range(n) for j in range(n) if i > j)
        px = sum(m[i][i] for i in range(n))
        p2 = 1 - p1 - px
        over = {lijn: sum(m[i][j] for i in range(n) for j in range(n) if i + j > lijn)
                for lijn in (1.5, 2.5, 3.5)}
        btts = sum(m[i][j] for i in range(1, n) for j in range(1, n))
        scores = sorted(((m[i][j], f"{i}-{j}") for i in range(n) for j in range(n)), reverse=True)
        lh, la = self.verwachte_goals(thuis, uit)
        return {
            "xg_thuis": lh, "xg_uit": la,
            "1": p1, "X": px, "2": p2,
            "Over 1.5": over[1.5], "Under 1.5": 1 - over[1.5],
            "Over 2.5": over[2.5], "Under 2.5": 1 - over[2.5],
            "Over 3.5": over[3.5], "Under 3.5": 1 - over[3.5],
            "BTTS ja": btts, "BTTS nee": 1 - btts,
            "scores": scores[:6],
        }

    def ranglijst(self) -> list[tuple[str, float, float]]:
        """(ploeg, aanval, verdediging) gesorteerd op totale sterkte."""
        return sorted(((p, self.aanval[p], self.verdediging[p]) for p in self.aanval),
                      key=lambda r: -(r[1] + r[2]))


def _poisson(k: int, lam: float) -> float:
    return math.exp(-lam + k * math.log(lam) - math.lgamma(k + 1)) if lam > 0 else float(k == 0)


def _tau(i: int, j: int, lh: float, la: float, rho: float) -> float:
    if i == 0 and j == 0:
        return 1 - lh * la * rho
    if i == 0 and j == 1:
        return 1 + lh * rho
    if i == 1 and j == 0:
        return 1 + la * rho
    if i == 1 and j == 1:
        return 1 - rho
    return 1.0
