# HUNTER AI Evidence Screenshot Checklist

**Status:** No screenshots have been captured as part of the infinite
progression update. Save genuine captures from manual gameplay in
`screenshots/`. Do not force AI state or edit images to imply gameplay that
did not occur.

Use the 800 × 600 game window and retain original captures.

- [ ] `01-title.png` — Blue Thief vs Police title screen.
- [ ] `02-level1.png` — Training Warehouse, keys, locked exit, and level HUD.
- [ ] `03-patrol.png` — Police officer in PATROL with F1 diagnostics.
- [ ] `04-investigate.png` — Officer moving toward a heard sound while the
  thief is not visible.
- [ ] `05-chase.png` — CHASE state following a visible thief.
- [ ] `06-search.png` — SEARCH state moving toward the last-known location.
- [ ] `07-adapt.png` — Learned counter-sweep triggered by genuine hiding
  observations; show its F1 state and target.
- [ ] `08-learning.png` — F1 panel with learned hiding-location count, highest
  score, and latest adaptive decision.
- [ ] `09-roadmap-travelling.png` — Full-screen city route with completed
  destination, next stop, and thief marker mid-journey.
- [ ] `10-roadmap-unlocked.png` — Thief at the next destination with
  **LEVEL X UNLOCKED** visible.
- [ ] `11-later-level.png` — A procedurally generated level, its three keys,
  exit, and higher level number.
- [ ] `12-roadmap-history.png` — Later roadmap showing recent completed stops
  plus the upcoming destination.
- [ ] `13-game-over.png` — Under-arrest screen and retry prompt.
- [ ] `14-audio-muted.png` — Optional view showing audio muted with **M**.

## Capture notes

- Capture the unmodified running game window; do not fabricate screenshots.
- Keep F1 visible for AI screenshots so the FSM state and target are shown.
- INVESTIGATE requires movement within hearing range but outside visible line
  of sight; CHASE requires visual detection; SEARCH follows loss of sight;
  ADAPT requires learned behavior to trigger naturally.
- The roadmap is an animation, not a blocking pause. It automatically loads
  the next level after the travel and unlocked-message hold; **ENTER** can
  skip the hold after arrival, not the journey.
- Later-level variation is deterministic from the level number. Developers
  can reproduce a custom variation with `World(level_number, seed=...)`.
- Preserve `data/monster_learning.json`; **F2** is the explicit learning reset.
- Automated tests and headless rendering checks are not manual gameplay
  evidence. Verify physical keyboard controls and audio on the target device.
