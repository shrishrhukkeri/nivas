# NIVAS design

## 1. Purpose

NIVAS is a real-time climate and safety copilot for buildings. It detects gas, CO and poor air, explains the cause in plain words, tests its advice on a digital twin, and calls for help when nobody answers.

Every design choice follows one rule: **rules protect, AI explains.**

## 2. Meeting the brief

| Required output | NIVAS |
|---|---|
| Multi-sensor environmental telemetry | ESP32 nodes stream climate, gas, presence and sound-level data to a Raspberry Pi hub |
| GenAI orchestration and prompt pipeline | Trigger, sensor story, two-level AI, schema check, guards, safe fallback |
| Interactive building management and copilot UI | Web app for residents and managers with a live 3D twin |

## 3. System

```text
ESP32 nodes (real and virtual)
   |  MQTT over Wi-Fi, one message format for both
   v
Raspberry Pi 5 hub (one per building)
   MQTT broker > safety and escalation > live twin > local AI > web app
                                                        |          |
                          Groq gpt-oss-120b <-----------+          +--> live alerts and
                          supervisor, anonymous summary                 push notifications
```

- **Independent protection:** each node decides its own critical alarms and keeps working without the hub or internet.
- **One hub per building:** adding a room means adding a node, with no new server.
- **Real and virtual together:** a real node takes over its room from the simulator automatically. One flat with three real nodes and a simulated bedroom runs inside a building of 3 floors and 6 flats. The simulated bedroom follows the climate of the real rooms.

## 4. Nodes

| Node | Senses | Acts |
|---|---|---|
| Living room (ESP32-S3) | CO2 level, temperature, humidity, presence, loudness | Buzzer, low-voltage fan |
| Kitchen (ESP32-C3) | LPG, temperature, humidity | Buzzer |
| Bathroom (ESP32-C3) | CO, temperature, humidity | Buzzer, red LED |
| Corridor (virtual) | CO, LPG, presence | Buzzer |

The CO2 level comes from an MQ-135 calibrated to 425 ppm in fresh air and corrected for temperature and humidity. The hub accepts any CO2 sensor that sends the same message, so upgrading a sensor needs no hub change. Parts and prices are in [PARTS.md](PARTS.md).

**On the node**
- Safety runs in its own task, 20 times a second, with a watchdog that restarts a hung node.
- Gas is measured as a ratio to clean air, saved on the node. This cancels most of the difference between two modules.
- A node refuses to calibrate if its wiring could never reach the alarm level.
- A node restarted during a leak uses its saved clean-air value, so it alarms again after warm-up.
- An alarm in one room sounds every buzzer in the flat.

Wiring and setup are in the [node guide](../firmware/README.md).

## 5. Privacy by design

- **No cameras.** No images are captured anywhere.
- **No recordings.** Nodes measure loudness. Only a loud sound sends a clip of about 1.5 seconds to the hub, which labels it (alarm, impact, raised voice) and deletes it at once.
- **Sound never leaves the building.** The cloud supervisor receives the label and level only.
- **People are a range.** The twin reports empty, 1-2 or 3+, never identity, and the building manager does not see it.
- **Anonymous summaries.** The supervisor receives readings and the typed question, with no names, flat numbers or addresses added.
- **Resident control.** One switch keeps questions inside the building. Only critical alarms then use the supervisor.

## 6. Safety

| Hazard | Warning | Critical |
|---|---|---|
| CO | 35 ppm for 5 min | 100 ppm, immediately |
| LPG | About 800 ppm, a clear rise above normal | About 2,000 ppm, 3 readings in a row |

**Escalation**
1. The node sounds its buzzer, the app alerts the flat, and nearby flats are warned.
2. After 60 seconds without an answer, family and building security are alerted together.
3. "I'm OK" pauses the call for help. If the air is still dangerous 60 seconds later, NIVAS asks again.
4. CO at 300 ppm or more calls for help immediately.
5. A node that goes silent during an alarm counts as no reply.

**LPG lockout:** fan and AC switching freezes until the air is safe, and the copilot cannot suggest using a switch.

**Loud sounds:** a very loud or rising sound makes the app ask "Are you OK?". During a gas or CO alarm, a loud sound cuts the wait to 30 seconds. Quiet never cancels an alarm.

**AI limits:** the supervisor can bring a call for help forward, but only when the sensors show a reason: gas at 1.5 times the alarm limit or more, a loud sound, or a sensor or node lost during the alarm. It can never delay, lower or cancel an alarm, and no alarm waits for it.

NIVAS complements certified gas and CO alarms and does not replace them.

**Cooking is not a leak:** gas that rises slowly with heat and steam stays quiet in the app. Only a leak raises an alert.

## 7. Self-checking sensors

A safety system must know when it cannot see. NIVAS checks every node and every sensor, all the time.

| Problem | How it is found | Typical time (simulator) |
|---|---|---|
| Node down, or a whole flat offline | It stops reporting | 16 s |
| Sensor removed or not answering | The node reports no signal | 3 to 8 s |
| Garbage or impossible values | Range and back-and-forth checks | 5 to 52 s |
| Stuck on one value | Gas and air sensors always move a little. A thermometer can rightly hold one value for hours, so it is reported once the other rooms have moved by 3 °C or 12% humidity without it | Gas and air: 92 s. Thermometer: 62 s after the flat changes |
| Wrong thermometer | It disagrees strongly with the other rooms | 62 s |
| Loose wire or early failure | On-device AI (Isolation Forest) that knows each signal's healthy pattern, plus a count of dropped DHT11 readings | 5 to 62 s |

