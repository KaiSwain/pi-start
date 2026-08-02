# PiSpace Project Context

## Purpose Of This File

This file is meant to be a durable handoff document for any AI agent or human collaborator.
This repository has already gone through many rounds of iteration, debugging, and behavioral tuning.
The goal of this document is to preserve the practical context that is normally lost between sessions.
Use this file before making changes.
Use this file before diagnosing runtime behavior.
Use this file before changing audio devices, wake word logic, stop phrase logic, lights, LedFx, WLED, or systemd behavior.
Assume the user wants pragmatic fixes, not abstract architecture work.
Assume the user is working on a Raspberry Pi voice assistant for real use in a room, not a toy demo.
Assume reliability matters more than elegance.

## High Level Summary

Project name: PiSpace.
Location: `/home/kaipi/pispace/start`.
Primary runtime language: Python 3.13 in a local virtualenv.
Primary hardware target: Raspberry Pi on Linux.
Primary interaction model: wake word, live voice chat, spoken responses, and room-light control.
Main light backends: direct WLED JSON API and LedFx JSON API.
Main conversation backend: OpenAI Realtime API over WebSocket.
Main wake word backend: `openWakeWord` using built-in `hey_jarvis`.
Main one-shot speech backend: OpenAI standard TTS.
Main deployment model: `systemd` service plus helper shell script.
The user calls the assistant Jarvis.
The configured wake phrase is `hey jarvis`.
The configured stop phrase is `bye jarvis`.
The project is expected to run detached from SSH and survive reboots.

## User Goals

The user wants a Raspberry Pi assistant that feels like a room AI, not a chatbot script.
The user wants the assistant to control room lights.
The user wants daily alarms.
The user wants the assistant to speak.
The user wants a continuous voice conversation after the wake word.
The user wants the assistant to be supportive in the morning.
The user wants Bible verse support in the morning routine using the World English Bible.
The user wants both WLED and LedFx hooked up.
The user wants natural voice commands for both static lighting and audio-reactive lighting.
The user wants the system to be resilient to device reordering and boot-time weirdness.
The user wants context preserved so future AIs do not repeat the same mistakes.

## Non Goals

This project is not aiming for a generalized plugin framework.
This project is not aiming for cloud orchestration.
This project is not aiming for multi-user support.
This project is not aiming for heavy front-end work.
This project is not aiming for an enterprise deployment model.
This project is not aiming for elegant purity over practical behavior.
This project is not aiming to replace LedFx or WLED.
This project is not aiming for perfect offline assistant behavior.
This project is not aiming to expose every possible lighting option immediately.
This project is not aiming to keep old design decisions if they hurt real behavior.

## Current Working Directory Layout

Root folder: `start`.
Key top-level files: `.env`, `.env.example`, `main.py`, `requirements.txt`, `run_pispace.sh`, `install_service.sh`, `pispace.service`.
Key top-level folders: `assets`, `config`, `core`, `data`, `devices`, `logs`, `services`, `shared`, `venv`.
Audio assets are in `assets/sounds`.
Generated response audio is cached in `assets/sounds/response.mp3`.
Alarm audio can be cached in `assets/sounds/alarm.mp3`.
Runtime logs are written to `logs/pispace.log`.
Persistent reminder data lives in `data/reminders.json`.
The local Python environment is in `venv`.

## File Structure Snapshot

`.`
`./assets`
`./assets/icons`
`./assets/sounds`
`./assets/sounds/alarm.mp3`
`./assets/sounds/mic_monitor.wav`
`./assets/sounds/response.mp3`
`./config`
`./config/__init__.py`
`./config/settings.py`
`./core`
`./core/__init__.py`
`./core/logger.py`
`./core/scheduler.py`
`./data`
`./data/reminders.json`
`./devices`
`./devices/__init__.py`
`./devices/lights.py`
`./devices/microphone.py`
`./devices/speaker.py`
`./.env`
`./.env.example`
`./install_service.sh`
`./logs`
`./logs/pispace.log`
`./main.py`
`./mic_monitor.py`
`./pispace.service`
`./requirements.txt`
`./run_pispace.sh`
`./services`
`./services/alarm_service.py`
`./services/__init__.py`
`./services/ledfx_controller.py`
`./services/voice_assistant.py`
`./shared`
`./shared/__init__.py`
`./shared/realtime.py`
`./shared/tts.py`
`./venv`

## Core Runtime Flow

The system boots under systemd.
`run_pispace.sh` launches the app inside the virtualenv.
`main.py` is the actual Python entry point.
`main.py` suppresses noisy ALSA and JACK logs before importing audio libraries.
`main.py` creates the WLED controller.
`main.py` creates the LedFx controller.
`main.py` creates the wake-word microphone object.
`main.py` speaks a startup message using OpenAI standard TTS.
`main.py` starts the alarm service in a background thread.
`main.py` starts the voice assistant loop on the main thread.
The voice assistant waits for the wake word locally.
When the wake word fires, the standby stream is released.
The realtime voice session opens.
Mic audio is streamed to OpenAI Realtime.
GPT responds with realtime audio.
Lights indicate session state.
The session remains open until the stop phrase is detected or an error ends it.
After session exit, the wake-word detector returns to standby.

## Main Files And Their Roles

`main.py` is the orchestrator.
`config/settings.py` loads environment variables and exposes a frozen settings object.
`core/logger.py` sets up console and file logging.
`core/scheduler.py` contains scheduling helpers for alarms.
`devices/lights.py` handles direct WLED HTTP JSON control.
`devices/microphone.py` handles openWakeWord standby listening.
`devices/speaker.py` handles local MP3 playback.
`services/alarm_service.py` handles the daily alarm.
`services/voice_assistant.py` handles the wake-word loop and all voice control behavior.
`services/ledfx_controller.py` handles LedFx HTTP JSON API control.
`shared/realtime.py` handles OpenAI Realtime streaming, events, stop phrase detection, and local command interception.
`shared/tts.py` handles one-shot OpenAI TTS generation and playback.

## `main.py` Details

`main.py` intentionally suppresses low-level ALSA and JACK noise before importing PyAudio-related dependencies.
That suppression exists because otherwise logs become unreadable on the Pi.
Do not casually remove the stderr redirection and libasound handler logic.
`main.py` instantiates `LightsController(settings)`.
`main.py` instantiates `LedFxController(settings)`.
`main.py` instantiates `Microphone(settings)`.
`main.py` creates `morning_check_in_event = threading.Event()`.
`main.py` starts startup speech with `speak_text(settings, settings.startup_text)`.
`main.py` starts the `AlarmService` as a daemon thread.
`main.py` instantiates `VoiceAssistant(settings, lights, microphone, ledfx=ledfx, morning_check_in_event=morning_check_in_event)`.
The voice assistant loop blocks forever on the main thread.

