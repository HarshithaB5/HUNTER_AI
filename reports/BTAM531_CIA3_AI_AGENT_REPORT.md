# BTAM531 CIA-3: Intelligent AI Agent

## HUNTER AI: THIEF VS POLICE

**Project runtime tested:** Python 3.14.0, pygame-ce 2.5.8  
**Audit scope:** Source, tests, documentation, runtime dependencies, and preservation of existing learning data.

## Abstract

HUNTER AI is a procedural 2D thief-versus-police escape game with an infinite
sequence of blue-toned facilities. The player collects three keys and reaches
the exit in each facility while a modular police-officer agent observes the
player through geometric vision and coarse movement-based hearing. It stores
observations, selects behavior through a finite-state decision engine, and
navigates with bounded A* pathfinding. A persistent feedback-scoring
mechanism ranks hiding areas for future searches.

The five active behaviors remain PATROL, INVESTIGATE, CHASE, SEARCH, and
ADAPT. Adaptive hiding-area scores persist between runs and influence both
ordinary search priorities and a distinct counter-sweep after repeated hiding
or a sufficiently high learned score. This visual/audio pass preserves the
agent logic and core gameplay. Original procedural WAV assets provide looping
ambience, a low-volume chase siren, and one-shot event cues. Automated
regression tests cover seeded level generation, the animated roadmap,
indefinite progression, preservation of learning, and audio-manager reuse;
remaining manual-play requirements are reported below.

## 1. Introduction and problem statement

The game models a thief trying to collect three keys and escape from a police
warehouse while an officer searches the map. A direct, omniscient pursuit
would not be an intelligent or fair opponent. The agent instead needs
to act on limited observations, remember earlier clues, navigate around
obstacles, and make its search strategy responsive to prior encounters.

The coursework problem is to build and evaluate that agent within a playable
environment, while distinguishing implemented mechanisms from future work.
This report describes the code as it exists; it does not claim learned
policies, Q-learning, or manual test results that were not observed.

## 2. Objectives

- Sense a moving thief without seeing through walls.
- Patrol, investigate movement sounds, chase visible players, and search
  remembered positions after losing sight; change strategy using learned
  hiding-area information.
- Navigate a rectangular obstacle map with a bounded pathfinder.
- Complete the three named starter facilities and procedurally generated
  follow-on levels, collecting three keys and reaching each unlocked exit.
- Preserve useful observations and use a simple, explainable feedback score
  to prioritize hiding areas.
- Keep the game responsive and provide logs useful for debugging and
  demonstration.
- Verify gameplay and agent behavior with automated regression tests.

## 3. PEAS representation

PEAS is used here as a design description of the police-officer agent. The project
does not calculate a single PEAS utility score.

| Element | Description |
|---|---|
| **Performance measure** | Find/capture the thief before escape; make progress toward relevant clues; avoid wall collisions; return to patrol when a search has expired; keep computation bounded. These are design goals, not a scored reward function. |
| **Environment** | An unbounded sequence of 800 × 600 top-down police-facility levels with static rectangular walls, a moving thief, three keys, and an exit per level. The officer has incomplete information about the thief's current location. |
| **Actuators** | Select an FSM state and a world-space target; move the police officer in x/y using state-configured speed and collision handling; update the route or patrol waypoint. |
| **Sensors** | Thief/officer positions supplied by the game, player movement status, facing direction, and wall rectangles. The perception module converts these inputs into a visibility result or a coarse sound location. Memory and persisted hiding-area scores provide retained knowledge. |

## 4. Environment and state-space representation

Each facility is stored as pygame rectangles with level-specific obstacles,
spawns, keys, and patrol points. Thief and police positions are pixel-space
rectangles; collision movement is resolved by axis. For planning, the active
facility is discretized into 20-pixel grid cells. A cell is
walkable only if the monster's 28 × 28 footprint does not overlap a wall.
Neighboring planning nodes are connected in the four cardinal directions
when the footprint can pass between them.

The officer's working state can be described as:

`(officer position, facing, FSM state, target, cached path, visibility/sound observation, memory, learned area scores)`

