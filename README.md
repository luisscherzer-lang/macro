# ⌨️ Macro

Ein schlankes Tastatur-Belegungs-Tool für Windows – im Stil von Razer Synapse.
Belege beliebige Tasten mit **Tastenkombis**, **Websites** oder **Programmen** und
nutze eine zweite Ebene (**HyperShift**, wie eine Fn-Taste). Läuft unsichtbar im
Hintergrund und startet automatisch mit Windows.

![Status](https://img.shields.io/badge/Platform-Windows-0a0?style=flat-square)
![Status](https://img.shields.io/badge/Made%20with-Python-44d62c?style=flat-square)

---

## ✨ Funktionen

- **3 Aktionstypen** pro Taste:
  - **Tastenkombi** – z. B. `ctrl+c`, `alt+f4`
  - **Website** – öffnet einen Link im Standard-Browser
  - **Programm** – startet eine App oder Datei
- **HyperShift-Ebene** – eine frei wählbare Taste (Caps Lock, Strg rechts …) wirkt
  wie Fn: gedrückt halten schaltet auf eine komplette zweite Belegungs-Ebene.
- **Automatische Tastatur-Erkennung** – erkennt dein Layout (QWERTZ / QWERTY / AZERTY),
  manuell umschaltbar.
- **Hintergrund-App mit Tray-Icon** – Fenster schließen = läuft weiter. Steuerung über
  das Symbol unten rechts neben der Uhr.
- **Autostart mit Windows** – ein-/ausschaltbar im Tray-Menü.
- **Einstellungen bleiben erhalten** – gespeichert in `profile.json`, übersteht Neustarts.

---

## 🚀 Download & Nutzung

1. Unter **[Releases](../../releases)** die aktuelle **`macro.exe`** herunterladen.
2. In einen festen Ordner legen (z. B. `C:\Programme\Macro\`) und **doppelklicken**.
3. Das Fenster öffnet sich – Taste anklicken, Aktion wählen, **Speichern**.
4. Ab dann läuft Macro automatisch im Hintergrund und startet mit Windows.

> 💡 Für Tasten in Spielen oder Programmen mit Adminrechten: `macro.exe` per
> Rechtsklick **„Als Administrator ausführen"** starten.

Es wird **kein Python** benötigt – die `.exe` ist eigenständig.

---

## 🛠️ Selbst bauen

```bat
git clone <repo-url>
cd macro
pip install -r requirements.txt
build.bat
```

Das Ergebnis liegt unter `dist\macro.exe`.

Zum Entwickeln ohne Build einfach `python keymapper.py` ausführen.

---

## ⚙️ Technik

- **Python 3** + [`keyboard`](https://pypi.org/project/keyboard/) (globale Hooks),
  [`pystray`](https://pypi.org/project/pystray/) (Tray), [`pywebview`](https://pypi.org/project/pywebview/) (natives Fenster via WebView2).
- Die Oberfläche ist eine in die `.exe` eingebettete HTML-Seite, die in einem nativen
  Fenster gerendert wird (Fallback: Standard-Browser, falls WebView2 fehlt).
- Nur eine Instanz läuft gleichzeitig; ein zweiter Start holt nur das Fenster nach vorne.

## 📄 Lizenz

MIT