## `config/settings.py` Details

Settings are loaded with `python-dotenv`.
The `Settings` dataclass is frozen.
This is intentional to reduce accidental mutation at runtime.
Settings include alarm timing and alarm text.
Settings include morning routine options.
Settings include WLED URL.
Settings include LedFx URL and optional LedFx defaults.
Settings include OpenAI API key.
Settings include OpenAI TTS voice.
Settings include Realtime model and Realtime voice.
Settings include wake-word model options.
Settings include stop phrase.
Settings include mic and speaker device selection.
Settings now include `mic_device_name` for safer audio pinning.
`MIC_DEVICE_NAME` should be preferred over `MIC_DEVICE_INDEX` when possible.

## `core/logger.py` Details

The logger writes colored output to the console.
The logger writes plain text to `logs/pispace.log`.
Every module creates a named logger.
Useful names include `main`, `voice`, `microphone`, `realtime`, `lights`, `ledfx`, `alarm`, `speaker`, and `tts`.
This logger is important because the project has already gone through many rounds of real hardware debugging.
Do not remove file logging.
Do not downgrade critical logs to debug unless the logs are clearly too noisy.

## `devices/lights.py` Details

This file talks directly to WLED via its JSON API.
The configured endpoint is the WLED state endpoint.
It supports solid colors.
It supports brightness.
It supports percent brightness.
It supports dim and brighten helpers.
It supports `flash_red()` for alarm behavior.
It supports `flash_yellow_once()` for session exit feedback.
It supports WLED effect discovery via `/json/eff`.
It supports WLED effect selection by effect name or ID.
It supports WLED preset activation by preset ID or alias.
WLED remains the backend for direct static room-light commands.

## `devices/microphone.py` Details

This file uses `openWakeWord`.
The built-in model is `hey_jarvis`.
The standby sample rate is 16 kHz mono.
The standby chunk size is 1280 samples.
This file is for wake-word detection only.
It is not the realtime streaming path.
The file now tracks `selected_mic_device_name`.
The file now supports preferred device selection by name substring.
The file tries to use `MIC_DEVICE_NAME` before relying on `MIC_DEVICE_INDEX`.
The file keeps a fallback path for numeric index or first usable input.
The file exposes `release()` so the standby stream can be closed before realtime takes over.
The file exposes `suppress_for(seconds)` to avoid immediate retrigger after session exit.
The file logs wake-word scores periodically.

## `devices/speaker.py` Details

This file handles one-shot playback for generated MP3 files.
This is used for startup speech.
This is used for alarm speech.
This is used for short local acknowledgements outside the realtime voice stream.
Historically, one-shot playback was easy to overlook during debugging because realtime audio uses a different output path.
Any future changes here should consider whether the configured speaker device index is actually honored.
If a user says they cannot hear Jarvis, check both this file and the realtime output stream path.

## `services/alarm_service.py` Details

The alarm runs in a background thread.
The alarm is scheduled daily.
The alarm can use morning-specific text when the morning routine is enabled.
The alarm can signal the main thread to open a morning check-in session.
The alarm can trigger lights behavior as part of wake-up flow.
The alarm should not take over permanent control of the process.
It is meant to coexist with the voice assistant.

## `services/voice_assistant.py` Details

This is the operational heart of the assistant.
It loops forever waiting for the wake word.
It owns the decision to enter a realtime conversation.
It owns local spoken-command interception for room lights.
It owns LedFx voice command routing.
It owns morning routine conversation behavior.
It owns session light-state transitions.
It owns the post-session wake-word cooldown.
It appends dynamic identity and stop-phrase instructions into the realtime prompt.
It currently assumes the assistant’s name is Jarvis.
If the user asks the assistant’s name, it should respond with Jarvis.

## `services/ledfx_controller.py` Details

This file talks to LedFx over HTTP JSON.
It uses `LEDFX_URL` from config.
It can list virtuals.
It can list scenes.
It can list effects via the LedFx schema endpoint.
It can resolve effect names using both effect IDs and display names.
It can activate a virtual.
It can deactivate a virtual.
It can activate a scene.
It can deactivate a scene.
It can set an effect on a virtual.
It can apply a default scene or default effect.
If no default scene exists, it prefers a default effect.
If no default effect exists, it tries the virtual’s current or last effect.
If none of those exist, it falls back to `fade`.
LedFx is the backend for explicit music-reactive or LedFx-targeted commands.

## `shared/realtime.py` Details

This file handles OpenAI Realtime WebSocket sessions.
It also handles local fallback transcription when OpenAI does not return input transcripts.
It includes stop-phrase matching logic.
It includes fuzzy alias logic for `bye jarvis`.
It contains the mic streaming loop for realtime sessions.
It contains the speaker playback loop for realtime sessions.
It pauses mic forwarding while GPT is speaking to reduce self-listening.
It attempts to cancel GPT responses if a local light command is handled.
It now suppresses auto-generated GPT responses for empty or untranscribed turns to avoid runaway loops.
This file has been a major source of iteration and subtle bugs.

## `shared/tts.py` Details

This file handles one-shot speech generation.
It calls the standard OpenAI TTS endpoint.
It saves generated audio to a file.
It asks the speaker module to play the result.
It is separate from realtime voice.
Startup speech and alarm speech use this path.
Some local acknowledgements also use this path.

## Startup Behavior

On startup, lights are initialized.
On startup, LedFx controller is initialized.
On startup, wake-word microphone is initialized.
On startup, startup speech is generated.
On startup, startup speech is played.
On startup, the alarm thread is started.
On startup, the voice assistant enters standby.
On startup, the wake-word detector is primed with a short audio window.
After priming, wake-word scores should appear in logs while idle.
If wake-word scores do not appear, the app is probably not in standby.
If realtime mic-level logs appear instead, the app is probably already inside a live session.

## Wake Word Behavior

The wake word is `hey jarvis`.
The local detection model is `hey_jarvis`.
Wake-word detection is fully local.
Wake-word detection should work even without the cloud conversation path.
The threshold has been tuned multiple times.
Too high makes Jarvis hard to wake.
Too low makes false triggers more likely.
The assistant turns blue when the wake word is accepted.
If blue does not appear, check whether the app is already in a live session.
If blue does not appear and wake-word scores remain near zero, the local detector is not firing.
If blue appears but no voice session follows, the issue is after standby detection.

## Realtime Session Behavior

After the wake word, the app opens a realtime WebSocket session to OpenAI.
The realtime session stays open for multiple turns.
The realtime session should close on `bye jarvis`.
The session can also exit on errors.
While the session is open, wake-word standby is not active.
The user should not expect `hey jarvis` to do anything while already inside a session.
The lights should usually turn blue when listening.
The lights should usually turn green when GPT is responding.
Empty speech turns used to create loops.
A guard was added to cancel GPT responses when a turn produced no usable transcript.