Position and motion are continuous/pixel-based in gameplay, while navigation
uses discrete grid nodes. The environment is partially observable from the
agent's perspective: when the player is not visible, the agent uses memory
and quantized sound clues rather than updating its last-known position from
the player's hidden location.

## 5. Intelligent-agent architecture

The implementation separates the game loop from the agent subsystems:

```text
main.Game
  ├─ game.World (starter templates and seeded generated levels)
  │    / Player / Collectibles / Audio
  └─ game.Monster (police officer)
       ├─ ai.Perception
       ├─ ai.DecisionEngine
       ├─ ai.MonsterMemory
       ├─ ai.AdaptiveLearning
       ├─ ai.AStarPathfinder
       └─ collision-aware movement and debug rendering
```

The game loop supplies the officer agent with the thief rectangle, movement
status, elapsed time, and world walls. Perception creates a sensor result;
the decision engine chooses a state and target; the officer follows a direct
clear route or an A* route and applies wall collision. Adaptive learning is
used by the decision engine when it prepares SEARCH targets and selects an ADAPT counter-sweep.

`Game` loads one `World` layout at a time. Completing a level pauses gameplay
and displays a cached city-roadmap screen. A thief marker travels smoothly
along a sampled road curve; after it arrives, the next destination is marked
unlocked, then loaded automatically after a short hold. ENTER can skip that
hold after arrival. There is no final level or final-victory state. Loading a
new level rebuilds level-local objects and the police route planner while
passing the same adaptive-learning object forward. The same `GameAudio`
object remains alive, so the looping background track is not restarted.
Restarting after capture reloads only the current level and retains its
learning object.

## 6. Perception system

`ai/perception.py` implements two distinct sensors:

- **Vision:** Default range is 280 pixels with a 110-degree field of view.
  Detection requires the player to be within range and in the facing cone.
  A segment from monster center to player center is checked against every
  wall rectangle, so an intersecting wall blocks sight.
- **Hearing:** A moving player can be heard within 220 pixels. Hearing is
  rate-limited to one estimate every 0.55 seconds. The estimated position is
  snapped to the center of a 64-pixel grid cell, rather than exposing the
  exact player coordinate. Hearing is considered when vision is unavailable.

This is geometric sensing, not image recognition or audio processing. Sound
does not currently attenuate with distance beyond the radius check and is not
blocked by walls.

## 7. Finite State Machine

The following five states have active transitions and distinct target
selection:

| State | Implemented behavior |
|---|---|
| **PATROL** | Cycles through the active level's patrol points (5, 8, or 10 for starter layouts; up to 14 for generated levels); a sound clue starts investigation. |
| **INVESTIGATE** | Moves toward the latest estimated sound location; arrival starts SEARCH. A visible player preempts it with CHASE. |
| **CHASE** | Takes priority whenever vision succeeds, follows the player's current position, and refreshes last-known memory. Losing sight begins SEARCH from the remembered position. |
| **SEARCH** | Visits the last-known location, nearby offsets, and eligible learned hiding areas. It can switch to INVESTIGATE on a sound clue or CHASE on vision; after the configured 10-second search timeout it returns to PATROL. |
| **ADAPT** | Enters after repeated hiding observations in the last-known area or when a learned area's score reaches 2.0. It selects a clockwise four-flank counter-sweep around the chosen learned area, avoiding recently searched flanks when possible. Each flank is validated through the existing A* movement path; unreachable targets are skipped. A completed sweep resumes normal SEARCH, the shared timeout returns to PATROL, a sound clue switches to INVESTIGATE, and vision immediately preempts with CHASE. |

ADAPT differs from ordinary SEARCH: it probes four positions one 80-pixel
hiding-area width around the learned area's center, rather than starting with
the last-known point and its 48-pixel offsets. Its target choice is
deterministic and explainable; it is not a trained policy or Q-learning.

## 8. A* pathfinding

`ai/pathfinding.py` implements A* on the four-neighbor grid. Every grid edge
has unit cost, and the heuristic is Manhattan distance:

`h(n, goal) = abs(n.x - goal.x) + abs(n.y - goal.y)`

The heuristic is admissible for this four-directional, unit-cost graph.
Candidate nodes and neighbor edges are checked against the monster's
footprint; resulting routes are smoothed only where a sampled footprint
line-clear check allows a shortcut. Start and goal positions are mapped to
nearby walkable nodes.

The configured search cap is **700 expanded nodes per A* call**. The monster
also caches paths, waits at least 0.3 seconds between replans, replans when
the target moves by at least 44 pixels or the route is obstructed, and limits
itself to one path plan per update. ADAPT specifically routes each selected
flank through A* even when a direct line appears clear, and skips a flank if
no route is returned. It detects insufficient progress and
tries alternatives. An empty path is handled as an unreachable/no-route
result rather than an unbounded search. The expansion cap is a deliberate
responsiveness safeguard; a very long or disconnected route can be rejected
even if a more exhaustive search might find one.

## 9. Memory and knowledge representation

`ai/memory.py` stores:

- Last known player position and time it was detected.
- Most recent estimated sound location.
- Up to 40 distinct recent search positions.

The last-known position is updated only when vision confirms the player.
SEARCH retains this position after visual contact is lost and uses it to
initialize search locations.

## 10. Adaptive learning algorithm

`ai/adaptive_learning.py` implements a small per-area feedback score. It is
not Q-learning and does not train a policy or neural model.

1. A hiding observation is mapped to the center of an **80-pixel area**.
2. An accepted sight-loss encounter adds one observation to that area.
   Duplicate encounter identifiers are ignored, and a one-second global
   cooldown prevents repeated rapid observations from inflating counts.
3. When a learned area is reached during a search that ends unsuccessfully,
   its unsuccessful-search count increases.
4. The score is computed as:

   `score(area) = max(0, observations(area) - 0.5 × unsuccessful_searches(area))`

5. Areas with a score of at least **2.0** are ranked ahead of ordinary nearby
   search offsets. This score threshold can also initiate ADAPT; a second
   accepted observation in the current hiding area can trigger ADAPT even if
   prior unsuccessful searches have lowered its score.
6. During ADAPT, the monster visits up to four deterministic flank positions
   around the selected learned area. The existing pathfinder checks each
   target and unreachable flanks are skipped. After the sweep, normal SEARCH
   resumes without immediately repeating the anchor location.

The JSON file stores the integer observation and unsuccessful-search counts;
the score is derived when read. Writes use a temporary file followed by
`os.replace`. Missing/empty/corrupt or unsupported files are handled without
crashing, with warnings for relevant I/O or format errors. F2 resets the
current learning data and removes the persisted JSON file.

## 11. Explainable AI

The decision engine appends short explanations for state transitions,
patrol-point changes, search progress, unreachable targets, and adaptive
priority decisions. ADAPT logs its trigger, selected counter-sweep, target
changes, unreachable flanks, and exit reason. The in-memory decision log is
capped at 40 entries. The HUD shows the latest decision, and F1 exposes the
current FSM state, adaptive strategy, recent log, current target/path,
perception radius and bearing lines, memory markers, learned-area count,
highest score, and latest adaptive decision.

## 12. Implementation details and project structure

```text
ai/                 Active perception, memory, decision, A*, learning modules
assets/sounds/      Original procedurally generated WAV effects
data/               Existing monster_learning.json; preserved by this audit
game/               Player, police agent, starter/generated layouts, keys, audio
game/ai/             Reserved package stub; not the active AI package
reports/             Assignment report and screenshot checklist
screenshots/         Reserved for manually captured evidence; none fabricated
tests/               unittest regression and performance tests
config.py            Window, movement, pathfinding, and visual constants
main.py              Game loop, UI, audio triggers, and event handling
README.md            Installation, controls, architecture, and test guide
requirements.txt     pygame-ce runtime dependency
```

