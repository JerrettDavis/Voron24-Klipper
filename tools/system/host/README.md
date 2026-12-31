# Host files from the printer's Pi

Copies of files that live outside this config folder, taken on 2026-12-31. Each path under this folder is the path on the Pi
(`printer_data/` is `~/printer_data/`). `tools/restore.sh` does **not** install them: compare with the fresh system first and
copy what differs. The services are mostly what KIAUH and the KlipperScreen installer write.

Not copied, on purpose:

- network and Wi-Fi settings (they hold passwords) and `sudoers` entries (this repo is public)
- `interfaces.d/can0`, which is `tools/system/can0`
- G-code files, the Moonraker database (print history) and Shake&Tune images
- third-party code (Klipper, Moonraker, KlipperScreen, Happy Hare, Klippain, LED effects): use their installers
