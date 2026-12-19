# rails49

Software for running a model railroad: scheduling, dispatching and driving
trains, the UIs around them, and camera-based track occupancy. All of it is
alpha.

## Folders

Each folder is one program or site. A folder takes a sibling by path, and
[`allowed-imports.toml`](allowed-imports.toml) says which. The root licence
is MIT, and so is each folder's except `detector`, whose licence is
AGPL-3.0-only.

| Folder | What it is | Licence |
| --- | --- | --- |
| [`control`](control) | Schedules, dispatches and drives trains over the bus. | MIT |
| [`bus`](bus) | The bus modules and the bus contract: the `Bus` interface and its bindings, the topic inventory and the run clock. | MIT |
| [`dccex`](dccex) | The DCC-EX command station's UI and the processes that talk to it. | MIT |
| [`installation`](installation) | What a box installs before any railroad: the door, the page listing what the box serves, the install instructions. | MIT |
| [`look`](look) | The band, rail, dialogs and widget styling shared by the UIs. | MIT |
| [`testing`](testing) | Test helpers shared by the folders that run a real `mosquitto`. | MIT |
| [`occupancy`](occupancy) | The occupancy service, which runs the models on a camera's frames and publishes each sensor's occupancy, and its UI. | MIT |
| [`detector`](detector) | Trains and runs the object detector that finds cars in a frame. | AGPL-3.0-only |
| [`classifier`](classifier) | Trains and runs the per-sensor occupied or clear classifier. | MIT |
| [`rails49.org`](rails49.org) | The landing page at `rails49.org`. | MIT |
| [`jmri`](jmri) | The JMRI translator, not built yet. | none yet |

`r49`, `CommandStation-EX` and `.github` are repositories of their own.

## Dispatcher

- A block has a sensor at each end.
- Routing is deadlock-free
  ([why](control/docs/dispatcher/SAFETY.md#why-it-is-deadlock-free)). Opposing
  trains do not lock up a long single-track section of many blocks.

The rule list chosen in
[#2158](https://github.com/rails49/rails49/issues/2158), not yet in the code:

![The rule list in brief: twenty rules in four groups](docs/images/dispatch-rules.png)

## Automated driving

control changes a train's speed gradually itself, so a decoder runs with no
momentum of its own. A decoder with momentum runs on past where control stops
it. To keep a decoder's momentum, do not press "Set up decoder".

- "Set up decoder", in a car's Decoder section in the stock view, turns the
  decoder's momentum off.
- "Adjust top speed", in the same section, brings the decoder's top speed to
  120% of the locomotive's maximum speed, rounded up to a multiple of 5 km/h,
  from the speed curve measured as it ran.
- "Speed graph", in the model and car editors, draws the locomotive's speed
  against the speed asked.
- A stop is placed by the block's length, the distance between its two
  sensors, so the length entered in the layout editor has to be right.

The steps in order: the
[owner's guide](control/docs/OWNER.md#decoder-setup).

## Command stations and sensors

- The messages a command station's translator reads and writes: the
  [device vocabulary](bus/docs/BUS.md#device-vocabulary).
- The reference translator: [`dccex`](dccex/README.md), for DCC-EX.
- Sensors of your own: [SENSORS.md](control/docs/SENSORS.md).

## Working here

[`AGENTS.md`](AGENTS.md) holds the rules every folder shares, including the
gate. The shared words are in [`GLOSSARY.md`](GLOSSARY.md), the decisions in
[`docs/adr/`](docs/adr).

Claude Code skips `AGENTS.md` when a `CLAUDE.md` exists in the working
directory or a folder above it. If you have one there, set Project
instructions to `claude-md-and-agents-md` in `/config`. Only user settings can
hold that option; project settings cannot.
