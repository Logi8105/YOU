import os
import re
import sqlite3
import numpy as np
import sounddevice as sd
import simpleaudio as sa
from faster_whisper import WhisperModel
from TTS.api import TTS
from openai import OpenAI
from dotenv import load_dotenv

# Load API key
load_dotenv()
API_KEY = os.getenv("OPENAI_API_KEY")

if not API_KEY:
    raise ValueError("Missing OPENAI_API_KEY in .env file")

client = OpenAI(api_key=API_KEY)

# Whisper STT model
stt_model = WhisperModel("small")

# TTS model
tts = TTS("tts_models/en/ljspeech/tacotron2-DDC")


# -----------------------------
# CLEAN TEXT
# -----------------------------
def clean(text):
    text = re.sub(r"[^\x00-\x7F]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# -----------------------------
# RECORD AUDIO
# -----------------------------
def record_voice(duration=5, samplerate=16000):
    audio = sd.rec(int(duration * samplerate),
                   samplerate=samplerate,
                   channels=1,
                   dtype="float32")
    sd.wait()
    return audio.flatten()


# -----------------------------
# SPEECH TO TEXT
# -----------------------------
def stt_decode(audio_array):
    segments, _ = stt_model.transcribe(audio_array)
    return "".join(seg.text for seg in segments).strip()


# -----------------------------
# GPT RESPONSE
# -----------------------------
def ask_ai(prompt):
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "You are YOU AI, a friendly assistant."},
            {"role": "user", "content": prompt}
        ]
    )
    return response.choices[0].message.content


# -----------------------------
# TEXT TO SPEECH
# -----------------------------
def speak(text, file="reply.wav"):
    tts.tts_to_file(text=clean(text), file_path=file)
    audio = sa.WaveObject.from_wave_file(file)
    play = audio.play()
    play.wait_done()


# -----------------------------
# SAVE TO DATABASE
# -----------------------------
def save_audio_to_db(user, bot, file="reply.wav"):
    with open(file, "rb") as f:
        audio = f.read()

    conn = sqlite3.connect("you_ai.db")
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_text TEXT,
            bot_reply TEXT,
            audio BLOB
        )
    """)

    cur.execute("""
        INSERT INTO history (user_text, bot_reply, audio)
        VALUES (?, ?, ?)
    """, (user, bot, audio))

    conn.commit()
    conn.close()


# -----------------------------
# FETCH HISTORY
# -----------------------------
def fetch_history():
    conn = sqlite3.connect("you_ai.db")
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_text TEXT,
            bot_reply TEXT,
            audio BLOB
        )
    """)

    cur.execute("SELECT id, user_text, bot_reply FROM history ORDER BY id ASC")
    rows = cur.fetchall()
    conn.close()
    return rows
