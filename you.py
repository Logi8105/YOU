import os
import re
import base64
import json
import sqlite3
import threading
import asyncio
import time
import websockets
import numpy as np
import simpleaudio as sa
import sounddevice as sd
from datetime import datetime
from dotenv import load_dotenv
from faster_whisper import WhisperModel
from groq import Groq
from TTS.api import TTS


# -------------------------------------------------------------
# LOAD ENV
# -------------------------------------------------------------
load_dotenv(".env.openai")
load_dotenv(".env.did")

GROQ_KEY = os.getenv("GROQ_API_KEY")
DID_API_KEY = os.getenv("DID_API_KEY")

client = Groq(api_key=GROQ_KEY)


# -------------------------------------------------------------
# MODELS
# -------------------------------------------------------------
stt_model = WhisperModel("tiny")
tts = TTS("tts_models/en/ljspeech/tacotron2-DDC")


# -------------------------------------------------------------
# TTS SYSTEM — FIXED AUDIO STUCK ISSUE
# -------------------------------------------------------------
tts_audio_data = None
tts_position = 0
tts_paused = False
tts_playing = False
tts_rate = 22050


def speak(text):
    """Generate TTS audio and start playback."""
    global tts_audio_data, tts_position, tts_paused, tts_playing, tts_rate

    tts_paused = False
    tts_playing = True
    tts_position = 0

    clean = re.sub(r"[^\x00-\x7F]+", " ", text)
    clean = re.sub(r"\s+", " ", clean).strip()

    out = "reply.wav"
    tts.tts_to_file(text=clean, file_path=out)

    wave_obj = sa.WaveObject.from_wave_file(out)
    tts_rate = wave_obj.sample_rate
    pcm = wave_obj.audio_data

    tts_audio_data = np.frombuffer(pcm, dtype=np.int16)

    threading.Thread(target=_tts_thread, daemon=True).start()


def _tts_thread():
    """Smooth, non-stuck audio playback (fixed)."""
    global tts_position, tts_paused, tts_playing, tts_audio_data, tts_rate

    try:
        while tts_playing and tts_position < len(tts_audio_data):

            if tts_paused:
                return

            end = min(tts_position + 40000, len(tts_audio_data))
            audio_chunk = tts_audio_data[tts_position:end].tobytes()

            play_obj = sa.play_buffer(audio_chunk, 1, 2, tts_rate)

            while play_obj.is_playing():
                if tts_paused or not tts_playing:
                    play_obj.stop()
                    return
                time.sleep(0.01)

            tts_position = end

        tts_playing = False

    except Exception as e:
        print("TTS ERROR:", e)
        tts_playing = False


def speak_pause():
    global tts_paused
    tts_paused = True


def speak_resume():
    global tts_paused, tts_playing
    tts_paused = False
    tts_playing = True
    threading.Thread(target=_tts_thread, daemon=True).start()


# -------------------------------------------------------------
# DATABASE
# -------------------------------------------------------------
def init_db():
    conn = sqlite3.connect("you_ai.db")
    c = conn.cursor()

    c.execute("""
    CREATE TABLE IF NOT EXISTS chat_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_text TEXT,
        bot_reply TEXT,
        timestamp TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS image_history(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        avatar_image BLOB,
        timestamp TEXT
    )
    """)

    conn.commit()
    conn.close()


init_db()


# -------------------------------------------------------------
# MICROPHONE SYSTEM
# -------------------------------------------------------------
mic_active = False
mic_paused = False
audio_buf = []
audio_lock = threading.Lock()
mic_stream = None


def mic_on():
    global mic_active, mic_paused, audio_buf, mic_stream

    mic_active = True
    mic_paused = False
    audio_buf = []

    if mic_stream:
        try:
            mic_stream.stop()
            mic_stream.close()
        except:
            pass

    def callback(indata, frames, time, status):
        if mic_active and not mic_paused:
            with audio_lock:
                audio_buf.append(indata.copy())

    mic_stream = sd.InputStream(samplerate=16000, channels=1, callback=callback)
    mic_stream.start()


def mic_pause():
    global mic_paused
    mic_paused = True


def mic_off():
    global mic_active, mic_stream

    mic_active = False

    if mic_stream:
        try:
            mic_stream.stop()
            mic_stream.close()
        except:
            pass

    with audio_lock:
        if not audio_buf:
            return None

        return np.concatenate(audio_buf).flatten().astype(np.float32)