The first three layouts are **Training Warehouse** (fewer obstacles and five
patrol points), **Restricted Facility** (additional obstacles and eight patrol
points), and **High Security Zone** (the most obstacles and ten patrol
points). Levels after those templates use the third layout as a base, then add
seeded obstacle arrangements and new patrol positions. Added obstacles grow
one per level up to 12; extra patrol points grow one per level up to six.
Thereafter, deterministic variations continue at these bounded caps. All
levels stay within the existing 800 × 600 world and retain exactly three key
locations and one exit. A generation-time connectivity check uses the A*
planner's grid, agent footprint, and movement clearance to ensure the thief
can reach the keys and exit and the police can reach its spawn, patrols, keys,
and exit. Regression tests also query the unchanged bounded A* directly on
representative generated seeds. Police speed does not increase by level.

After each exit, a cached blue city roadmap displays recent completed stops
and the next unlocked destination. The thief marker interpolates along a
sampled curved road for 3.2 seconds, followed by a 1.2-second unlocked hold;
ENTER can skip only that final hold. The next level loads automatically.
History is capped to four completed stops plus the next stop, so the display
does not grow with the level count. No final level or victory screen exists.

The game's blue warehouse, thief, uniformed officer, keys, HUD, and screens are
procedural and require no image files. WAV clips in `assets/sounds/` were
generated for this project using Python's standard `wave` and `math` modules.
No third-party music or copyrighted assets were used. The low-volume ambient
loop starts once; a siren loops only during CHASE. Pickup, detection, victory,
and capture cues are one-shot effects on dedicated channels. **M** mutes and
restores mixer volumes. Missing audio files or an unavailable mixer are
reported as warnings and leave the game playable without sound. Footsteps are
omitted to avoid repetition.

The game runs locally without paid APIs or external AI services. The active
level's static map surface is drawn once when that level loads. Movement
speeds remain 135 px/s for the thief and for police PATROL/INVESTIGATE/SEARCH;
CHASE uses 140 px/s. The loop retains its 60 FPS target and 0.05-second frame
clamp. Warehouse artwork and reusable UI/debug overlays are cached, effects
load once, and there is no audio or learning-file I/O in the per-frame loop.
The FPS target is not a measured guarantee for all devices.

## 13. Testing methodology and results

### Automated tests

The complete suite was run with:

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

**Result: 64 tests passed, 0 failures** (Python 3.14.0, pygame-ce 2.5.8).
Coverage includes:

- Vision range/FOV/wall occlusion, chase priority, movement tracking, and
  loss-of-sight memory.
- Hearing-driven investigation; SEARCH movement, timeout, and patrol return.
- A* expansion cap, unreachable targets, route detours, stuck recovery, and
  performance during a 60-second simulated escape.
- Learning observation deduplication, scoring, failed-search penalties,
  persistence, corruption handling, reset, repeated/high-score ADAPT entry,
  counter-sweep selection, CHASE preemption, successful exits, and A*-based
  unreachable-flank skipping.
- Player wall collision, monster wall avoidance, key collection, exit
  unlocking/winning, capture, restart, debug drawing, and visual/collision
  geometry separation.
- Three named starter layouts and seeded generated levels; bounded, predictable
  difficulty; A*-reachable keys, exits, and patrol points; locked-exit
  collision/unlocking; roadmap travel and unlock timing; progression beyond
  Level 3; current-level restart; adaptive-learning retention; and reuse of
  the same audio manager across levels.
- Audio asset loading, missing/unsupported-file and mixer-failure fallback, mute/unmute,
  single-start background music, duplicate effect suppression, chase-siren
  transitions, and pickup/victory/capture sound triggers.

The final 60-second stress run reported 69 A* calls, 21 maximum node
expansions, and 0.002784 seconds maximum observed A* call time. These are
measurements from automated simulation in this environment, not a guarantee
for all hardware, maps, or real-time frame rates.

A headless smoke test initialized the real `main()` entry point, rendered the
title frame, and exited cleanly on a simulated pygame QUIT event.

The `data/monster_learning.json` SHA-256 was identical before and after the
full test suite
(`68DE27F6D7FF92C899FC736E1A47143763F407A61839522A143D7F75FF3E4674`);
tests that write learning data use temporary locations. The learning data was
not reset or overwritten.

