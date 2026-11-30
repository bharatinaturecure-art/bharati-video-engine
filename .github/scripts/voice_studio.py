import os
import sys
import re
import subprocess
import asyncio
import json
import base64
import urllib.request
import edge_tts

# Bharati Studio Voice Engine - High-Retention Clean Voice Architecture
DEFAULT_VOICE = "hi-IN-SwaraNeural"

def humanize_script_for_speech(text: str) -> str:
    """Clean text for TTS. Plain punctuation only: the old '...' pause injections made the voice choppy and robotic."""
    clean = re.sub(r'<[^>]+>', ' ', text)
    clean = clean.replace("…", ",").replace("...", ",")
    clean = re.sub(r'\s+', ' ', clean).strip()
    return clean

# ----------------------------------------------------
# Natural voice: Gemini TTS (much more human than edge-tts for Hindi)
# ----------------------------------------------------
GEMINI_TTS_MODELS = ["gemini-2.5-flash-preview-tts", "gemini-2.5-pro-preview-tts"]
GEMINI_TTS_VOICE = os.getenv("GEMINI_TTS_VOICE", "Sulafat")  # warm female

def generate_gemini_voice(text: str, out_wav: str) -> bool:
    key = os.getenv("GEMINI_KEY", "")
    if not key:
        return False
    instruction = ("Read this Hindi health tip aloud in a warm, caring, natural conversational voice, "
                   "like a kind elder sister explaining to family. Normal speed, natural pauses, Indian Hindi accent:\n\n")
    for model in GEMINI_TTS_MODELS:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            payload = json.dumps({
                "contents": [{"parts": [{"text": instruction + text}]}],
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": GEMINI_TTS_VOICE}}}
                }
            }).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=180) as r:
                data = json.loads(r.read().decode())
            parts = data["candidates"][0]["content"]["parts"]
            pcm = b"".join(base64.b64decode(p["inlineData"]["data"]) for p in parts if p.get("inlineData"))
            if len(pcm) < 24000 * 2 * 3:  # under 3 seconds = something went wrong
                raise ValueError(f"audio too short ({len(pcm)} bytes)")
            raw_pcm = out_wav + ".pcm"
            with open(raw_pcm, "wb") as f:
                f.write(pcm)
            subprocess.run(["ffmpeg", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", raw_pcm, out_wav],
                           check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            os.remove(raw_pcm)
            print(f"[Voice] Gemini TTS ({model}, {GEMINI_TTS_VOICE}) OK")
            return True
        except Exception as e:
            print(f"[Voice] Gemini TTS {model} error:", e)
    return False

async def generate_raw_voice(text: str, voice_name: str = DEFAULT_VOICE, raw_output_path: str = "temp.mp3", rate: str = "+0%", pitch: str = "+0Hz"):
    """
    Generates high-definition neural voice with calibrated speed and pitch.
    """
    processed_text = humanize_script_for_speech(text)
    communicate = edge_tts.Communicate(
        text=processed_text,
        voice=voice_name,
        rate=rate,
        pitch=pitch
    )
    await communicate.save(raw_output_path)

def master_audio_studio_quality(raw_input_path: str, mastered_output_path: str, ffmpeg_exe: str = "ffmpeg"):
    """
    Studio Audio Mastering Chain:
    1. High-Pass Filter (90Hz): Strips mic thumps and room rumble.
    2. Warmth EQ: +2.0dB boost at 260Hz for rich vocal presence.
    3. Silk & Air EQ: +2.8dB presence boost at 3800Hz for crisp consonants.
    4. Broadcast Compressor: Smooths peaks and brings up delicate whispers.
    5. Soft Limiter (-1dB ceiling): Clean, distortion-free output.
    """
    audio_filter = (
        "highpass=f=90,"
        "equalizer=f=260:t=q:w=1.2:g=2.0,"
        "equalizer=f=3800:t=q:w=1.0:g=2.8,"
        "acompressor=threshold=-19dB:ratio=3.5:attack=10:release=80:makeup=2.5dB,"
        "alimiter=limit=-1dB"
    )
    cmd = [
        ffmpeg_exe, "-y",
        "-i", raw_input_path,
        "-af", audio_filter,
        "-c:a", "libmp3lame", "-b:a", "256k",
        mastered_output_path
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

def build_elevenlabs_quality_audio(text: str, output_path: str, voice_type: str = "healer_female", ffmpeg_exe: str = "ffmpeg") -> str:
    text = humanize_script_for_speech(text)
    raw_temp = output_path.replace(".mp3", "_raw.wav")
    if not generate_gemini_voice(text, raw_temp):
        print("[Voice] Falling back to edge-tts")
        raw_temp = output_path.replace(".mp3", "_raw.mp3")
        asyncio.run(generate_raw_voice(text, DEFAULT_VOICE, raw_temp, rate="+0%", pitch="+0Hz"))
    master_audio_studio_quality(raw_temp, output_path, ffmpeg_exe)
    if os.path.exists(raw_temp):
        os.remove(raw_temp)
    return output_path