# -------------------------------------------------------------
# STT
# -------------------------------------------------------------
def stt_decode(audio):
    if audio is None:
        return ""
    segs, _ = stt_model.transcribe(audio)
    return "".join(s.text for s in segs).strip()


# -------------------------------------------------------------
# AI CHAT — LINE BY LINE OUTPUT
# -------------------------------------------------------------
def ask_ai(prompt):
    try:
        res = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {
                    "role": "system",
                    "content":
                        "Reply in line-by-line format. Each sentence must be on a new line."
                },
                {"role": "user", "content": prompt}
            ]
        )

        text = res.choices[0].message.content.strip()

        # FORCE LINE SPLITTING
        text = re.sub(r'([.!?])\s+', r'\1\n', text)

        lines = [line.strip() for line in text.split("\n") if line.strip()]
        final_text = "\n".join(lines)

        return final_text

    except Exception as e:
        print("AI ERROR:", e)
        return "AI Error"


# -------------------------------------------------------------
# HISTORY FUNCTIONS
# -------------------------------------------------------------
def save_chat_history(user, bot):
    conn = sqlite3.connect("you_ai.db")
    c = conn.cursor()

    c.execute("INSERT INTO chat_history(user_text, bot_reply, timestamp) VALUES (?,?,?)",
              (user, bot, datetime.now().isoformat()))

    conn.commit()
    conn.close()


def get_chat_history():
    conn = sqlite3.connect("you_ai.db")
    c = conn.cursor()

    c.execute("SELECT * FROM chat_history ORDER BY id DESC")
    rows = c.fetchall()

    conn.close()
    return rows


def save_image_history(path):
    with open(path, "rb") as f:
        blob = f.read()

    conn = sqlite3.connect("you_ai.db")
    c = conn.cursor()

    c.execute("INSERT INTO image_history(avatar_image, timestamp) VALUES (?,?)",
              (blob, datetime.now().isoformat()))

    conn.commit()
    conn.close()


def get_image_history():
    conn = sqlite3.connect("you_ai.db")
    c = conn.cursor()

    c.execute("SELECT id, avatar_image, timestamp FROM image_history ORDER BY id DESC")
    rows = c.fetchall()

    conn.close()
    return rows


# -------------------------------------------------------------
# D-ID STREAMING
# -------------------------------------------------------------
DID_WS = "wss://api.d-id.com/rt/stream"


class DIDStream:
    def __init__(self):
        self.ws = None
        self.session_id = None
        self.avatar_b64 = None
        self.frame_callback = None

    def set_avatar_image(self, path):
        with open(path, "rb") as f:
            self.avatar_b64 = base64.b64encode(f.read()).decode()
        save_image_history(path)

    async def start_session(self):
        headers = {
            "Authorization":
            "Basic " + base64.b64encode((DID_API_KEY + ":").encode()).decode()
        }

        self.ws = await websockets.connect(DID_WS, extra_headers=headers)

        await self.ws.send(json.dumps({
            "type": "start",
            "session_config": {
                "avatar_image": self.avatar_b64,
                "input_type": "text"
            }
        }))

        resp = json.loads(await self.ws.recv())
        self.session_id = resp.get("session_id")

    async def send_text(self, text):
        if self.session_id:
            await self.ws.send(json.dumps({"type": "input_text", "text": text}))


did_stream = DIDStream()


def connect_video_callback(cb):
    did_stream.frame_callback = cb


def start_did_session_async():
    async def run():
        await did_stream.start_session()

    threading.Thread(target=lambda: asyncio.run(run()), daemon=True).start()


def send_text_to_did(text):
    async def run():
        await did_stream.send_text(text)

    threading.Thread(target=lambda: asyncio.run(run()), daemon=True).start()


# -------------------------------------------------------------
# MIC → STT → AI → TTS → AVATAR
# -------------------------------------------------------------
process_lock = threading.Lock()


def process_user_voice():
    if not process_lock.acquire(blocking=False):
        return "Processing..."

    try:
        audio = mic_off()
        text = stt_decode(audio)

        if not text:
            return ""

        reply = ask_ai(text)
        speak(reply)
        send_text_to_did(reply)
        save_chat_history(text, reply)

        return reply

    finally:
        process_lock.release()