**What happens next**
1. The resident and the building manager are told which sensor in which room needs attention.
2. A faulty reading is kept out of the twin and the comfort advice. If the air cannot be read, the app says so and never shows it as fresh.
3. The copilot explains the fault in plain words and gives the next step.
4. A repaired sensor is trusted again automatically after 20 seconds of good readings.

**Safety stays first:** a fault never cancels a gas or CO alarm. If a gas sensor fails, NIVAS says that protection in that room is reduced. If it fails during an alarm, the call for help continues.

**Real nodes:** each real sensor learns its own normal signal over about 40 minutes before the AI judges it. The rules work from the first reading.

## 8. Digital twin

1. **Building simulation:** air, heat, humidity and gas moving between rooms, flats and corridors.
2. **Situations:** repeatable events, such as a gas leak or guests arriving, played through virtual nodes.
3. **Live twin:** learns each room's fresh-air rate from its readings, works out whether a window is probably open, forecasts the next 15 minutes and tests actions before they are suggested.

There is no window sensor, so the twin judges the window from how fast the air clears (right 75% of the time in simulation) and uses the resident's own "I did it" as a hint. The people range is most reliable with windows shut.

The live twin sees only sensor readings, never the simulator's hidden settings, so it works the same way with real nodes.

**Automatic comfort**

| When | NIVAS does |
|---|---|
| The room is hot and someone is in it | Turns on the AC and the fan |
| CO2 climbs fast, as when guests arrive | Turns on the fan and lowers the AC by 2 °C, never below 22 °C. If the AC is off and the room is warm, starts it at 24 °C |
| It is over | Puts the resident's own settings back, or switches both off to save power if the room is empty |

A manual change pauses it for 30 minutes, and one switch turns it off. It never acts during a gas alarm.

## 9. Copilot

1. **Trigger:** an alarm, stuffy air, heat and humidity, a loud sound, an unusual pattern, or a resident's question.
2. **Sensor story:** a short packet of readings, trends, comfort and actions already tested on the twin.
3. **Straight answers:** common questions about air, heat, power, gas, sensors and a baby are worked out from the sensors, so the answer is short and always agrees with the readings.
4. **Two-level AI:** a local model in Ollama (Qwen 3.5 2B) answers other everyday questions on the hub. Groq `openai/gpt-oss-120b`, with `openai/gpt-oss-20b` as backup, writes critical summaries and reviews local answers. Offline, an alarm keeps its checked text, because a small model may not reword a warning.
5. **Schema check:** `severity`, `explanation`, `likely_cause`, `actions[]`, `emergency_summary`, `confidence`, with one retry.
6. **Guards:** a reply must be short and agree with the sensors, every number must match the packet, every action must come from the tested list, and severity cannot be lowered.
7. **Safe fallback:** hazard advice appears instantly from a fixed message in English, Hindi or Kannada. AI then adds detail.

Comfort uses PMV (ISO 7730) while the AC is on and India's adaptive model (IMAC) while it is off.

## 10. KPIs

| KPI | Target | Result so far |
|---|---|---|
| Unanswered CO to family and security | Under 90 s | 60 s (simulator) |
| Gas leak to alarm | Not set | 4.9 s average, 10 live runs (simulator) |
| Air forecast at 15 min, average error | Under 15% | 3.2% (simulator) |
| Node and sensor faults noticed | 95% | 39 of 40 (simulator) |
| False fault reports | Under 1 a day per building | 0 in 972 node-hours (simulator) |
| Alarm on the node | Under 1 s | To be measured on hardware |
| GenAI contextual relevance | 4.0 of 5 | Scoring by people still to do. Automatic on-topic checklist: 49 of 50 (local model only) |
| Structured output, first time / after fallback | 98% / 100% | 49 of 50 / 50 of 50 (local model only) |
| Numbers match telemetry | 100% | 50 of 50 replies shown |
| Fewer false alarms than fixed rules | 50% | To be measured (simulator) |
| AC energy saved at equal comfort | 10% | To be measured (simulator) |

## 11. Changes since Round 1

| Round 1 | Now | Benefit |
|---|---|---|
| Pi in every flat | One Pi per building | Lower cost, easier to scale |
| Alarms decided on the Pi | Alarms decided on each node | No single point of failure |
| Camera with face blur | No camera | Stronger privacy |
| Speaker, Telegram and calls | Buzzers, live web alerts | Simpler and more dependable |
| Gemini, small offline LLM | Local AI first, Groq as supervisor | More processing stays in the building |

## 12. Web app

- **Home** for residents, **Building** for managers, **Lab** for running situations live. Each situation is a switch, set per flat, and any mix can be on at once. The Lab shows the whole building or one flat, and shows what NIVAS did the moment a situation is switched on. In rooms with real nodes, NIVAS acts only on what the sensors say. Switching one off clears it at once in simulated rooms. A real alarm still needs 30 seconds of clean air.
- One clear status first, details on tap, large touch targets, phone and desktop layouts.
- Alerts arrive live in the app. Push notifications reach a closed app over HTTPS.