## Stop Phrase Behavior

The stop phrase is `bye jarvis`.
The project previously used other stop phrases.
Historically the stop phrase changed from `chat stop` to `goodbye` and then to `bye jarvis`.
This was done to make voice behavior feel more natural.
The downside is that `bye jarvis` can be misheard.
The system uses fuzzy matching to catch reasonable variations.
This can occasionally be too aggressive.
Examples of bad fallback interpretations have included `Play Jarvis` being treated as `bye jarvis`.
Stop phrase matching remains a known sensitivity area.

## Morning Routine Behavior

The morning routine is enabled by config.
The morning routine has its own alarm text.
The morning routine has its own prompt text.
The morning routine has its own longer instruction block.
Morning responses should include supportive tone.
Morning responses should include exactly one short WEB verse or a clearly labeled paraphrase.
Morning responses should include a practical supportive suggestion.
The morning routine can still react to light commands.
The morning routine preserves the same stop phrase behavior.

## WLED Versus LedFx

WLED and LedFx are different systems.
WLED is the direct device/strip controller and exposes JSON state endpoints.
LedFx is a higher-level audio-reactive effect controller that can drive WLED devices.
PiSpace currently supports both.
Static color and brightness changes default to WLED.
Explicit LedFx or music-reactive requests default to LedFx.
WLED effect and preset requests stay on WLED.
LedFx scene and effect requests stay on LedFx.
When the user says `lights magnitude`, the system now maps that to a LedFx Magnitude effect configuration.

## Current LedFx Integration Notes

LedFx is expected at `http://127.0.0.1:8888` unless configured otherwise.
LedFx must be running for LedFx commands to work.
PiSpace does not automatically guarantee LedFx is running unless the environment or another service starts it.
The LedFx virtual in use has been `wled-35269c` in recent sessions.
The LedFx default effect has recently been `fade`.
If LedFx scenes are empty, scene commands will fail.
The user has a LedFx UI available and has shown a screenshot of Magnitude with Bass and Mirror toggles.

## Current WLED Integration Notes

WLED uses its JSON API endpoint.
Static color changes are direct WLED calls.
Brightness changes are direct WLED calls.
Exact percentage brightness changes are direct WLED calls.
WLED effect discovery is dynamic via `/json/eff`.
WLED preset aliases can be configured in `.env`.
WLED is still important even when LedFx is installed.

## Known Device And Audio Context

The system runs on Linux on a Raspberry Pi.
ALSA and JACK warnings are common and mostly noise.
There has been repeated device-index instability.
Numeric input device indices have moved around between boots and runtime contexts.
The project now prefers microphone selection by device name substring.
The preferred microphone name is `PDP Audio Device`.
This was added because the webcam mic and other ALSA devices created confusion.
The PDP mic should be treated as the intended room mic.
The webcam mic should not be intentionally selected.

## Recent Microphone Findings

The ALSA capture list has shown both a webcam mic and the PDP device.
The PortAudio table has not always matched expectations cleanly.
Some devices advertise confusing or misleading channel metadata.
Some devices fail to open even when their metadata looks plausible.
Actual stream-open validation was added to improve selection.
The microphone logs now show both the chosen index and the chosen device name.
When healthy, logs should say `Using preferred microphone device index=1 name=PDP Audio Device: USB Audio (hw:4,0)` or similar.

## Recent Wake Word Findings

Wake-word scores near zero while idle are normal.
Wake-word scores jumping near the threshold indicate actual activation potential.
The wake-word detector has recently shown scores around `0.567`, `0.930`, `0.959`, and `0.995` on successful triggers.
If the user says `hey jarvis` and nothing happens, first check whether the process is in standby or already inside realtime mode.
If the process is already inside realtime mode, the wake word is irrelevant until the session exits.

## Recent Realtime Findings

One recurring issue has been fallback transcription failures against `https://api.openai.com/v1/audio/transcriptions` returning 404.
That means the fallback path has not been fully trustworthy.
When fallback transcription returns no text, the session used to keep generating empty responses.
An empty-turn cancellation path has been added to reduce that loop behavior.
This area is still one of the biggest practical risk zones in the app.

## Biggest Struggles So Far

Struggle one: wake-word reliability.
Struggle two: sample-rate mismatches across Pi audio devices.
Struggle three: ALSA and JACK noise masking real errors.
Struggle four: microphone device reordering and wrong device selection.
Struggle five: realtime sessions hearing their own output.
Struggle six: stop phrase false positives and false negatives.
Struggle seven: local command routing versus GPT freeform responses.
Struggle eight: keeping systemd behavior stable while live debugging.
Struggle nine: LedFx and WLED needing different routing logic even though they both control lights.
Struggle ten: preserving context across many AI-assisted sessions.

## Commands Humans Should Know

Start the app manually with `cd /home/kaipi/pispace/start && ./venv/bin/python main.py`.
Restart the service with `cd /home/kaipi/pispace/start && sudo systemctl restart pispace.service`.
View service status with `sudo systemctl status pispace.service --no-pager -l`.
Follow logs with `sudo journalctl -u pispace.service -f`.
Read recent logs with `sudo journalctl -u pispace.service -n 120 --no-pager -l`.
Check the LedFx API with `curl -s http://127.0.0.1:8888/api/virtuals`.
Check LedFx scenes with `curl -s http://127.0.0.1:8888/api/scenes`.
Check LedFx schema with `curl -s http://127.0.0.1:8888/api/schema`.
Check ALSA capture devices with `arecord -l`.
Check listening ports with `ss -ltnp`.
Find project files with `find . -maxdepth 3 | sort` from the repo root.

## Commands AIs Should Know

Prefer reading `main.py`, `services/voice_assistant.py`, `shared/realtime.py`, `devices/microphone.py`, and `config/settings.py` before changing behavior.
Use journal logs before guessing about runtime state.
When the user says Jarvis is not listening, inspect whether the service is in standby or in a live session.
When the user says they cannot hear Jarvis, inspect both `devices/speaker.py` and the realtime output path.
When the user says LedFx is not working, inspect whether LedFx is actually running and reachable on port 8888.
When the user says the wrong mic is being used, inspect `MIC_DEVICE_NAME`, `MIC_DEVICE_INDEX`, `arecord -l`, and the `Microphone ready` log line.
When the user says the stop phrase is unreliable, inspect `shared/realtime.py` stop alias logic and fallback transcription behavior.
When the user says the app keeps restarting, inspect startup logs for audio-device failures first.

## Helpful Voice Phrases The User Has Wanted