### Manual gameplay still required

No interactive desktop play session was performed for this update. Automated
tests and the headless smoke test do not establish that the game feels
balanced, that audio is audible on a user's device, that keyboard event
bindings behave correctly on a physical keyboard, or that screenshots depict
natural gameplay. Verify audio and controls on the target device, then capture
and complete the unchecked items in
[SCREENSHOT_CHECKLIST.md](SCREENSHOT_CHECKLIST.md).

## 14. Results and limitations

The architecture, five active behavior states, bounded A*, last-known-player
memory, JSON persistence, feedback scoring, explainability, unbounded level
progression and roadmap transitions, core gameplay, blue procedural
presentation, and optional original audio are covered by automated
regressions. The dependency list contains only pygame-ce:
source and tests contain no NumPy imports, so NumPy is unnecessary. NumPy was
not uninstalled from the existing virtual environment.

Submission risks and limitations:

1. Hearing is coarse but does not model wall attenuation, direction, or
   loudness.
2. The adaptive model is a hand-designed counter/penalty score with a global
   cooldown; it has no statistical confidence, decay, or learned policy.
3. ADAPT probes four flanks around a learned-area center rather than
   reasoning over continuous hiding regions; environmental geometry and
   partial sweeps may leave some flanks unvisited.
4. A* is grid-based and capped at 700 expansions, so a difficult reachable
   destination may be skipped.
5. Audio initialization and event triggering are tested with SDL's dummy
   audio driver; playback quality, volume balance, and compatibility with
   physical audio devices remain unverified.
6. Interactive control/event testing and all requested screenshots remain
   manual tasks. The automated test suite does not measure real-world 60 FPS.

## 15. Conclusion

The project is a test-backed, modular game agent with practical perception,
memory, search, pathfinding, persistent feedback, and explanations. The
learning mechanism is real but deliberately modest: past hiding frequency
raises a score, unsuccessful reached searches reduce it, and sufficiently
high-scoring reachable areas are tried earlier and can trigger a distinct
ADAPT counter-sweep. The FSM combines this feedback with perception, memory,
bounded navigation, and clear CHASE priority; it remains a hand-designed
agent rather than a learned policy.

## 16. Future enhancements

- Improve sound estimation with directional uncertainty and obstacle-aware
  attenuation.
- Add score decay or confidence handling and evaluate ADAPT behavior across
  multiple controlled encounters.
- Add end-to-end event tests for ENTER, F1, F2, R, and ESC.
- Conduct manual playtests, tune difficulty from observations, and capture
  authentic evidence for every supported state.

## References

1. Russell, S. J., & Norvig, P. (2020). *Artificial Intelligence: A Modern
   Approach* (4th ed.). Pearson. The authors' site includes the intelligent
   agents and problem-solving/search chapters:
   [aima.cs.berkeley.edu](https://aima.cs.berkeley.edu/).
2. Hart, P. E., Nilsson, N. J., & Raphael, B. (1968). “A Formal Basis for the
   Heuristic Determination of Minimum Cost Paths.” *IEEE Transactions on
   Systems Science and Cybernetics*, 4(2), 100–107.
   [doi:10.1109/TSSC.1968.300136](https://doi.org/10.1109/TSSC.1968.300136).
3. Python Software Foundation. *Python 3.14 Library Reference*:
   [unittest](https://docs.python.org/3.14/library/unittest.html) and
   [json](https://docs.python.org/3.14/library/json.html).
4. pygame-ce contributors. *pygame-ce documentation*:
   [pyga.me/docs](https://pyga.me/docs/).
5. Project implementation references: [ai/perception.py](../ai/perception.py),
   [ai/memory.py](../ai/memory.py), [ai/decision_engine.py](../ai/decision_engine.py),
   [ai/pathfinding.py](../ai/pathfinding.py),
   [ai/adaptive_learning.py](../ai/adaptive_learning.py), and
   [game/monster.py](../game/monster.py).
