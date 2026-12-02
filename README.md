# ClipBot – geld verdienen met GTA-clipping

ClipBot is een Nederlandstalige bot die je stap voor stap uitlegt hoe je geld
verdient met het knippen van GTA-clips (vooral GTA RP) via **betaalde
clipping-campagnes** zoals Whop Content Rewards en Vyro. Het gaat dus niet om
uitbetaling door TikTok of YouTube zelf.

## Wat de bot kan
- **Stappenplan A–Z**: 14 stappen, van accounts aanmaken tot opschalen.
- **Vraagbaak**: welke sites, hoe je de bronvideo legaal binnenhaalt (Twitch-clips,
  VOD's, yt-dlp), welke tools, accounts, virale clips, afwijzingen, uitbetaling en
  belasting in Nederland.
- **Verdien-calculator**: views × CPM − 10% platformkosten, plus het aantal views
  dat je nodig hebt voor je doelbedrag.
- **Campagne-checker**: score op basis van CPM, resterend budget, goedkeuring en
  concurrentie, met waarschuwingen (klein budget, cap, laag tarief).
- **Hook- & caption-generator** voor je clips.
- **GTA 6-plan**: GTA 6 komt uit op 19 november 2026; de bot legt uit hoe je daarop inspeelt.
- **Scams herkennen**.
- **Dagelijkse checklist**.
- **AI-chat met Claude** (optioneel), met de kennisbank als basis.

## Gebruiken (terminal)
Je hebt Python 3.10 of nieuwer nodig.

```bash
python -m clipbot                       # interactief menu
python -m clipbot --stappenplan
python -m clipbot --vraag "hoe download ik een twitch vod?"
python -m clipbot --calc 5000 3 1.5     # views/clip, clips/dag, $ per 1000 views
python -m clipbot --checklist
python -m clipbot --hooks "Lysium"      # hook- en caption-ideeën
python -m clipbot --campagne 2 8000 50 65   # CPM, budget, clippers, goedkeuring%
python -m clipbot --export STAPPENPLAN.md   # alles als leesbaar document
```

### AI-modus (Claude)
```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...     # je eigen sleutel van console.anthropic.com
python -m clipbot --ai
```
Gebruikt `claude-opus-5-5` met streaming. Bij een geweigerd verzoek valt de API
automatisch terug op een ander model (`fallbacks: "default"`).

## Clip maken (9:16 met hook en credit)
Vereist ffmpeg (en `yt-dlp` voor links).
```bash
# zelf start/eind kiezen
python -m clipbot.maak_clip video.mp4 --start 1:23:05 --eind 1:23:40 --streamer Royalistiq --hook "Roy gaat HELEMAAL los"
# automatisch het meest enthousiaste moment zoeken (op basis van geluidspieken)
python -m clipbot.maak_clip video.mp4 --streamer Royalistiq --duur 30
# zonder tekst in beeld (alleen de caption in clip.txt)
python -m clipbot.maak_clip video.mp4 --streamer Royalistiq --duur 30 --geen-tekst
```
Dit maakt `clips/clip.mp4` (1080x1920) en `clips/clip.txt` met de caption en een checklist.
Jij post de clip zelf. Gebruik alleen materiaal waarvoor je toestemming hebt.

## Webversie (ook op je telefoon)
```bash
python -m clipbot.web                   # bouwt web/clipbot.html uit de kennisbank
```
Open `web/clipbot.html` in je browser. Afgevinkte stappen worden in je browser bewaard.

Het complete stappenplan staat ook als document in [`STAPPENPLAN.md`](STAPPENPLAN.md).

## Kennisbank bijwerken
Alle kennis staat in `clipbot/kennis.py`. Tarieven en voorwaarden veranderen
vaak. Pas daar de tekst aan en draai daarna `python -m clipbot.web` en `python -m clipbot --export STAPPENPLAN.md` opnieuw.

## Testen
```bash
python -m unittest discover -s tests -t .
```

## Belangrijk
- Gebruik alleen content van makers die het toestaan (via de campagne).
- Gebruik nooit gekochte views of bots: je wordt uitgesloten.
- Een campagne waarvoor je zelf moet betalen is oplichting.
- Clipping-inkomsten zijn belastbaar. Dit is geen belastingadvies.

---

# VoetbalBot – onderzoek naar voetbalwedstrijden en odds

VoetbalBot onderzoekt wedstrijden voor je en zoekt naar **value**: weddenschappen
waarbij de odds hoger zijn dan de kans eigenlijk rechtvaardigt.

## Wat de bot doet
1. **Data**: downloadt automatisch uitslagen, schoten, xG en odds van ruim 10
   bookmakers via [football-data.co.uk](https://www.football-data.co.uk)
   (Eredivisie, Premier League, Bundesliga, La Liga, Serie A en meer).
2. **Model**: een Dixon-Coles-model (Poisson) schat aanvals- en verdedigingssterkte
   per ploeg, met thuisvoordeel, zwaarder gewicht voor recente duels, xG en een
   zwakkere startwaarde voor promovendi.
3. **Kansen**: 1/X/2, over/under 1.5/2.5/3.5, beide teams scoren, de meest
   waarschijnlijke uitslagen en de *faire odds*.
4. **Markt**: haalt de marge uit de odds (Pinnacle of het gemiddelde), combineert
   die met het model en vergelijkt het resultaat met de **beste beschikbare odds**.
5. **Inzet**: kwart-Kelly, begrensd op maximaal 2% van je bankroll.
6. **Vorm en onderlinge duels**: laatste 5 wedstrijden (met xG) en de onderlinge historie.
7. **AI-onderzoek** (optioneel): Claude zoekt op het web naar blessures,
   schorsingen, opstellingen en motivatie, en stelt de kansen bij.
8. **Backtest**: test eerlijk hoe het model het in het verleden had gedaan.

## Gebruiken
```bash
python -m voetbalbot competities                     # alle competitiecodes
python -m voetbalbot programma -c N1 --dagen 7       # komende wedstrijden + odds
python -m voetbalbot analyse Feyenoord Ajax          # volledige analyse van één wedstrijd
python -m voetbalbot value --dagen 3 --bankroll 100  # value bets in alle competities
python -m voetbalbot ranglijst -c E0                 # sterkte van alle ploegen
python -m voetbalbot backtest -c N1                  # hoe goed werkte het model?

# met AI-nieuwsonderzoek (vereist: pip install -r requirements.txt en ANTHROPIC_API_KEY)
python -m voetbalbot onderzoek Liverpool Sunderland --bankroll 100
```
Handige opties: `--model-gewicht 0.25` (aandeel model t.o.v. de markt),
`--min-edge 0.05` (alleen grotere edges tonen) en `--vernieuw` (data opnieuw downloaden).

## Eerlijk over de resultaten
In de backtests (2025–2026) voorspelt de bookmakersmarkt **beter** dan het model
(lagere log-loss), en de value bets waren gemiddeld niet winstgevend tegen
gemiddelde odds. Dat is normaal: bookmakers zijn erg goed. Gebruik de bot daarom vooral om:
- snel de **faire kans** van een wedstrijd te kennen;
- **odds te vergelijken** (de hoogste odds kiezen scheelt op de lange termijn veel);
- **nieuws** te vinden dat de odds nog niet hebben verwerkt (de `onderzoek`-optie);
- **gedisciplineerd** te blijven met kleine, vaste inzetten.

Geen enkele bot kan uitslagen zeker voorspellen. Wedden kan verslavend zijn:
speel alleen met geld dat je kunt missen, en alleen bij een legale aanbieder met een
Nederlandse vergunning. Hulp nodig? Loket Kansspel: 0800-0200 / loketkansspel.nl.
