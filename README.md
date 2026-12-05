# HUNTER AI — Thief vs Police

A procedural 2D escape game set inside a blue-toned police warehouse. Play as a
thief, collect three brass keys, unlock the exit, and evade a police officer
controlled by the existing perception, memory, FSM, A*, and adaptive-learning
agent. The game runs at 800 × 600.

## Requirements and installation

- Python 3.14
- pygame-ce 2.5.0 or later

NumPy is not used by the game or tests and is intentionally not required. From
the project directory, install the runtime dependency with:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Run

```powershell
.\venv\Scripts\python.exe main.py
```

Press **ENTER** on the title screen to begin.
The animated opening story plays each time a fresh game process is started.

## Objective and controls

- Move with **WASD** or the **arrow keys**.
- Collect all three keys to unlock the red exit; the unlocked exit turns cyan.
- Reach the exit to escape.
- Press **1–5** to use a collected smoke bomb, speed boost, decoy, disguise, or
  security keycard. Gadgets begin appearing from Level 3 onward and are limited
  to a few charges per level.
- Press **E** near a security camera to disable it, or near a locked security
  door after collecting a key to open it.
- Press **M** to mute or restore audio.
- Press **F1** to show/hide AI diagnostics, including state, route, target,
  memory, adaptive strategy, and learned hiding-area scores.
- Press **F2** to reset persistent hiding-location data.
- After capture, press **R** to restart the current level.
- Between levels, watch the roadmap journey. After the thief reaches the next
  stop and it shows **LEVEL X UNLOCKED**, press **ENTER** to skip the brief
  arrival hold.
- Press **ESC** or close the window to quit.

## Infinite level progression

The first three levels are **Training Warehouse**, **Restricted Facility**,
and **High Security Zone**. Later levels procedurally vary the High Security
layout using a stable per-level seed, add safe obstacles, and rearrange patrol
points. The number of added obstacles and patrol points increases predictably
until reaching bounded caps, keeping map dimensions and route costs safe. Each
generated level has a reproducible seed; `World(level_number, seed=...)` can
replay a specific variation during debugging.

Every level has exactly three keys. Collect all keys and reach an exit to
complete the level; occasional high-security levels add an alternate exit.
From Level 4 onward, optional bonus coins and occasional hidden treasure can
increase the first-completion reward. Disabling a camera, using a shortcut, and
escaping without alarms or detection also count as optional objectives.
Attempts are persisted per level: the first successful attempt earns five
stars, then one fewer star per additional attempt down to one star. Replays
cannot duplicate completion coins, and the roadmap keeps each level's best
rating. Every successful exit starts a full-screen blue city-route roadmap. It
marks completed stops, the unlocked next destination, and animates the thief
smoothly along the road. After
**LEVEL X UNLOCKED** appears, the game loads that level automatically after a
short hold; **ENTER** may skip the hold. A compact route history keeps recent
destinations visible as the roadmap progresses. There is no final level or
final-victory screen.

Difficulty grows through generated obstacles and patrol routes, not escalating
police speed. Every seventh level is a timed escape, every tenth level is a
high-security lockdown with an alternate route, and later levels add more
cameras, alarms, lasers, doors, moving barriers, and officers. Generated maps
validate player and police reachability before loading; optional pickups are
placed only on reachable cells and do not block paths. Adaptive hiding-location
scores remain in memory across every level transition and current-level
restart; **F2** remains the explicit learning reset. The same audio manager and
looping background track are reused indefinitely.

## Visuals and audio

The warehouse, thief, uniformed police officer, keys, exit, title screen, HUD,
and end screens are drawn procedurally with Pygame. No image assets or network
services are required.

The optional PCM WAV sounds in `assets/sounds/` are original procedural
generations made for this project with Python's standard `wave` and `math`
modules. They are not downloaded or sampled from third-party music:

- `warehouse_ambience.wav` — quiet, looping warehouse drone.
- `distant_siren.wav` — low-volume loop during CHASE.
- `key_pickup.wav`, `police_alert.wav`, `escape_success.wav`, and `caught.wav`
  — one-shot game effects.

The background loop is started once, not restarted in the frame loop. Effects
use dedicated channels to suppress overlapping duplicates; M controls all
audio. Audio-device initialization failures and missing/unsupported files are
logged and do not prevent silent gameplay. Footsteps are intentionally omitted
to avoid repetitive sound.

## AI architecture

The game's `game.Monster` class name is retained for compatibility; visually
and in the interface it represents the police officer. Its decision logic and
internal FSM names are unchanged:

- `ai/perception.py` — geometric vision, field of view, wall occlusion, and
  rate-limited movement-based hearing.
- `ai/memory.py` — last-known player position, sound clue, and recent search
  locations.
- `ai/decision_engine.py` — PATROL, INVESTIGATE, CHASE, SEARCH, and ADAPT
  state transitions and decision explanations.
- `ai/pathfinding.py` — bounded four-neighbour A* with a Manhattan heuristic.
- `ai/adaptive_learning.py` — feedback scores for hiding areas, persisted in
  `data/monster_learning.json`.
- `game/monster.py` — collision-aware movement, cached route following,
  stuck recovery, procedural officer rendering, and F1 route diagnostics.

CHASE takes priority when the player is visible. SEARCH follows remembered
positions after sight is lost. ADAPT uses learned hiding-area scores to select
an alternate A*-validated counter-sweep. Learning is a simple feedback-based
score, not Q-learning or a trained policy. Player and police speeds remain
135 px/s and 135 px/s in PATROL/INVESTIGATE/SEARCH and 140 px/s in CHASE,
respectively.

## Performance and regression safeguards

The game loop targets 60 FPS and caps a simulated frame update at 0.05 seconds.
The existing A* expansion cap (700 nodes), 0.3-second replan interval, cached
paths, and one-plan-per-update limit are preserved. Static warehouse artwork,
title/terminal overlays, and the debug overlay are cached; sound files load
once and learning-file I/O is not performed each frame. These measures are
intended to keep rendering responsive; they are not a claim that 60 FPS has
been measured on every device.

## Project layout

```text
ai/                 Perception, memory, decisions, A*, adaptive scoring
assets/sounds/      Original generated WAV audio
data/               Player progression and per-officer learning JSON
game/                Player, police agent, world, gadgets, objectives, audio
reports/             Assignment report and screenshot checklist
screenshots/         Reserved for manually captured evidence
tests/               unittest regression and performance tests
config.py             Window, speeds, pathfinding limits, and palette
main.py               Game loop, UI, and event handling
requirements.txt      pygame-ce runtime dependency
```

`game/ai/` is a reserved package stub; the active AI modules are in the
top-level `ai/` package.

## Tests

Run all automated tests from the project directory:

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tests cover AI sensing and transitions, adaptive-learning persistence,
pathfinding limits, 60-second simulated escape performance, movement and
collisions, seeded level generation and bounded difficulty, A*-reachable
objectives and pickups, per-level attempt stars and first-completion rewards,
power-up effects and expiration, challenge deadlines, the animated roadmap,
infinite advancement, restart and learning retention, rendering, and audio
loading/muting/playback gating. Automated tests and headless rendering checks
do not replace manual playtesting; use
[`reports/SCREENSHOT_CHECKLIST.md`](reports/SCREENSHOT_CHECKLIST.md) to capture
genuine in-game evidence.
