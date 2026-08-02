# PiSpace Commands Reference
# ============================================================
# Every useful command for operating, debugging, and maintaining
# the PiSpace voice assistant and LedFx on this Raspberry Pi.
# ============================================================


# ── SERVICE MANAGEMENT ──────────────────────────────────────

# --- PiSpace (Jarvis voice assistant) ---
sudo systemctl start pispace.service
sudo systemctl stop pispace.service
sudo systemctl restart pispace.service
sudo systemctl status pispace.service --no-pager -l
sudo systemctl enable pispace.service          # start on boot
sudo systemctl disable pispace.service         # don't start on boot

# --- LedFx (audio-reactive lighting) ---
sudo systemctl start ledfx.service
sudo systemctl stop ledfx.service
sudo systemctl restart ledfx.service
sudo systemctl status ledfx.service --no-pager -l
sudo systemctl enable ledfx.service
sudo systemctl disable ledfx.service

# --- Restart both in correct order (LedFx first) ---
sudo systemctl restart ledfx.service && sleep 5 && sudo systemctl restart pispace.service

# --- Install/reinstall service files from repo ---
sudo cp /home/kaipi/pispace/start/ledfx.service /etc/systemd/system/
sudo cp /home/kaipi/pispace/start/pispace.service /etc/systemd/system/
sudo systemctl daemon-reload

# --- One-command install script ---
sudo /home/kaipi/pispace/start/install_service.sh
sudo /home/kaipi/pispace/start/install_service.sh --restart-only


# ── LOGS ────────────────────────────────────────────────────

# --- Follow pispace logs live ---
sudo journalctl -u pispace.service -f

# --- Last N lines of pispace logs ---
sudo journalctl -u pispace.service -n 50 --no-pager -l
sudo journalctl -u pispace.service -n 120 --no-pager -l

# --- Follow LedFx logs live ---
sudo journalctl -u ledfx.service -f

# --- Last N lines of LedFx logs ---
sudo journalctl -u ledfx.service -n 50 --no-pager -l

# --- Pispace file log ---
cat /home/kaipi/pispace/start/logs/pispace.log
tail -100 /home/kaipi/pispace/start/logs/pispace.log


# ── MANUAL RUN (for debugging) ─────────────────────────────

# --- Run pispace directly (stop service first) ---
sudo systemctl stop pispace.service
cd /home/kaipi/pispace/start && ./venv/bin/python main.py

# --- Run LedFx directly (stop service first) ---
sudo systemctl stop ledfx.service
cd /home/kaipi/LedFx && ./venv/bin/python3 ./venv/bin/ledfx --host 127.0.0.1 -p 8888 --no-tray --offline


# ── AUDIO DEVICE DEBUGGING ─────────────────────────────────

# --- List ALSA capture (input) devices ---
arecord -l

# --- List ALSA playback (output) devices ---
aplay -l

# --- List all PyAudio devices (pispace venv) ---
/home/kaipi/pispace/start/venv/bin/python -c "
import pyaudio
pa = pyaudio.PyAudio()
for i in range(pa.get_device_count()):
    d = pa.get_device_info_by_index(i)
    print(f'  idx={i} in={d[\"maxInputChannels\"]} out={d[\"maxOutputChannels\"]} rate={int(d[\"defaultSampleRate\"])} name={d[\"name\"]}')
pa.terminate()
"

# --- List all sounddevice devices (LedFx venv) ---
/home/kaipi/LedFx/venv/bin/python3 -c "import sounddevice; print(sounddevice.query_devices())"

# --- Record a short test clip from the PDP mic ---
arecord -D hw:4,0 -f S16_LE -r 16000 -c 1 -d 5 /tmp/test_pdp.wav

# --- Play a test clip ---
aplay /tmp/test_pdp.wav
mpg123 /home/kaipi/pispace/start/assets/sounds/response.mp3


# ── LEDFX API ──────────────────────────────────────────────

# --- Check LedFx is running ---
curl -s http://127.0.0.1:8888/api/info

# --- List audio devices LedFx sees ---
curl -s http://127.0.0.1:8888/api/audio/devices | python3 -m json.tool

# --- Switch LedFx audio input device (by index from above) ---
curl -s -X PUT http://127.0.0.1:8888/api/config \
  -H "Content-Type: application/json" \
  -d '{"audio": {"audio_device": 1}}'

# --- List virtuals ---
curl -s http://127.0.0.1:8888/api/virtuals | python3 -m json.tool

# --- List scenes ---
curl -s http://127.0.0.1:8888/api/scenes | python3 -m json.tool

