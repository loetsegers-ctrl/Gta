"""Data ophalen van football-data.co.uk (uitslagen, statistieken, xG en odds).

Bestanden worden lokaal gecachet in .voetbalcache/ zodat je niet steeds opnieuw
downloadt.
"""

from __future__ import annotations

import csv
import io
import os
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime

BASIS_URL = "https://www.football-data.co.uk"
CACHE_MAP = os.environ.get("VOETBALBOT_CACHE", ".voetbalcache")
CACHE_UREN = 6

COMPETITIES = {
    "N1": "Eredivisie (NL)",
    "E0": "Premier League (ENG)",
    "E1": "Championship (ENG)",
    "E2": "League One (ENG)",
    "E3": "League Two (ENG)",
    "SC0": "Premiership (SCO)",
    "D1": "Bundesliga (DUI)",
    "D2": "2. Bundesliga (DUI)",
    "SP1": "La Liga (SPA)",
    "SP2": "Segunda (SPA)",
    "I1": "Serie A (ITA)",
    "I2": "Serie B (ITA)",
    "F1": "Ligue 1 (FRA)",
    "F2": "Ligue 2 (FRA)",
    "B1": "Pro League (BEL)",
    "P1": "Primeira Liga (POR)",
    "T1": "Süper Lig (TUR)",
    "G1": "Super League (GRI)",
}

# 1X2- en over/under-markten: label -> kolomachtervoegsel in de CSV
MARKTEN = {"1": "H", "X": "D", "2": "A", "Over 2.5": ">2.5", "Under 2.5": "<2.5"}


@dataclass
class Wedstrijd:
    competitie: str
    datum: date
    tijd: str
    thuis: str
    uit: str
    doelpunten_thuis: int | None = None
    doelpunten_uit: int | None = None
    xg_thuis: float | None = None
    xg_uit: float | None = None
    schoten_thuis: int | None = None
    schoten_uit: int | None = None
    op_doel_thuis: int | None = None
    op_doel_uit: int | None = None
    scheidsrechter: str = ""
    # odds per markt: {"1": {"gem": 2.1, "max": 2.2, "pinnacle": 2.15, "b365": 2.1}, ...}
    odds: dict = field(default_factory=dict)

    @property
    def gespeeld(self) -> bool:
        return self.doelpunten_thuis is not None and self.doelpunten_uit is not None

    @property
    def uitslag(self) -> str:
        return f"{self.doelpunten_thuis}-{self.doelpunten_uit}" if self.gespeeld else "-"


def seizoen_code(d: date | None = None) -> str:
    """Seizoenscode zoals football-data die gebruikt, bv. '2627' voor 2026/27."""
    d = d or date.today()
    start = d.year if d.month >= 7 else d.year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


def vorige_seizoenen(n: int, d: date | None = None) -> list[str]:
    """De laatste n seizoenscodes, oudste eerst."""
    d = d or date.today()
    start = d.year if d.month >= 7 else d.year - 1
    return [f"{(s) % 100:02d}{(s + 1) % 100:02d}" for s in range(start - n + 1, start + 1)]


def _download(url: str, naam: str, vernieuw: bool = False) -> str:
    os.makedirs(CACHE_MAP, exist_ok=True)
    pad = os.path.join(CACHE_MAP, naam)
    vers = os.path.exists(pad) and (time.time() - os.path.getmtime(pad)) < CACHE_UREN * 3600
    if not vernieuw and vers:
        with open(pad, encoding="utf-8") as f:
            return f.read()
    verzoek = urllib.request.Request(url, headers={"User-Agent": "voetbalbot/1.0"})
    try:
        with urllib.request.urlopen(verzoek, timeout=30) as r:
            tekst = r.read().decode("utf-8-sig", errors="replace")
    except Exception:
        if os.path.exists(pad):  # offline: gebruik oude cache
            with open(pad, encoding="utf-8") as f:
                return f.read()
        raise
    with open(pad, "w", encoding="utf-8") as f:
        f.write(tekst)
    return tekst