`hey jarvis`
`bye jarvis`
`turn off the lights`
`turn on the lights`
`set the lights to blue`
`set the lights to warm white`
`dim the lights`
`set the lights to 20 percent`
`wled effect breathe`
`lights preset 1`
`start ledfx`
`stop ledfx`
`ledfx effect fade`
`lights magnitude`

## Current Important Environment Variables

`WLED_URL`
`WLED_PRESET_ALIASES`
`LEDFX_URL`
`LEDFX_VIRTUAL_ID`
`LEDFX_DEFAULT_SCENE`
`LEDFX_DEFAULT_EFFECT`
`ALARM_TIME`
`ALARM_TEXT`
`ALARM_REPEAT_COUNT`
`ALARM_REPEAT_PAUSE`
`MORNING_ROUTINE_ENABLED`
`MORNING_ALARM_TEXT`
`MORNING_PROMPT_TEXT`
`MORNING_CHECKIN_INSTRUCTIONS`
`OPENAI_API_KEY`
`OPENAI_TTS_VOICE`
`OPENAI_REALTIME_VOICE`
`OPENAI_REALTIME_MODEL`
`WAKE_WORD`
`OPENWAKEWORD_MODEL`
`OPENWAKEWORD_THRESHOLD`
`OPENWAKEWORD_VAD_THRESHOLD`
`OPENWAKEWORD_DEBOUNCE_TIME`
`OPENWAKEWORD_LOG_EVERY_FRAMES`
`OPENWAKEWORD_NOISE_SUPPRESSION`
`OPENWAKEWORD_INFERENCE_FRAMEWORK`
`WAKE_WORD_CALIBRATION_DELAY`
`REALTIME_VAD_THRESHOLD`
`REALTIME_MIC_LOG_EVERY_CHUNKS`
`CONVERSATION_STOP_PHRASE`
`MIC_DEVICE_NAME`
`MIC_DEVICE_INDEX`
`SPEAKER_DEVICE_INDEX`
`STARTUP_TEXT`

## Security And Secret Handling

Do not copy live API keys into docs or logs.
Do not commit real secrets.
Assume `.env` can contain secrets and should be treated carefully.
Use `.env.example` for shared documentation.
If generating future context files, redact keys.

## Known Good Operational Signals

Signal one: systemd service is `active (running)`.
Signal two: logs show `Microphone ready for local wake word detection`.
Signal three: logs show `Wake-word detector primed`.
Signal four: logs show periodic `Wake-word score` lines.
Signal five: when `hey jarvis` is spoken, logs show `Wake word detected by openWakeWord!`.
Signal six: when wake word fires, logs show `Wake word detected! Lights → blue.`.
Signal seven: realtime session logs show `Session created` and `Session configured`.
Signal eight: after conversation exit, logs return to standby scores.

## Known Bad Operational Signals

Bad signal one: `OSError: [Errno -9998] Invalid number of channels` during startup.
Bad signal two: no wake-word score logs after startup.
Bad signal three: realtime mic logs appear forever and wake-word scores never return.
Bad signal four: repeated `Fallback transcription returned no text.` followed by repeated `GPT is responding` without real user input.
Bad signal five: LedFx connection refusals because port 8888 is not listening.
Bad signal six: the webcam mic being selected instead of the PDP device.

## AI Editing Guidance

Do not assume numeric audio device indices are stable.
Prefer pinning audio by device name when possible.
Do not remove log lines that reveal runtime state transitions unless they are clearly redundant.
Do not change both WLED and LedFx routing rules casually without preserving the user’s mental model.
Do not collapse direct WLED color control into LedFx unless the user explicitly wants that.
Do not make the assistant verbose in normal operation.
Do not create a new architecture layer just to look cleaner.
Do not forget that startup TTS, alarm TTS, and realtime audio are separate paths.
Do not forget that the user values practical commands over perfect theory.

## Human Collaboration Guidance

If the user reports audio issues, ask whether the problem is startup speech, realtime speech, wake-word listening, or all three.
If the user reports light issues, ask whether the problem is static lights, WLED effects, LedFx effects, or session indicator lights.
If the user reports wake-word issues, ask whether the process is actually idle or already inside a live session.
If the user reports LedFx issues, ask whether LedFx itself is running.
If the user reports microphone issues, inspect service logs before changing config.

## Commands To Check State Quickly

`sudo systemctl status pispace.service --no-pager -l`
`sudo journalctl -u pispace.service -n 120 --no-pager -l`
`sudo journalctl -u pispace.service -f`
`curl -s http://127.0.0.1:8888/api/virtuals`
`curl -s http://127.0.0.1:8888/api/scenes`
`curl -s http://127.0.0.1:8888/api/schema`
`arecord -l`
`ss -ltnp | grep ':8888'`
`./venv/bin/python -c "import pyaudio; pa=pyaudio.PyAudio(); print(pa.get_device_count())"`

## Known Working Mental Model

Idle mode means wake-word standby is active.
Blue lights after `hey jarvis` mean the wake word worked and a session is being opened or is listening.
Green lights mean GPT is responding.
No wake-word response while realtime mic logs are active usually means the assistant is already in-session.
The user is using this in a real room and watches the lights as a primary state indicator.

## Quick Facts Appendix

