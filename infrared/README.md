# IR-Fernbedienung

berryaudio lässt sich mit einer Infrarot-Fernbedienung steuern: Wiedergabe,
Lautstärke und die Bedienung der Oberfläche am Bildschirm (Pfeiltasten, OK,
Menü). Die Tastenbelegung steht **nicht im Code**, sondern in JSON-Dateien im
Ordner [`remotes/`](remotes/) – eine Datei pro Fernbedienung.

Mitgeliefert:

| Datei | Fernbedienung |
| --- | --- |
| `remotes/samsung-silver.json` | Silberne Samsung-Fernbedienung (Samsung-Protokoll) |
| `remotes/creative-cdrom.json` | Creative CD-ROM-Fernbedienung (ursprüngliche Belegung) |

Beim Start werden alle `*.json` in `remotes/` geladen (alphabetisch; kommt ein
Code in mehreren Dateien vor, gilt die spätere Datei). Mehrere Fernbedienungen
gleichzeitig sind also kein Problem.

## Hardware

IR-Empfänger (z. B. TSOP38238 / VS1838B) an **GPIO17**, in `/boot/firmware/config.txt`:

```
dtoverlay=gpio-ir,gpio_pin=17
```

Im Log erscheint dann beim Start `IR device found: gpio_ir_recv`.

## Eigene Fernbedienung anlernen

1. **Codes herausfinden.** Unbekannte Tasten schreibt berryaudio ins Log.
   Log mitlesen und nacheinander jede Taste drücken:

   ```
   sudo journalctl -u berryaudio -f | grep "IR code"
   ```

   Ausgabe z. B. `Unmapped IR code: 0x8888E0` – das ist der Code der Taste.
   Belegte Tasten erscheinen als `IR code 0x8888e0 power`.

2. **Datei anlegen**, z. B. `remotes/meine-fernbedienung.json`
   (am einfachsten eine vorhandene Datei kopieren):

   ```json
   {
     "name": "Meine Fernbedienung",
     "protocol": "nec",
     "keys": [
       { "code": "0x8888E0", "button": "Power", "command": "power" },
       { "code": "0x88881E", "button": "OK", "command": "select" },
       { "code": "0x888860", "button": "MENU", "command": "menu", "long_press": "directory" }
     ]
   }
   ```

3. **berryaudio neu starten:** `sudo systemctl restart berryaudio`.
   Im Log steht dann z. B. `Remote 'Meine Fernbedienung': 3 keys (nec)`.

### Felder

| Feld | Bedeutung |
| --- | --- |
| `name` | Name der Fernbedienung (nur für das Log) |
| `protocol` | IR-Protokoll für `ir-keytable`, Standard `nec` (umfasst NEC, NECX, Samsung). Andere z. B. `rc-5`, `rc-6`, `sony`, `jvc`. Bitte nicht `all` – das dekodiert Störungen als Phantom-Tasten. |
| `code` | Tastencode aus dem Log, als Hex-Text (`"0x8888E0"`) oder Zahl |
| `command` | Befehl (siehe unten). `null` = Taste bewusst unbelegt |
| `long_press` | optional: zusätzlicher Befehl, wenn die Taste mindestens 0,8 s gehalten wird |
| `button`, `note` | frei, nur zur Dokumentation |

Findet das Log keinen Code, ist meist das Protokoll ein anderes: testweise mit
`sudo ir-keytable -c -p all -t` prüfen, welches Protokoll die Fernbedienung
sendet, und dieses dann bei `protocol` eintragen.

## Befehle

| Befehl | Wirkung |
| --- | --- |
| `up`, `down`, `left`, `right` | Auswahl am Bildschirm bewegen (Hoch/Runter springt an den Anfang der Zeile) |
| `select` | OK: Auswahl öffnen bzw. Titel/Album abspielen |
| `back` | zurück / Fenster schließen |
| `menu` | „…“-Menü des ausgewählten Elements öffnen bzw. schließen |
| `directory` | Startseite |
| `now_playing` | Player-Ansicht ein-/ausblenden |
| `volume_up`, `volume_down` | Lautstärke (Halten = fortlaufend, mit Einblendung) |
| `mute` | Stumm an/aus |
| `play` | Wiedergabe starten bzw. fortsetzen (schaltet nie auf Pause) |
| `pause` | Pause |
| `play_pause` | Wiedergabe/Pause umschalten |
| `stop` | Stop; zweimal innerhalb von 3 s = Warteschlange leeren |
| `next`, `previous` | nächster/vorheriger Titel bzw. Radiosender |
| `power` | Herunterfahren – die Oberfläche fragt nach, OK bestätigt |
| `standby` | Standby |
| `visualiser` | wie `menu` |

Halten wiederholt nur Lautstärke und Pfeiltasten; alle anderen Tasten lösen
pro Druck genau einmal aus.
