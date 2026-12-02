LUMIX LUT Manager
=================

Panasonic LUMIX LUT management tool, built on Luminol custom firmware and the
official LUMIX Lab community LUT resources.

UNOFFICIAL. Not affiliated with Panasonic.

Run
---
Double-click "LUMIX LUT Manager.exe".

If this folder contains "portable.txt", all data (catalog / settings / sample
cache) is kept in the "cache" folder next to the exe, so the whole folder is
portable. Otherwise data goes to %LOCALAPPDATA%\LuminolAssistant\cache.

Requirement
-----------
Windows 10/11 x64 + Microsoft Edge WebView2 Runtime
(Win11 has it built in; Win10 usually has it via Edge).

First run
---------
The app pulls the LUMIX Lab catalog automatically. A seed catalog is bundled,
so you can use it immediately; later it refreshes in the background.

Credits
-------
- MangDao/LumixLutSearch  - LUMIX Lab client / catalog logic (faithfully ported)
- LumiMod/Luminol         - Panasonic DC-S5 custom firmware (S5L format)
- changyun233/Lumix-V-log-LUTs, Lucas-Qh-Lai/lumix-s5-all-in-one - references

License: MIT