Context note 001: The repo root for runtime work is `/home/kaipi/pispace/start`.
Context note 002: The assistant’s intended name is Jarvis.
Context note 003: The wake phrase is `hey jarvis`.
Context note 004: The stop phrase is `bye jarvis`.
Context note 005: The user wants a natural room assistant, not a command shell.
Context note 006: The user wants both WLED and LedFx connected.
Context note 007: Static colors belong to WLED.
Context note 008: Music-reactive effects belong to LedFx.
Context note 009: Startup speech uses OpenAI standard TTS.
Context note 010: Live chat uses OpenAI Realtime.
Context note 011: Wake-word detection uses openWakeWord.
Context note 012: The wake-word model is `hey_jarvis`.
Context note 013: The project is deployed with systemd.
Context note 014: `run_pispace.sh` is the launcher script.
Context note 015: `install_service.sh` is the helper for service install and restart.
Context note 016: `logs/pispace.log` captures file logs.
Context note 017: `journalctl -u pispace.service` is the fastest runtime truth source.
Context note 018: The user has struggled with microphone device selection.
Context note 019: The user has struggled with wake-word reliability.
Context note 020: The user has struggled with stop-phrase reliability.
Context note 021: The user has struggled with hearing Jarvis on the right output.
Context note 022: The user has struggled with service restarts caused by audio devices.
Context note 023: The user has struggled with LedFx commands not being recognized.
Context note 024: The user has struggled with realtime sessions not exiting cleanly.
Context note 025: The user has struggled with sessions staying open too long.
Context note 026: The user watches the lights to know system state.
Context note 027: Blue is listening.
Context note 028: Green is responding.
Context note 029: Yellow flash confirms session exit.
Context note 030: Red is used for alarm and morning emphasis.
Context note 031: Warm white is used for gentle room lighting.
Context note 032: The morning routine is enabled by config.
Context note 033: Morning mode should include a WEB verse.
Context note 034: The user explicitly wanted WEB instead of KJV.
Context note 035: The morning routine should be supportive, concise, and practical.
Context note 036: LedFx runs separately from PiSpace.
Context note 037: LedFx defaults to local port 8888.
Context note 038: LedFx uses JSON over HTTP.
Context note 039: WLED uses JSON over HTTP.
Context note 040: WLED and LedFx are not the same thing.
Context note 041: The user clarified they meant LedFx, not WLED FX.
Context note 042: The Pi uses a Python virtualenv under `venv`.
Context note 043: Python version is 3.13 in current setup.
Context note 044: `requirements.txt` includes `python-dotenv`.
Context note 045: `requirements.txt` includes `requests`.
Context note 046: `requirements.txt` includes `websockets`.
Context note 047: `requirements.txt` includes `PyAudio`.
Context note 048: `requirements.txt` includes `openwakeword`.
Context note 049: The code suppresses ALSA and JACK noise on startup.
Context note 050: Removing that suppression would make logs much noisier.
Context note 051: The user wants future AIs to inherit practical project context instead of restarting discovery from zero.
Context note 052: This file exists because the project has already accumulated many interacting fixes.
Context note 053: The main runtime entrypoint is `main.py`.
Context note 054: The assistant should usually start by speaking a startup confirmation.
Context note 055: Startup confirmation uses the one-shot TTS path, not the realtime path.
Context note 056: The alarm service runs in a daemon thread.
Context note 057: The voice assistant loop is expected to own the main thread.
Context note 058: Realtime sessions should only begin after wake-word detection or morning check-in flow.
Context note 059: Wake-word detection should be local and fast.
Context note 060: The user values visible light feedback during session transitions.
Context note 061: If the lights do not turn blue on wake word, inspect standby state first.
Context note 062: If the lights turn blue but there is no audio session, inspect realtime session setup.
Context note 063: If the lights stay green too long, inspect whether GPT output completion is finishing cleanly.
Context note 064: The user has reported that saying `hey jarvis` sometimes seemed broken when the app was actually already in-session.
Context note 065: Distinguishing idle mode from active session mode is operationally important.
Context note 066: A useful debugging question is whether wake-word score logs are appearing.
Context note 067: Another useful debugging question is whether realtime mic-level logs are appearing.
Context note 068: If realtime mic-level logs are active, wake-word standby is normally inactive.
Context note 069: The standby microphone stream should be released before realtime streaming starts.
Context note 070: Releasing the standby stream avoids fighting over the same input device.
Context note 071: The project moved toward name-based microphone pinning because numeric indices were unstable.
Context note 072: `MIC_DEVICE_NAME` is a safety feature, not a cosmetic setting.
Context note 073: Preferred microphone matching uses substring logic.
Context note 074: The intended microphone has recently been the PDP USB audio device.
Context note 075: The webcam microphone has been an unwanted distraction during troubleshooting.
Context note 076: Some audio devices advertise capabilities that do not survive real stream-open validation.
Context note 077: Opening the stream is more trustworthy than trusting static device metadata.
Context note 078: `Invalid number of channels` during startup points to wrong-device or unsupported-device selection.
Context note 079: Audio debugging on the Pi is partly about filtering signal from ALSA noise.
Context note 080: The current design already includes work to reduce ALSA/JACK spam.
Context note 081: The user wants the assistant to feel responsive, not academically correct but sluggish.
Context note 082: The wake-word detector should not retrigger instantly when a session ends.
Context note 083: Cooldown after session exit is intentional.
Context note 084: `suppress_for(seconds)` in the microphone logic is part of that cooldown behavior.
Context note 085: The user also wants the system to survive boots and detached execution.
Context note 086: `pispace.service` is therefore part of the supported runtime path, not a convenience extra.
Context note 087: The helper install script matters because service setup should be reproducible.
Context note 088: When changing startup behavior, consider both manual runs and systemd runs.
Context note 089: Environment differences between interactive shell and systemd can affect audio behavior.
Context note 090: When debugging service behavior, journal logs are more reliable than assumptions.
Context note 091: WLED static color control should remain straightforward.
Context note 092: Commands like `set the lights to blue` should not depend on LedFx.
Context note 093: LedFx is intended for explicit audio-reactive or LedFx-specific requests.
Context note 094: This separation was chosen to preserve a simple user mental model.
Context note 095: The user explicitly wanted both backends connected, not one replacing the other.
Context note 096: Voice-command routing therefore matters.
Context note 097: Misrouting a static command into LedFx can feel like a regression.
Context note 098: Misrouting a reactive command into WLED can also feel like a regression.
Context note 099: `lights magnitude` was a special user-specific phrase that needed direct handling.
Context note 100: A misspelling variant like `lights magintude` also mattered in practice.
Context note 101: User phrases should be treated pragmatically if they occur repeatedly.
Context note 102: The assistant prompt should preserve Jarvis identity.
Context note 103: If asked its name, the assistant should answer Jarvis.
Context note 104: The user wants a room AI identity, not a generic assistant tone.
Context note 105: Morning routine tone should be supportive without becoming overlong.
Context note 106: The morning routine includes scripture requirements.
Context note 107: The requested Bible translation is the World English Bible.
Context note 108: If exact WEB wording is not available in context, a clearly labeled paraphrase is acceptable.
Context note 109: The morning response should still be useful even when concise.
Context note 110: A practical suggestion after the verse is part of the desired morning behavior.
Context note 111: Morning routine logic should not break ordinary light control.
Context note 112: Morning sessions still need a reliable stop phrase.
Context note 113: The stop phrase history matters because earlier versions were less natural.
Context note 114: `chat stop` was an earlier stop phrase.
Context note 115: `goodbye` was another earlier stop phrase.
Context note 116: `bye jarvis` is the current stop phrase because it feels more natural to say.
Context note 117: Natural phrasing introduced fuzzy-matching complexity.
Context note 118: False positives in stop-phrase matching are a known risk.
Context note 119: False negatives in stop-phrase matching are also a known risk.
Context note 120: The current implementation uses alias-style fuzzy logic to balance that tradeoff.
Context note 121: The realtime layer has been a recurring source of subtle bugs.
Context note 122: Self-listening was one major issue.
Context note 123: The app now pauses mic forwarding while GPT is speaking to reduce feedback loops.
Context note 124: Empty-turn response generation was another major issue.
Context note 125: The app now cancels auto-response behavior when a turn produces no usable transcript.
Context note 126: That guard was added because empty conversations could keep the app trapped in-session.
Context note 127: The user experienced that trapped-session behavior as `hey jarvis` no longer working.
Context note 128: That symptom was misleading unless runtime state was inspected.
Context note 129: Realtime fallback transcription has not always been trustworthy.
Context note 130: A recorded 404 against the transcription endpoint is part of recent debugging history.
Context note 131: Realtime robustness should be improved carefully rather than by adding blind retries everywhere.
Context note 132: Local command interception is important because some commands should execute immediately.
Context note 133: Light commands are often better handled locally than sent through GPT.
Context note 134: After a local command executes, GPT response generation may need cancellation.
Context note 135: Otherwise the user can get confusing extra speech about a command that already ran.
Context note 136: The app should feel like an assistant taking action, not narrating every obvious step.
Context note 137: Concise acknowledgements are preferable for local actions.
Context note 138: Startup speech should confirm availability without becoming chatty.
Context note 139: Alarm speech should be audible and clear.
Context note 140: Alarm behavior can involve red lights.
Context note 141: Session exit behavior can involve a yellow flash.
Context note 142: Listening behavior is signaled with blue light.
Context note 143: Response behavior is signaled with green light.
Context note 144: These color conventions are part of the user experience.
Context note 145: Future changes should preserve or deliberately replace these cues.
Context note 146: Silent state changes are harder for the user to interpret across the room.
Context note 147: Logs should therefore expose state transitions clearly.
Context note 148: File logging is valuable because debugging often happens after the fact.
Context note 149: The project is not meant to be a toy script that is rerun manually each time.
Context note 150: Persistent operation matters.
Context note 151: The workspace root in this session is `/home/kaipi/pispace`.
Context note 152: The app root for active runtime work is `/home/kaipi/pispace/start`.
Context note 153: The user asked for a large context file so any later AI can quickly orient itself.
Context note 154: This document should reduce repeated rediscovery of device, routing, and command assumptions.
Context note 155: The project directory contains cached audio artifacts under `assets/sounds`.
Context note 156: Generated MP3 playback is part of normal one-shot response flow.
Context note 157: If one-shot speech is inaudible but realtime speech works, inspect separate output paths.
Context note 158: If realtime speech is inaudible but startup speech works, inspect the realtime output path separately.
Context note 159: The user previously reported not hearing Jarvis at all.
Context note 160: That issue was not fully resolved in the final turn before this documentation update.
Context note 161: The user also reported lights not turning blue on wake word.
Context note 162: That issue overlapped with the trapped-session debugging branch.
Context note 163: Documentation work interrupted deeper speaker-path debugging.
Context note 164: Future agents should treat speaker-path verification as still relevant if the user returns to it.
Context note 165: When debugging audio output, do not assume playback device settings are honored identically by all code paths.
Context note 166: The speaker module and realtime audio stream may use different mechanisms.
Context note 167: Minimal, targeted fixes are preferred over sweeping audio rewrites.
Context note 168: The project already has enough complexity.
Context note 169: `requirements.txt` is the right place to verify expected Python dependencies.
Context note 170: Installing new libraries should be justified by real need.
Context note 171: The current stack already covers dotenv, HTTP requests, websockets, PyAudio, and openWakeWord.
Context note 172: `requests` is used for WLED and LedFx HTTP APIs.
Context note 173: `websockets` is used for OpenAI Realtime.
Context note 174: `PyAudio` is central to microphone and output streaming.
Context note 175: `openwakeword` provides the local wake-word engine.
Context note 176: The codebase favors pragmatic modules over heavy abstraction.
Context note 177: `services/voice_assistant.py` is the orchestration center for user-facing behavior.
Context note 178: `shared/realtime.py` is the conversation-engine center for streaming behavior.
Context note 179: `devices/microphone.py` is the idle-listening center for wake-word behavior.
Context note 180: These three files are the main places to inspect for listening and speaking issues.
Context note 181: `devices/lights.py` is the main place to inspect for direct WLED behavior.
Context note 182: `services/ledfx_controller.py` is the main place to inspect for LedFx behavior.
Context note 183: `config/settings.py` is the main place to inspect for environment-backed configuration.
Context note 184: `main.py` is the main place to inspect for startup orchestration and object wiring.
Context note 185: `shared/tts.py` is the one-shot speech entrypoint.
Context note 186: `devices/speaker.py` is the one-shot playback implementation.
Context note 187: `services/alarm_service.py` is the daily scheduling entrypoint.
Context note 188: The logger module is important because runtime behavior is often inferred from logs.
Context note 189: If logs are too sparse, debugging time increases sharply.
Context note 190: If logs are too noisy, important transitions disappear into the noise.
Context note 191: The current logging balance exists because of repeated troubleshooting on real hardware.
Context note 192: The user values practical fixes over a polished theoretical architecture.
Context note 193: Code should therefore solve root problems without excessive framework buildup.
Context note 194: Avoid rewriting stable parts of the stack without a concrete reason.
Context note 195: Avoid reverting working user-facing behavior just to simplify code.
Context note 196: Light-command language has expanded over time.
Context note 197: Static commands include on, off, color names, dimming, and percentages.
Context note 198: WLED-native commands can also include effects and presets.
Context note 199: LedFx-targeted commands include scenes, effects, and music-reactive phrasing.
Context note 200: Direct phrase matching sometimes matters more than perfect NLP.
Context note 201: The user wanted the assistant to understand the room context, not just literal canned prompts.
Context note 202: Still, deterministic local command handling is often better than open-ended model interpretation.
Context note 203: The best routing split is usually deterministic for lights and generative for conversation.
Context note 204: This design keeps commands reliable while preserving natural chat.
Context note 205: Future agents should preserve that split unless the user explicitly wants change.
Context note 206: Systemd restart loops can hide the first true startup error if logs are not checked carefully.
Context note 207: Inspect earliest failing logs when audio setup crashes at boot.
Context note 208: Device setup problems are more likely than scheduler problems during boot.
Context note 209: Port 8888 must be listening for LedFx API calls to succeed.
Context note 210: `ss -ltnp` is a good fast check for that.
Context note 211: `curl` against LedFx endpoints is a good way to test service health directly.
Context note 212: If LedFx returns no scenes, scene activation commands should be expected to fail.
Context note 213: If effect resolution fails, inspect the schema endpoint for real effect IDs.
Context note 214: The default LedFx fallback eventually lands on `fade` if better options are absent.
Context note 215: That fallback exists to keep `start ledfx` useful even with partial config.
Context note 216: WLED preset aliases are environment-configurable.
Context note 217: Alias support exists because numeric preset IDs are not user-friendly in voice commands.
Context note 218: User-facing speech commands should prioritize natural phrasing over internal IDs.
Context note 219: Natural phrasing is still allowed to map to exact IDs internally.
Context note 220: The user has asked for exact percentage brightness controls.
Context note 221: That requirement is already represented in the codebase.
Context note 222: Commands like `set the lights to 20 percent` should work through WLED.
Context note 223: Commands like `warm white` should also work as direct light states.
Context note 224: Voice-control regressions tend to be noticed immediately in real use.
Context note 225: Test spoken-command branches carefully after changes.
Context note 226: The user expects the assistant to behave like a room device, not like a terminal session.
Context note 227: That expectation makes state indication and low-friction commands especially important.
Context note 228: The user has already invested time in tuning this toward real-room behavior.
Context note 229: This document should help future collaborators avoid undoing that tuning.
Context note 230: The morning check-in flow is event-driven from the alarm path.
Context note 231: A threading event is used to signal morning interaction intent.
Context note 232: This keeps alarm timing separate from main voice-loop control.
Context note 233: Concurrency here is intentionally minimal.
Context note 234: Extra concurrency layers are probably unnecessary unless a real bug demands them.
Context note 235: Simple threads and events are consistent with the rest of the project.
Context note 236: The settings object is frozen to discourage surprise runtime mutation.
Context note 237: If dynamic config changes are needed later, they should be added deliberately rather than by mutating settings ad hoc.
Context note 238: The `.env.example` file is the safe shareable config reference.
Context note 239: The real `.env` file may contain secrets and device-specific settings.
Context note 240: Avoid copying live `.env` contents into permanent docs.
Context note 241: Redaction is part of good maintenance here.
Context note 242: API keys should not appear in logs.
Context note 243: If a future AI generates more docs, it should preserve that secret-handling rule.
Context note 244: The user specifically asked for `every bit of context` in spirit, not literal secret dumping.
Context note 245: Useful context means goals, struggles, commands, structure, and recent technical decisions.
Context note 246: The app is expected to run on Linux.
Context note 247: The current user environment reported by the tooling is Linux.
Context note 248: Shell commands in this document assume Linux paths and tools.
Context note 249: `arecord -l` is a practical command because ALSA device naming has been important.
Context note 250: `journalctl` is practical because systemd is the normal deployment mode.
Context note 251: Manual runs with `./venv/bin/python main.py` are still useful for direct debugging.
Context note 252: Manual runs can expose errors before systemd restarts obscure them.
Context note 253: When a human says `it keeps restarting`, suspect service restart behavior masking a startup exception.
Context note 254: When a human says `it is not listening`, suspect either wake-word failure or already-in-session state.
Context note 255: When a human says `I can't hear Jarvis`, separate one-shot TTS from realtime output in diagnosis.
Context note 256: When a human says `lights do not turn blue`, inspect wake-word trigger path and session-state logic.
Context note 257: These symptom-to-subsystem mappings are more useful than broad speculation.
Context note 258: The project has accumulated enough history that focused debugging saves time.
Context note 259: Large refactors are risky because multiple behaviors are tightly coupled through user expectations.
Context note 260: The user has made repeated refinements based on lived experience with the device.
Context note 261: Preserve those refinements unless they clearly cause current problems.
Context note 262: The assistant should not require a keyboard during normal room use.
Context note 263: Wake word, spoken stop phrase, and lights are part of the hands-free experience.
Context note 264: Audio-reactive lighting is part of the intended ambiance, not a side experiment.
Context note 265: Morning support is part of the intended emotional value of the project.
Context note 266: This makes correctness partly behavioral, not just technical.
Context note 267: A technically functioning but emotionally off-tone morning routine would still miss the goal.
Context note 268: The user has asked for supportive language, brevity, and scripture.
Context note 269: That combination should guide future prompt edits.
Context note 270: The user also wants the assistant to remain effective for direct device control.
Context note 271: Chat quality should not weaken command reliability.
Context note 272: Conversely, rigid command handling should not eliminate natural conversation.
Context note 273: The current architecture tries to balance those modes.
Context note 274: Future changes should recognize that balance as intentional.
Context note 275: The assistant should be able to re-enter standby after a session without getting stuck.
Context note 276: That return-to-standby behavior is essential for daily usability.
Context note 277: If standby does not return, the app can appear dead to the user even if technically running.
Context note 278: The empty-turn guard in realtime was meant to protect that usability requirement.
Context note 279: Watch for regressions that reintroduce self-sustaining empty conversations.
Context note 280: Watch for regressions that remove wake-word cooldown and cause immediate retriggers.
Context note 281: Watch for regressions that break blue or green session-state lights.
Context note 282: Watch for regressions that push all light handling through GPT instead of local logic.
Context note 283: Watch for regressions that ignore the preferred microphone setting.
Context note 284: Watch for regressions that hardcode fragile device indices.
Context note 285: Watch for regressions that remove helpful log lines during transitions.
Context note 286: The project is operational software, not just source code.
Context note 287: Runtime observability therefore matters.
Context note 288: Device-specific resilience therefore matters.
Context note 289: Human-centered voice behavior therefore matters.
Context note 290: This context file is part of the operational tooling now.
Context note 291: A future AI should read this file before large behavioral edits.
Context note 292: A future human can use this file to understand past pain points quickly.
Context note 293: The most valuable sections are likely runtime flow, struggles, commands, and quick facts.
Context note 294: The file is intentionally repetitive in places because handoff documents benefit from redundancy.
Context note 295: Repetition is acceptable here if it prevents future confusion.
Context note 296: The user explicitly asked for a lot of context rather than a short summary.
Context note 297: Exactness about file roles reduces wasted time in later sessions.
Context note 298: Exactness about symptoms and prior failures reduces repeated bad fixes.
Context note 299: Exactness about commands helps both humans and AIs act quickly.
Context note 300: Exactness about goals keeps the project aligned with actual user intent.
Context note 301: The user wants the system to feel stable and personal.
Context note 302: The name Jarvis is part of that identity.
Context note 303: The wake word and stop phrase are also part of that identity.
Context note 304: Light responses reinforce that identity in the room.
Context note 305: Morning routine behavior reinforces that identity emotionally.
Context note 306: Dual WLED and LedFx support reinforces that identity visually.
Context note 307: Reliable microphone selection reinforces that identity operationally.
Context note 308: Smooth session transitions reinforce that identity experientially.
Context note 309: The project is more than a list of features because the features interact.
Context note 310: This interaction is why preserving history matters.
Context note 311: The repo contains `mic_monitor.py`, which may be useful for focused microphone diagnostics.
Context note 312: Diagnostic helpers should be preferred over guesswork when isolating audio issues.
Context note 313: If the user asks for a review, prioritize real regressions and missing tests over style commentary.
Context note 314: If the user asks for a fix, implement the fix rather than only describing it.
Context note 315: Practical execution has been the norm in this project.
Context note 316: The virtualenv path under this repo is part of the documented runtime context.
Context note 317: Package installation or upgrades should stay consistent with that environment.
Context note 318: Test commands should usually run from `/home/kaipi/pispace/start`.
Context note 319: Service commands may require `sudo` because systemd service management is privileged.
Context note 320: Local HTTP checks against WLED or LedFx are low-cost and high-value diagnostics.
Context note 321: Always verify the target service is actually reachable before changing code for connectivity complaints.
Context note 322: This is especially true for LedFx complaints.
Context note 323: It is also true for WLED complaints if the device is offline or moved.
Context note 324: Avoid assuming network issues are code issues.
Context note 325: Avoid assuming code issues are network issues.
Context note 326: The fastest path is usually to identify which subsystem owns the symptom.
Context note 327: The subsystem map in this file should help with that.
Context note 328: `main.py` owns startup wiring.
Context note 329: `voice_assistant.py` owns wake-word-to-session orchestration.
Context note 330: `realtime.py` owns live conversation streaming and stop behavior.
Context note 331: `microphone.py` owns local standby listening.
Context note 332: `lights.py` owns direct WLED control.
Context note 333: `ledfx_controller.py` owns LedFx control.
Context note 334: `speaker.py` and `tts.py` own one-shot local speech playback.
Context note 335: `alarm_service.py` owns scheduled morning triggers.
Context note 336: `settings.py` owns environment-backed runtime parameters.
Context note 337: These boundaries are simple but useful.
Context note 338: Changes that cross these boundaries should be made carefully.
Context note 339: Shared assumptions about light colors and session states should stay synchronized across modules.
Context note 340: Shared assumptions about stop phrase should stay synchronized across prompt and detection logic.
Context note 341: Shared assumptions about microphone selection should stay synchronized across standby and realtime setup.
Context note 342: That synchronization has caused bugs before.
Context note 343: The project improved when validated microphone choice was reused in more than one path.
Context note 344: Reusing validated device context is preferable to re-deriving it inconsistently.
Context note 345: Future audio work should preserve that lesson.
Context note 346: Future context updates should preserve the biggest struggles, not just the final architecture.
Context note 347: The biggest struggles tell future agents where hidden complexity lives.
Context note 348: Hidden complexity in this project is concentrated around audio, realtime state, and light routing.
Context note 349: The user’s priorities can be summarized as reliability, natural use, supportive morning flow, and good room-light control.
Context note 350: This file was intentionally expanded to be long enough for strong handoff value.
Context note 351: Exact 1000-line length was a user requirement.
Context note 352: Reaching that length without filler required preserving practical operational notes.
Context note 353: This appendix intentionally serves as a dense handoff memory bank.
Context note 354: Future maintainers should feel free to update it when major behavior changes occur.
Context note 355: Any future update should keep the document practical, specific, and aligned with real observed behavior.
Context note 356: Later maintainers should prefer adding concrete notes over vague architectural language.
Context note 357: Concrete commands, symptoms, and file ownership details are the most useful forms of context.
Context note 358: This project benefits from institutional memory because hardware and runtime state can mislead new debuggers.
Context note 359: Context should therefore be treated as part of system reliability.
Context note 360: The user asked for both AI and human readability, so the document mixes explanation and operational bullets.
Context note 361: This appendix can be extended again in the future if the project changes substantially.
Context note 362: The document should stay grounded in observed behavior, not imagined future complexity.
Context note 363: If a future AI updates wake-word logic, it should record what changed and why.
Context note 364: If a future AI updates stop-phrase logic, it should record examples of false positives or false negatives.
Context note 365: If a future AI updates speaker routing, it should document which audio path was affected.
Context note 366: If a future AI updates LedFx mappings, it should document user-facing phrases that changed.
Context note 367: If a future AI updates WLED preset logic, it should document any new aliases.
Context note 368: If a future AI updates morning routine prompts, it should preserve the supportive concise tone requirement.
Context note 369: If a future AI updates service behavior, it should preserve a fast way to verify state through logs.
Context note 370: If a future AI changes file structure, it should update the structure snapshot in this document.
Context note 371: Documentation drift is less harmful than code drift, but still worth correcting.
Context note 372: The best time to update this file is immediately after meaningful behavior changes.
Context note 373: The worst time to reconstruct context is after several sessions of forgotten fixes.
Context note 374: That reconstruction cost is exactly what this document is meant to avoid.
Context note 375: The project now has a dedicated long-form handoff file because repeated context loss was expensive.
Context note 376: Any future AI entering this repo should start here and then read the core runtime files.
Context note 377: The most important runtime files remain `main.py`, `config/settings.py`, `devices/microphone.py`, `services/voice_assistant.py`, and `shared/realtime.py`.
Context note 378: Light-specific debugging should also include `devices/lights.py` and `services/ledfx_controller.py`.
Context note 379: One-shot speech debugging should include `shared/tts.py` and `devices/speaker.py`.
Context note 380: Alarm and morning flow debugging should include `services/alarm_service.py`.
Context note 381: The user values momentum during debugging, so targeted action is preferred over long theoretical detours.
Context note 382: This document should help maintain that momentum.
Context note 383: Realtime code can create failures that appear to be wake-word failures.
Context note 384: Audio-device failures can create failures that appear to be general startup instability.
Context note 385: LedFx availability failures can create failures that appear to be broken voice parsing.
Context note 386: WLED routing mistakes can create failures that appear to be wrong color commands.
Context note 387: Proper subsystem isolation remains the fastest way to debug PiSpace.
Context note 388: The user’s goals and pain points should remain visible in every serious maintenance session.
Context note 389: This file is now the canonical summary of those goals and pain points.
Context note 390: The tone of the codebase should stay pragmatic.
Context note 391: The tone of the assistant should stay concise and useful.
Context note 392: The morning assistant tone should stay supportive and calm.
Context note 393: The control assistant tone should stay direct and low-friction.
Context note 394: This distinction is subtle but important to user experience.
Context note 395: The project should keep evolving based on real use rather than abstract feature wishlists.
Context note 396: Future maintainers should respect the difference between a neat code idea and a proven room-use improvement.
Context note 397: Observed user behavior is a better guide than speculative design purity.
Context note 398: The user’s repeated focus on reliability, correct mic selection, and visible light feedback confirms that.
Context note 399: This context file ends as a deliberate operational memory record, not just a README.
Context note 400: Treat it as living documentation for a real assistant system.
Context note 401: The final requirement for this update was to make the handoff file exactly 1000 lines long.
Context note 402: This note block was sized to satisfy that requirement precisely.
Context note 403: The resulting document is intentionally dense so later sessions can resume with minimal rediscovery.
Context note 404: The highest-value future use of this file is faster, safer debugging.
Context note 405: The second-highest-value future use of this file is preserving user intent across AI handoffs.