# --- List available effects (schema) ---
curl -s http://127.0.0.1:8888/api/schema | python3 -c "
import json,sys
schema=json.load(sys.stdin)
for name in sorted(schema.get('effects',{})):
    print(f'  {name}')
"

# --- Get LedFx config ---
curl -s http://127.0.0.1:8888/api/config | python3 -m json.tool

# --- Activate a virtual ---
curl -s -X PUT http://127.0.0.1:8888/api/virtuals/wled-35269c \
  -H "Content-Type: application/json" \
  -d '{"active": true}'

# --- Deactivate a virtual ---
curl -s -X PUT http://127.0.0.1:8888/api/virtuals/wled-35269c \
  -H "Content-Type: application/json" \
  -d '{"active": false}'

# --- Set an effect on a virtual ---
curl -s -X PUT http://127.0.0.1:8888/api/virtuals/wled-35269c/effects \
  -H "Content-Type: application/json" \
  -d '{"type": "magnitude", "config": {"mirror": true, "frequency_range": "Bass"}}'

# --- LedFx web UI ---
# Open in browser: http://127.0.0.1:8888


# ── WLED API ───────────────────────────────────────────────

# --- Get current WLED state ---
curl -s http://wled.local/json/state | python3 -m json.tool

# --- Turn WLED on (warm white) ---
curl -s -X POST http://wled.local/json/state \
  -H "Content-Type: application/json" \
  -d '{"on": true, "bri": 180, "seg": [{"fx": 0, "col": [[255,147,41]]}]}'

# --- Turn WLED off ---
curl -s -X POST http://wled.local/json/state \
  -H "Content-Type: application/json" \
  -d '{"on": false}'

# --- Set WLED to solid blue ---
curl -s -X POST http://wled.local/json/state \
  -H "Content-Type: application/json" \
  -d '{"on": true, "bri": 255, "seg": [{"fx": 0, "col": [[0,0,255]]}]}'

# --- Set WLED brightness (1-255) ---
curl -s -X POST http://wled.local/json/state \
  -H "Content-Type: application/json" \
  -d '{"on": true, "bri": 128}'

# --- List WLED effects ---
curl -s http://wled.local/json/eff | python3 -m json.tool

# --- Set WLED effect (by index) ---
curl -s -X POST http://wled.local/json/state \
  -H "Content-Type: application/json" \
  -d '{"on": true, "seg": [{"fx": 2, "sx": 128, "ix": 128}]}'

# --- Activate WLED preset (by ID) ---
curl -s -X POST http://wled.local/json/state \
  -H "Content-Type: application/json" \
  -d '{"on": true, "ps": 1}'

# --- Get full WLED info ---
curl -s http://wled.local/json | python3 -m json.tool

# --- WLED web UI ---
# Open in browser: http://wled.local


# ── NETWORK ────────────────────────────────────────────────

# --- Check what's listening on key ports ---
ss -ltnp | grep -E ':8888|:80'

# --- Ping WLED ---
ping -c 3 wled.local

# --- Find WLED if DNS is unreliable ---
nmap -sn 192.168.1.0/24 2>/dev/null | grep -B2 -i wled
arp -a | grep -i wled


# ── PYTHON / VIRTUALENV ───────────────────────────────────

# --- Activate pispace venv ---
source /home/kaipi/pispace/start/venv/bin/activate

# --- Install pispace dependencies ---
cd /home/kaipi/pispace/start
./venv/bin/pip install -r requirements.txt

# --- Check Python version ---
/home/kaipi/pispace/start/venv/bin/python --version

# --- Activate LedFx venv ---
source /home/kaipi/LedFx/venv/bin/activate

# --- System packages needed on Raspberry Pi ---
sudo apt install mpg123 portaudio19-dev python3-pyaudio flac


# ── FILE LOCATIONS ─────────────────────────────────────────

# Project root:           /home/kaipi/pispace/start
# Runtime config:         /home/kaipi/pispace/start/.env
# Config template:        /home/kaipi/pispace/start/.env.example
# Python virtualenv:      /home/kaipi/pispace/start/venv
# Application log:        /home/kaipi/pispace/start/logs/pispace.log
# Cached TTS audio:       /home/kaipi/pispace/start/assets/sounds/response.mp3
# Alarm audio:            /home/kaipi/pispace/start/assets/sounds/alarm.mp3
# Reminders data:         /home/kaipi/pispace/start/data/reminders.json
# LedFx project:          /home/kaipi/LedFx
# LedFx config:           /home/kaipi/.ledfx/config.json
# LedFx virtualenv:       /home/kaipi/LedFx/venv
# Service file (pispace): /etc/systemd/system/pispace.service
# Service file (ledfx):   /etc/systemd/system/ledfx.service


