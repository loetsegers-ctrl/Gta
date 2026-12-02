"""AI-onderzoek met Claude: nieuws, blessures, schorsingen, opstellingen en motivatie
via webzoekopdrachten, gecombineerd met de cijfers van het model."""

from __future__ import annotations

import os
import sys

AI_MODEL = "claude-opus-5-5"

SYSTEEM = (
    "Je bent VoetbalBot, een nuchtere Nederlandstalige voetbalanalist en odds-onderzoeker. "
    "Je krijgt de cijfers van een statistisch model (Dixon-Coles met xG) en de actuele odds. "
    "Zoek op het web naar het laatste nieuws over beide ploegen: blessures, schorsingen, "
    "verwachte opstellingen, trainerswissels, rotatie door Europese of bekerwedstrijden, "
    "motivatie (degradatie, titel, niets meer te spelen), weersomstandigheden en "
    "opvallende odds-bewegingen. Vermeld je bronnen kort.\n\n"
    "Geef daarna:\n"
    "1. Een korte samenvatting van wat het model mist (nieuws dat het nog niet kent).\n"
    "2. Je eigen bijgestelde kansen voor 1/X/2 en over/under 2.5, met uitleg.\n"
    "3. Per markt: is er value t.o.v. de beste odds? Alleen als je bijgestelde kans x odds "
    "duidelijk boven 1 ligt. 'Geen bet' is vaak het beste antwoord; zeg dat dan ook.\n"
    "4. Een eindoordeel in één zin.\n\n"
    "Wees eerlijk: bookmakers zijn erg goed, de meeste wedstrijden hebben geen value en "
    "niemand kan uitslagen zeker voorspellen. Geef nooit garanties. Raad een vaste, kleine "
    "inzet aan (max 1-2% van de bankroll) en alleen geld dat iemand kan missen."
)


def onderzoek(analyse_tekst: str, client=None, schrijf=None) -> str | None:
    """Laat Claude het nieuws rond de wedstrijd onderzoeken. Geeft de tekst terug."""
    schrijf = schrijf or (lambda t: (sys.stdout.write(t), sys.stdout.flush()))
    try:
        import anthropic
    except ImportError:
        schrijf("Installeer eerst de SDK:  pip install anthropic\n")
        return None
    if client is None:
        if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
            schrijf("Zet eerst je API-sleutel:  export ANTHROPIC_API_KEY=sk-ant-...\n")
            return None
        client = anthropic.Anthropic()

    berichten = [{"role": "user", "content":
                  "Onderzoek deze wedstrijd voor mij. Dit zijn de modelcijfers en odds:\n\n"
                  + analyse_tekst}]
    tekst = []
    try:
        for _ in range(6):  # server-side webzoeken kan de beurt pauzeren (pause_turn)
            with client.beta.messages.stream(
                model=AI_MODEL,
                max_tokens=64000,
                system=SYSTEEM,
                messages=berichten,
                tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": 10}],
                thinking={"type": "adaptive"},
                output_config={"effort": "high"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                for stuk in stream.text_stream:
                    schrijf(stuk)
                    tekst.append(stuk)
                antwoord = stream.get_final_message()
            if antwoord.stop_reason == "pause_turn":
                berichten.append({"role": "assistant", "content": antwoord.content})
                continue
            if antwoord.stop_reason == "refusal":
                schrijf("\n[Claude kon dit verzoek niet afronden.]\n")
            break
    except anthropic.RateLimitError:
        schrijf("\n[Te veel verzoeken, probeer het zo opnieuw.]\n")
        return None
    except anthropic.APIStatusError as e:
        schrijf(f"\n[API-fout {e.status_code}: {e.message}]\n")
        return None
    except anthropic.APIConnectionError:
        schrijf("\n[Geen verbinding met de API.]\n")
        return None
    schrijf("\n")
    return "".join(tekst)
