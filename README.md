# NIVAS

**A private climate and safety copilot for homes and whole buildings.**

NIVAS senses the air in every room, sounds an alarm on the spot when gas or CO is found, explains what is happening in plain words, and alerts family and security if nobody answers. No cameras. No recordings.

> Rules protect. AI explains.

Built by Team Streetwise for the Samsung Innovation Campus Hackathon 2026, Problem Statement 2: *GenAI-Powered Multimodal Indoor Ambient Climate & Building Safety Copilot*.

**[Try the live demo](https://nivas.run.place)** · **[See the slides](presentation/NIVAS_Streetwise.pptx)**

The demo runs on simulated rooms and sleeps when nobody is using it, so the first visit can take a minute or two. If your network blocks that address, use [nivas-1hj8.onrender.com](https://nivas-1hj8.onrender.com).

![The Lab: guests on a hot afternoon, and NIVAS has turned on the AC and fan](docs/images/lab.png)

| Home | Gas alarm | Sensor check |
|---|---|---|
| ![Home](docs/images/home.png) | ![Gas alarm](docs/images/alarm.png) | ![Sensor fault](docs/images/sensor-fault.png) |

## How it meets the brief

| The brief asks for | In NIVAS |
|---|---|
| More than rigid rules such as "if temp > 26, turn on AC" | Temperature, humidity, air quality, gas, presence and sound are read together, and every action comes with a reason |
| Multi-sensor environmental telemetry | One ESP32 node per room reports to a Raspberry Pi 5 over MQTT |
| GenAI orchestration and prompt pipeline | Structured sensor summary, local model, optional cloud review, fixed JSON reply, checks |
| Explanations, AC and ventilation advice, emergency summaries | Short answers in Home, actions tested on the digital twin, and an AI summary of each gas or CO alarm |
| Interactive building management and copilot UI | Home for residents, Building for managers, Lab for simulations |

| KPI in the brief | Result so far |
|---|---|
| GenAI Contextual Relevance | 49 of 50 replies on topic (automatic checklist, local model) |
| Structured Output Integrity | 49 of 50 in the right format on the first try, 50 of 50 after checks |
| Edge Anomaly Response | About 5 seconds from the start of a gas leak to the alarm (simulation) |
| Bonus: Sensor Fault Detection | 39 of 40 faults noticed (simulation) |

NIVAS is multimodal through its sensors and sound. It has no camera, by choice.

## What is in this repository

| Folder | What it holds |
|---|---|
| [presentation](presentation) | The slides (PowerPoint, with speaker notes) |
| [firmware](firmware/README.md) | Arduino sketch for the three ESP32 nodes, with wiring |
| [nivas](nivas) | The hub that runs on the Raspberry Pi: safety, digital twin, AI, simulator |
| [web](web) | The web app with the live 3D view |
| [deploy](deploy/README.md) | Setup for the Raspberry Pi 5 |
| [docs](docs) | [Design](docs/DESIGN.md), and [parts and cost](docs/PARTS.md) |
| [tests](tests), [evals](evals) | Automated tests, and the scripts behind every result below |

## How it works

![Architecture](docs/images/architecture.png)

1. **Sense.** An ESP32 node in each room reads air, heat, gas, presence and loudness.
2. **Protect.** The node decides its own alarm and sounds its own buzzer. It needs no hub, Wi-Fi or AI.
3. **Understand.** One Raspberry Pi 5 serves the building. Its digital twin learns each room, forecasts the next 15 minutes and tests comfort advice before it is offered.
4. **Explain.** Common questions are answered straight from the sensors. In English, a small AI model on the hub (Qwen 3.5 2B) handles the rest. In Hindi and Kannada, the fixed messages work offline and the cloud model adds to them when online.
5. **Act.** NIVAS cools a hot room and turns the fan on when guests arrive. If an alarm goes unanswered for 60 seconds, family and security are alerted.

A larger cloud model (Groq `openai/gpt-oss-120b`) can review answers when online. It is optional.

### What keeps the AI safe

- Every reply must fit a fixed format, use only real sensor numbers and pick only from checked actions. Otherwise a checked message is shown.
- AI can bring a call for help forward, and only when the sensors show a reason. It can never delay, lower or silence an alarm.
- During a gas leak, fan and AC switches lock, because a switch can spark.

### Sensors that check themselves

A dead gas sensor looks exactly like clean air. NIVAS checks every node and sensor all the time, reports one that is offline, removed, stuck, loose or sending garbage, and keeps its readings out of the advice. A fault never cancels a gas alarm.

### Privacy

- No cameras anywhere, and people are only a range: empty, 1-2 or 3+.
- The living room node measures loudness. A very loud sound sends a clip of about 1.5 seconds to the hub, which labels it and deletes it at once. Sound never leaves the building.
- The cloud model receives readings and the typed question. NIVAS adds no names or flat numbers.

## Results so far

**AI replies:** 50 situations, using only the local model, Qwen 3.5 2B, on a laptop.

| Check | Result |
|---|---|
| Model's first reply has the right format | 49 of 50 |
| Model's first reply passes every guard | 40 of 50 |
| Reply shown is valid and agrees with the sensors | 50 of 50 |
| Reply shown is on topic (automatic checklist) | 49 of 50 |

Of the 50 replies shown, 28 came straight from the sensors, 12 were checked safety messages and 10 were written by the model. The same situations were used while tuning.

**Safety and twin:** measured on the building simulator, which runs the same hub code and messages as real nodes.

| Check | Result |
|---|---|
| Start of a gas leak to the alarm | 4.9 seconds on average, 10 live runs |
| Unanswered CO alarm to family and security | 60 seconds |
| 15-minute CO2 forecast, average error | 3.2% (5.0% if you assume no change) |
| Injected node and sensor faults noticed | 39 of 40, within 92 seconds |
| False fault reports | 0 in 972 node-hours |
| People range right, windows shut | 123 of 144 |
| People range right, a window open | 95 of 144 |

### Project status

| Part | Status |
|---|---|
| Hub, digital twin, AI and web app | Working, with automated tests |
| Node firmware | Compiles for ESP32-S3 and ESP32-C3. Its safety logic is tested against the hub on a computer |
| Real boards and Raspberry Pi | Next: wire, calibrate and measure |
| Hindi and Kannada text | Written, to be checked by fluent speakers |
| Bedroom and the other flats | Simulated, so a full building can be shown |

## Try it on a computer

No hardware needed: a full building is simulated. You need Python 3.12 with [uv](https://docs.astral.sh/uv/), Node.js 20.19 or newer, and [Ollama](https://ollama.com) for the local AI.

```bash
git clone https://github.com/shrishrhukkeri/nivas.git
```

```bash
cd nivas
```

```bash
uv sync
```

```bash
npm --prefix web install
```

```bash
npm --prefix web run build
```

```bash
cp .env.example .env
```

```bash
ollama pull qwen3.5:2b
```

```bash
uv run python -m nivas
```

Open http://localhost:8000 and go to **Lab**. Switch on any mix of situations, such as guests, a hot afternoon, a gas leak or a removed sensor, and watch NIVAS respond.

To turn on the cloud supervisor, add a Groq key to `.env`. Never commit that file.

## Build the real thing

1. Set up the Raspberry Pi 5 with the [Pi guide](deploy/README.md).
2. Wire the three nodes and upload the sketch from the Arduino IDE with the [node guide](firmware/README.md). It is one sketch: pick the room, then upload.
3. A real node takes over its room from the simulator by itself.

The sensors for a full flat cost ₹1,875, plus three ESP32 boards. See [parts and cost](docs/PARTS.md).

## Test it

```bash
uv run python -m pytest tests
```

```bash
uv run python evals/sensing.py 0
```

```bash
uv run python evals/faults.py faults 0
```

```bash
uv run python evals/faults.py quiet 0
```

```bash
uv run python evals/copilot.py
```

The last number is the random seed. Forecast and people figures use seeds 0 to 3 and 11 to 14. Faults noticed use seeds 0 and 1, and false reports use seeds 0 to 5.

**Important:** NIVAS is a prototype. Keep certified gas and CO alarms in place alongside it.