def _getal(rij: dict, sleutel: str, soort=float):
    waarde = (rij.get(sleutel) or "").strip()
    if not waarde:
        return None
    try:
        return soort(float(waarde)) if soort is int else soort(waarde)
    except ValueError:
        return None


def _datum(tekst: str) -> date | None:
    for formaat in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(tekst.strip(), formaat).date()
        except ValueError:
            continue
    return None


def _odds(rij: dict, sluit: bool = False) -> dict:
    c = "C" if sluit else ""
    odds = {}
    for markt, suffix in MARKTEN.items():
        if suffix in ("H", "D", "A"):
            kolommen = {"gem": f"Avg{c}{suffix}", "max": f"Max{c}{suffix}",
                        "pinnacle": f"PS{c}{suffix}", "b365": f"B365{c}{suffix}"}
        else:
            kolommen = {"gem": f"Avg{c}{suffix}", "max": f"Max{c}{suffix}",
                        "pinnacle": f"P{c}{suffix}", "b365": f"B365{c}{suffix}"}
        waarden = {k: _getal(rij, v) for k, v in kolommen.items()}
        waarden = {k: v for k, v in waarden.items() if v and v > 1}
        if waarden:
            odds[markt] = waarden
    return odds


def lees_csv(tekst: str) -> list[Wedstrijd]:
    """Zet een football-data CSV om in Wedstrijd-objecten."""
    wedstrijden = []
    lezer = csv.DictReader(io.StringIO(tekst.lstrip("﻿")))
    for rij in lezer:
        if not rij.get("HomeTeam") or not rij.get("Date"):
            continue
        d = _datum(rij["Date"])
        if d is None:
            continue
        wedstrijden.append(Wedstrijd(
            competitie=(rij.get("Div") or "").strip(),
            datum=d,
            tijd=(rij.get("Time") or "").strip(),
            thuis=rij["HomeTeam"].strip(),
            uit=rij["AwayTeam"].strip(),
            doelpunten_thuis=_getal(rij, "FTHG", int),
            doelpunten_uit=_getal(rij, "FTAG", int),
            xg_thuis=_getal(rij, "HxG"),
            xg_uit=_getal(rij, "AxG"),
            schoten_thuis=_getal(rij, "HS", int),
            schoten_uit=_getal(rij, "AS", int),
            op_doel_thuis=_getal(rij, "HST", int),
            op_doel_uit=_getal(rij, "AST", int),
            scheidsrechter=(rij.get("Referee") or "").strip(),
            odds=_odds(rij),
        ))
    return wedstrijden


def historie(competitie: str, seizoenen: int = 2, vernieuw: bool = False) -> list[Wedstrijd]:
    """Gespeelde wedstrijden van de laatste `seizoenen` seizoenen, gesorteerd op datum."""
    alles: list[Wedstrijd] = []
    for code in vorige_seizoenen(seizoenen):
        url = f"{BASIS_URL}/mmz4281/{code}/{competitie}.csv"
        try:
            tekst = _download(url, f"{code}_{competitie}.csv", vernieuw)
        except Exception:
            continue
        alles += [w for w in lees_csv(tekst) if w.gespeeld]
    alles.sort(key=lambda w: (w.datum, w.tijd))
    return alles


def programma(competitie: str | None = None, vernieuw: bool = False) -> list[Wedstrijd]:
    """Komende wedstrijden (met odds) uit fixtures.csv."""
    tekst = _download(f"{BASIS_URL}/fixtures.csv", "fixtures.csv", vernieuw)
    wedstrijden = [w for w in lees_csv(tekst) if not w.gespeeld]
    if competitie:
        wedstrijden = [w for w in wedstrijden if w.competitie == competitie]
    vandaag = date.today()
    wedstrijden = [w for w in wedstrijden if w.datum >= vandaag]
    wedstrijden.sort(key=lambda w: (w.datum, w.tijd, w.competitie))
    return wedstrijden
