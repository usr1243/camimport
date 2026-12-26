# CamImport

Ein kleines Mac-Programm: Kamera anstecken, und die neuen Videos landen von selbst auf der Festplatte.

_A small Mac program: plug in the camera, and the new videos are copied to your drive by themselves._

![Fenster von CamImport während einer Kopie](docs/screenshot.png)

## Deutsch

### Problem

Nach jeder Motorradfahrt liegen Videos auf der Kamera. Vor der nächsten Fahrt muss sie leer sein. Also kopiert man von Hand, sucht zusammen, was schon auf der Platte liegt, und hofft beim Löschen, dass nichts fehlt.

### Lösung

CamImport merkt, wenn eine DJI Osmo Action 6 angesteckt wird, und kopiert nur die Videos, die es auf der Festplatte noch nicht gibt. Sie kommen in Ordner nach Aufnahmedatum.

Nach dem Kopieren liest das Programm jede Datei noch einmal und vergleicht sie mit dem Original. Vorhandene Dateien überschreibt es nie. Löschen auf der Kamera ist am Anfang ausgeschaltet. Wer es einschaltet, wird auf Wunsch jedes Mal gefragt, und gelöscht wird nur, was geprüft auf der Platte liegt.

### Stand

Die Tests laufen mit nachgebauten Laufwerken und decken doppelte Dateien, Abbrüche mitten in der Kopie und eine fehlende Festplatte ab. Der Test mit der echten Kamera steht noch aus. Lassen Sie das Löschen bis dahin ausgeschaltet.

### Wie es gebaut ist

- Das Kopieren macht ein Python-Skript ohne Zusatzpakete. macOS startet es, sobald ein Laufwerk erscheint.
- Kopiert wird zuerst in eine Zwischendatei. Erst wenn die Prüfsumme (SHA-256) stimmt, bekommt sie ihren richtigen Namen.
- Das Fenster ist eine lokale Seite in einem eigenen kleinen Mac-Programm. Von aussen ist sie nicht erreichbar.

## English

### Problem

After every motorbike ride there are videos on the camera, and it has to be empty before the next one. So you copy by hand, work out what is already on the drive, and hope nothing is missing when you delete.

### Solution

CamImport notices when a DJI Osmo Action 6 is plugged in and copies only the videos that are not on the drive yet. They go into folders by recording date.

After copying, the program reads every file again and compares it with the original. It never overwrites existing files. Deleting from the camera is off at first. If you turn it on, the program can ask you every time, and it only deletes what has been checked on the drive.

### Status

The tests run against simulated drives and cover duplicates, interrupted copies and a missing drive. The test with the real camera is still to come. Please leave deletion off until then.

### How it is built

- A Python script without extra packages does the copying. macOS starts it as soon as a drive appears.
- Files are copied to a temporary name first. They get their real name only when the SHA-256 checksum matches.
- The window is a local page inside its own small Mac app. It cannot be reached from outside.

## Installieren / Install

```bash
bash install.sh
```

Danach im Fenster den Speicherort wählen. / Then choose the destination folder in the window.

Testen / test:

```bash
python3 test/run_tests.py
```
