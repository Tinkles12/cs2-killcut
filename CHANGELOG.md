# Changelog

## 0.1.2

- Default HUD is now the native CS2 HUD with the in-game kill feed (`--hud full`).
- The default custom kill effect is now just a small hitmarker.
- Make the KILL banner, flash and synthesized kill sound opt-in via `--kill-banner`, `--kill-flash` and `--kill-sound`.
- Disable all custom kill effects with `--no-kill-feedback`.
- Move the lower-third to the bottom center so it does not cover the native health/ammo HUD.

## 0.1.1

- Add automatic per-kill feedback: a large KILL banner with victim, weapon and tags, a center hitmarker, a brief flash and a synthesized kill-confirm sound.
- Add `--no-kill-feedback` and `--no-kill-sound` switches.
- Add `--skip-capture` validation when capture-affecting options change.
- Show the lower-third during the actual kills instead of only at clip start.
- Add clearer FFmpeg diagnostics for missing PNG support.

## 0.1.0

- First public MVP.
- Parse CS2 demos with demoparser2 and build a kill highlight plan.
- Capture tick ranges with CS2 Video Generator.
- Edit clips with title cards, player lower-thirds, fades and optional music.
- Add setup script, doctor command, tests and CI workflow.
