# mama-tv

Senderliste für Mamas Strong-Box (TV Hub): spanische und portugiesische Sender mit festen Nummern.
Die Liste pflegt sich selbst: Jede Nacht um 03:17 holt ein GitHub-Job die aktuellen Adressen,
prüft jeden Stream und speichert die Liste unter derselben Adresse. TV Hub lädt sie beim Öffnen neu.

| Datei | Wofür |
| - | - |
| `channels.json` | Welche Sender, welche Nummer, welche Gruppe. Hier änderst du die Reihenfolge |
| `mama.m3u` | Die fertige Liste, die TV Hub abspielt (wird automatisch geschrieben) |
| `STATUS.md` | Letzte Prüfung: welcher Sender lief, welche Quelle gewonnen hat |
| `scripts/build_playlist.py` | Baut die Liste |
| `.github/workflows/update.yml` | Der nächtliche Job |

## Einrichten (einmalig, 2 Minuten)

```bash
cd ~/Downloads/mama-tv
git init -b main && git add -A && git commit -m "Mamas Senderliste"
gh repo create mama-tv --public --source . --push
gh workflow run update.yml        # erster Lauf sofort
```

Die Adresse für TV Hub ist dann:

```
https://raw.githubusercontent.com/<DEIN-GITHUB-USER>/mama-tv/main/mama.m3u
```

Das Repo muss öffentlich sein, damit die Box die Liste ohne Anmeldung laden kann. Es enthält nur
öffentliche Stream-Adressen der Sender, keine Zugangsdaten.

## Wie die Liste stabil bleibt

Für jeden Sender probiert der Job der Reihe nach:

1. die aktuelle Adresse aus TDTChannels (offizielle Signale der spanischen Sender)
2. Adressen aus iptv-org (nicht geo-gesperrte zuerst)
3. die Adresse, die gestern funktioniert hat
4. feste Ersatzadressen aus `channels.json`

Die erste Adresse, die antwortet, kommt in die Liste. Antwortet keine (der GitHub-Server steht in
den USA, manche Sender senden nur nach Europa), bleibt die bisherige Adresse stehen. Ein Sender
verschwindet also nie aus Mamas Liste.

## Was du ab und zu tun kannst

- In `STATUS.md` nachsehen, ob ein Sender dauerhaft „keine Antwort“ hat.
- Einen Sender dazu oder raus: Eintrag in `channels.json` ändern und pushen. Der Job läuft dann sofort.

Grenze: Wenn ein Sender seinen Stream für das Ausland ganz abschaltet, kann ihn keine Liste
zurückholen. Dann den Eintrag entfernen, damit Mama nicht auf einem schwarzen Bild landet.