# ── ENVIRONMENT VARIABLES (.env) ───────────────────────────
#
# WLED_URL                      WLED JSON state endpoint
# WLED_PRESET_ALIASES           Friendly names for preset IDs (relax:1,party:2)
# LEDFX_URL                     LedFx API base URL (http://127.0.0.1:8888)
# LEDFX_VIRTUAL_ID              Preferred LedFx virtual ID
# LEDFX_DEFAULT_SCENE           Default scene for "start ledfx"
# LEDFX_DEFAULT_EFFECT          Default effect for "start ledfx"
# ALARM_TIME                    Daily alarm time (HH:MM)
# ALARM_TEXT                    Alarm spoken text
# ALARM_REPEAT_COUNT            Times to repeat alarm sound
# ALARM_REPEAT_PAUSE            Seconds between repeats
# MORNING_ROUTINE_ENABLED       Enable morning check-in (true/false)
# MORNING_ALARM_TEXT            Morning alarm spoken text
# MORNING_PROMPT_TEXT           Morning greeting prompt
# MORNING_CHECKIN_INSTRUCTIONS  Morning session system prompt
# OPENAI_API_KEY                OpenAI API key (powers everything)
# OPENAI_TTS_VOICE              Voice for alarm/startup TTS
# OPENAI_REALTIME_VOICE         Voice for live conversation
# OPENAI_REALTIME_MODEL         Realtime model name
# WAKE_WORD                     Wake phrase (hey jarvis)
# OPENWAKEWORD_MODEL            Local wake-word model (hey_jarvis)
# OPENWAKEWORD_THRESHOLD        Wake-word score threshold
# OPENWAKEWORD_VAD_THRESHOLD    Voice activity threshold
# OPENWAKEWORD_DEBOUNCE_TIME    Seconds between triggers
# OPENWAKEWORD_LOG_EVERY_FRAMES Log interval for idle scores
# OPENWAKEWORD_NOISE_SUPPRESSION Built-in noise suppression
# OPENWAKEWORD_INFERENCE_FRAMEWORK Model backend (onnx)
# WAKE_WORD_CALIBRATION_DELAY   Settle time before listening
# REALTIME_VAD_THRESHOLD        Server-side VAD sensitivity
# REALTIME_MIC_LOG_EVERY_CHUNKS Mic level log interval
# CONVERSATION_STOP_PHRASE      Exit phrase (bye jarvis)
# MIC_DEVICE_NAME               Preferred mic name substring
# MIC_DEVICE_INDEX              Fallback mic device index
# SPEAKER_DEVICE_INDEX          Speaker device index
# STARTUP_TEXT                  Startup announcement text


# ── BOOT ORDER ─────────────────────────────────────────────
#
# LedFx MUST start before pispace so sounddevice can detect
# the PDP mic as an input device. pispace.service has:
#   After=ledfx.service
#   Wants=ledfx.service
#
# If both get out of sync, restart them in order:
#   sudo systemctl restart ledfx.service
#   sleep 5
#   sudo systemctl restart pispace.service


# ── VOICE COMMANDS (say to Jarvis) ─────────────────────────
#
# hey jarvis                    Wake up / start session
# bye jarvis                    End session / return to standby
#
# --- Static lights (WLED) ---
# turn on the lights            Warm white
# turn off the lights           Off
# set the lights to blue        Solid blue (or red, green, purple, etc.)
# set the lights to warm white  Warm amber tone
# dim the lights                Low brightness
# set the lights to 20 percent  Exact brightness
#
# --- WLED effects/presets ---
# wled effect breathe           WLED native effect
# lights preset 1               WLED preset by number
#
# --- LedFx (music-reactive) ---
# start ledfx                   Activate default LedFx effect
# stop ledfx                    Deactivate LedFx
# lights magnitude              Magnitude effect + mirror + bass
# ledfx effect fade             Specific LedFx effect


# ── QUICK HEALTH CHECK ─────────────────────────────────────
#
# Run these to verify everything is working:
#
#   sudo systemctl is-active ledfx.service
#   sudo systemctl is-active pispace.service
#   curl -s http://127.0.0.1:8888/api/audio/devices
#   curl -s http://wled.local/json/state | head -1
#   sudo journalctl -u pispace.service -n 5 --no-pager -l
