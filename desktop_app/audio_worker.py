import os

# Must be set before importing argostranslate to skip extra sentence-splitter models
os.environ["ARGOS_CHUNK_TYPE"] = "NONE"

import io
import json
import time
import wave
import queue
import threading
from collections import deque
from urllib.parse import urlencode
import requests
import numpy as np
import pyaudiowpatch as pyaudio
from PySide6.QtCore import QThread, Signal
from faster_whisper import WhisperModel

try:
    import websocket
except ImportError:
    websocket = None

try:
    from deep_translator import GoogleTranslator
except ImportError:
    GoogleTranslator = None

GROQ_TRANSCRIBE_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_TRANSLATE_URL = "https://api.groq.com/openai/v1/audio/translations"
DEEPGRAM_WS_URL = "wss://api.deepgram.com/v1/listen"
GOOGLE_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
DEFAULT_BACKEND_URL = "https://livesub-api.onrender.com"

LANG_NAME_TO_CODE = {
    "english": "en",
    "hindi": "hi",
    "japanese": "ja",
    "spanish": "es",
    "french": "fr",
    "german": "de",
    "korean": "ko",
    "chinese": "zh",
}

DEEPGRAM_HINT_LANGS = {"en", "es", "fr", "de", "hi", "ru", "pt", "ja", "it", "nl"}

HALLUCINATIONS = {
    "thank you.", "thank you", "thanks for watching.", "thanks for watching",
    "you", "...", ".", "bye.", "subtitles by", "amara.org",
}


class RateLimitError(Exception):
    def __init__(self, retry_after: float, message: str):
        super().__init__(message)
        self.retry_after = retry_after


class FatalAPIError(Exception):
    pass


class AudioSubtitleWorker(QThread):
    # (subtitle_text, is_final)
    subtitle_ready = Signal(str, bool)
    status_update = Signal(str)

    def __init__(
        self,
        source_lang="auto",
        target_lang="en",
        engine_mode="deepgram",
        model_size="nova-3",
        api_key="",
        auth_token="",
        backend_url=DEFAULT_BACKEND_URL,
    ):
        super().__init__()
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.engine_mode = engine_mode  # "deepgram", "groq", or "local"
        self.model_size = model_size
        self.api_key = (api_key or "").strip()
        self.auth_token = (auth_token or "").strip()
        self.backend_url = (backend_url or DEFAULT_BACKEND_URL).rstrip("/")
        self.running = False
        self._reconnect_ws = False
        self._installed_pairs = set()
        self._index_updated = False

    def set_languages(self, source_lang: str, target_lang: str) -> None:
        if source_lang != self.source_lang:
            self._reconnect_ws = True
        self.source_lang = source_lang
        self.target_lang = target_lang

    def stop(self) -> None:
        self.running = False

    def _sleep_interruptible(self, seconds: float) -> None:
        end = time.time() + seconds
        while self.running and time.time() < end:
            time.sleep(0.15)

    def _refresh_installed_pairs(self) -> None:
        try:
            import argostranslate.package
            installed = argostranslate.package.get_installed_packages()
            self._installed_pairs = {(p.from_code, p.to_code) for p in installed}
        except Exception as e:
            print(f"[LiveSub Argos Init Error]: {e}", flush=True)

    def _ensure_pair(self, from_code: str, to_code: str) -> bool:
        if from_code == to_code:
            return True
        if (from_code, to_code) in self._installed_pairs:
            return True

        self._refresh_installed_pairs()
        if (from_code, to_code) in self._installed_pairs:
            return True

        try:
            import argostranslate.package
            self.status_update.emit(f"Downloading {from_code}->{to_code} offline pack...")
            if not self._index_updated:
                argostranslate.package.update_package_index()
                self._index_updated = True
            available = argostranslate.package.get_available_packages()
            match = next(
                (p for p in available if p.from_code == from_code and p.to_code == to_code),
                None,
            )
            if match:
                argostranslate.package.install_from_path(match.download())
                self._installed_pairs.add((from_code, to_code))
                self.status_update.emit("Listening...")
                return True
        except Exception as e:
            print(f"[LiveSub Argos Error]: {e}", flush=True)
        return False

    def _translate_text(
        self,
        text: str,
        src: str,
        tgt: str,
        session: requests.Session | None = None,
    ) -> str:
        text = text.strip()
        if not text:
            return ""
        if src == tgt and src != "auto":
            return text

        sl = "auto" if not src or src == "auto" else src
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/128.0.0.0 Safari/537.36"
            )
        }

        # 1) Fast persistent-session Google Translate (retry once on brief hiccup)
        client = session or requests
        for attempt in range(2):
            try:
                res = client.get(
                    GOOGLE_TRANSLATE_URL,
                    params={
                        "client": "gtx",
                        "sl": sl,
                        "tl": tgt,
                        "dt": "t",
                        "q": text,
                    },
                    headers=headers,
                    timeout=4,
                )
                if res.status_code == 200:
                    data = res.json()
                    translated = "".join(
                        part[0] for part in (data[0] or []) if part and part[0]
                    ).strip()
                    if translated:
                        return translated
                else:
                    print(f"[LiveSub Translate HTTP {res.status_code}]", flush=True)
            except Exception as e:
                print(f"[LiveSub Translate Fast Error]: {e}", flush=True)
            if attempt == 0:
                time.sleep(0.2)

        # 2) Online fallback: deep-translator
        if GoogleTranslator is not None:
            try:
                translated = GoogleTranslator(source=sl, target=tgt).translate(text)
                if translated:
                    return translated.strip()
            except Exception as e:
                print(f"[LiveSub DeepTranslator Error]: {e}", flush=True)

        # 3) Offline Argos fallback ONLY in Local mode (never freeze Deepgram/Groq streams)
        if self.engine_mode == "local" and sl != "auto" and sl != tgt:
            try:
                import argostranslate.translate
                if self._ensure_pair(sl, tgt):
                    return argostranslate.translate.translate(text, sl, tgt)
                if sl != "en" and tgt != "en":
                    if self._ensure_pair(sl, "en") and self._ensure_pair("en", tgt):
                        mid = argostranslate.translate.translate(text, sl, "en")
                        return argostranslate.translate.translate(mid, "en", tgt)
            except Exception as e:
                print(f"[LiveSub Argos Translate Error]: {e}", flush=True)
        return text

    @staticmethod
    def _resample_to_16k_float(raw_bytes: bytes, channels: int, native_rate: int) -> np.ndarray:
        audio = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if channels > 1:
            audio = audio.reshape(-1, channels).mean(axis=1)
        if native_rate != 16000 and len(audio) > 0:
            target_len = int(len(audio) * 16000 / native_rate)
            old_idx = np.linspace(0, len(audio) - 1, num=len(audio))
            new_idx = np.linspace(0, len(audio) - 1, num=target_len)
            audio = np.interp(new_idx, old_idx, audio).astype(np.float32)
        return audio

    @staticmethod
    def _resample_to_16k_pcm16(raw_bytes: bytes, channels: int, native_rate: int) -> bytes:
        audio = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32)
        if channels > 1:
            audio = audio.reshape(-1, channels).mean(axis=1)
        if native_rate != 16000 and len(audio) > 0:
            target_len = int(len(audio) * 16000 / native_rate)
            old_idx = np.linspace(0, len(audio) - 1, num=len(audio))
            new_idx = np.linspace(0, len(audio) - 1, num=target_len)
            audio = np.interp(new_idx, old_idx, audio)
        return np.clip(audio, -32768, 32767).astype(np.int16).tobytes()

    @staticmethod
    def _to_wav_bytes(audio_16k: np.ndarray) -> bytes:
        pcm16 = np.clip(audio_16k * 32767.0, -32768, 32767).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(pcm16.tobytes())
        return buf.getvalue()

    def _build_deepgram_ws_url(self) -> str:
        params = [
            ("model", self.model_size),
            ("encoding", "linear16"),
            ("sample_rate", "16000"),
            ("channels", "1"),
            ("smart_format", "true"),
            ("interim_results", "true"),
            ("endpointing", "300"),
        ]
        if self.source_lang == "en":
            params.append(("language", "en"))
        elif self.source_lang in DEEPGRAM_HINT_LANGS:
            params.append(("language", "multi"))
            params.append(("language_hint", self.source_lang))
            params.append(("language_hint", "en"))
        else:
            params.append(("language", "multi"))
        return f"{DEEPGRAM_WS_URL}?{urlencode(params)}"

    def _get_deepgram_auth_header(self) -> str:
        # 1) Optional power-user personal Deepgram API key
        if self.api_key:
            return f"Authorization: Token {self.api_key}"

        # 2) Default: fetch a short-lived temporary token from LiveSub backend
        if not self.auth_token:
            raise FatalAPIError("Please sign in to use LiveSub Cloud (or enter your own API key).")

        self.status_update.emit("Authorizing LiveSub Cloud...")
        res = requests.post(
            f"{self.backend_url}/api/deepgram-token",
            headers={"Authorization": f"Bearer {self.auth_token}"},
            timeout=45,  # Allows Render free tier time to wake up from sleep
        )

        if res.status_code == 401:
            raise FatalAPIError("Session expired. Please sign out and sign in again.")
        if res.status_code == 429:
            msg = res.json().get("error", "Daily free cloud limit reached.")
            raise FatalAPIError(msg)
        if res.status_code != 200:
            try:
                err_msg = res.json().get("error", res.text[:120])
            except Exception:
                err_msg = res.text[:120]
            raise RuntimeError(f"Backend token error ({res.status_code}): {err_msg}")

        access_token = res.json().get("access_token")
        if not access_token:
            raise RuntimeError("Backend did not return a Deepgram access token.")
        return f"Authorization: Bearer {access_token}"

    def _run_deepgram_streaming(self, loopback, p: pyaudio.PyAudio) -> None:
        if websocket is None:
            self.status_update.emit("Missing websocket-client. Run: pip install websocket-client")
            return

        native_rate = int(loopback["defaultSampleRate"])
        channels = loopback["maxInputChannels"]
        chunk_frames = int(native_rate * 0.10)  # 100ms live audio frames

        raw_queue: queue.Queue[bytes] = queue.Queue(maxsize=40)
        ws_lock = threading.Lock()
        ws_ref = [None]

        # Non-blocking translation handoff (finals never dropped, interims always latest)
        trans_cond = threading.Condition()
        pending_finals: deque[tuple[str, float]] = deque(maxlen=2)
        pending_interim = [None]
        trans_session = requests.Session()

        def audio_callback(in_data, frame_count, time_info, status):
            if self.running:
                if raw_queue.full():
                    try:
                        raw_queue.get_nowait()
                    except queue.Empty:
                        pass
                raw_queue.put_nowait(in_data)
            return (None, pyaudio.paContinue)

        def sender_loop():
            last_send = time.time()
            while self.running:
                try:
                    raw = raw_queue.get(timeout=0.4)
                    pcm16 = self._resample_to_16k_pcm16(raw, channels, native_rate)
                    with ws_lock:
                        ws = ws_ref[0]
                        if ws is not None:
                            try:
                                ws.send_binary(pcm16)
                                last_send = time.time()
                            except Exception:
                                pass
                except queue.Empty:
                    # Keep WebSocket alive when video is paused or silent
                    if time.time() - last_send >= 4.0:
                        with ws_lock:
                            ws = ws_ref[0]
                            if ws is not None:
                                try:
                                    ws.send(json.dumps({"type": "KeepAlive"}))
                                    last_send = time.time()
                                except Exception:
                                    pass

        def translator_loop():
            last_emitted = ""
            while self.running:
                with trans_cond:
                    if not pending_finals and pending_interim[0] is None:
                        trans_cond.wait(timeout=0.25)
                    if not self.running:
                        break
                    if pending_finals:
                        text, received_at = pending_finals.popleft()
                        is_final = True
                    elif pending_interim[0] is not None:
                        text, received_at = pending_interim[0]
                        pending_interim[0] = None
                        is_final = False
                    else:
                        continue

                if not text or text.lower() in HALLUCINATIONS:
                    continue

                t0 = time.perf_counter()
                translated = self._translate_text(
                    text,
                    self.source_lang,
                    self.target_lang,
                    session=trans_session,
                )
                elapsed = time.perf_counter() - t0
                if not translated:
                    continue
                if not is_final and translated == last_emitted:
                    continue

                last_emitted = translated
                tag = "FINAL" if is_final else "LIVE"
                print(f"[LiveSub Stream {tag} {elapsed:.2f}s]: {translated}", flush=True)
                self.subtitle_ready.emit(translated, is_final)

        stream = p.open(
            format=pyaudio.paInt16,
            channels=channels,
            rate=native_rate,
            input=True,
            input_device_index=loopback["index"],
            frames_per_buffer=chunk_frames,
            stream_callback=audio_callback,
        )

        sender = threading.Thread(target=sender_loop, daemon=True)
        translator = threading.Thread(target=translator_loop, daemon=True)
        sender.start()
        translator.start()

        fatal_error = False
        listening_msg = f"Live Stream [Deepgram] ({loopback['name'][:20]})..."

        try:
            while self.running:
                self._reconnect_ws = False
                url = self._build_deepgram_ws_url()

                try:
                    auth_header = self._get_deepgram_auth_header()
                except FatalAPIError as fe:
                    fatal_error = True
                    self.status_update.emit(str(fe))
                    break
                except Exception as auth_err:
                    print(f"[LiveSub Auth Token Error]: {auth_err}", flush=True)
                    self.status_update.emit("Connecting to LiveSub server — retrying...")
                    self._sleep_interruptible(3.0)
                    continue

                self.status_update.emit("Connecting to Deepgram live stream...")

                try:
                    ws = websocket.create_connection(
                        url,
                        header=[auth_header],
                        timeout=1.0,
                    )
                except Exception as conn_err:
                    err_str = str(conn_err)
                    print(f"[LiveSub WS Connect Error]: {err_str}", flush=True)
                    if ("401" in err_str or "403" in err_str) and self.api_key:
                        fatal_error = True
                        self.status_update.emit("Invalid Deepgram API key. Click 'API Key'.")
                        break
                    self.status_update.emit("Stream connect hiccup — retrying...")
                    self._sleep_interruptible(2.0)
                    continue

                with ws_lock:
                    ws_ref[0] = ws

                self.status_update.emit(listening_msg)
                last_interim_ts = 0.0
                last_interim_raw = ""

                try:
                    while self.running and not self._reconnect_ws:
                        try:
                            msg = ws.recv()
                        except websocket.WebSocketTimeoutException:
                            continue
                        except websocket.WebSocketConnectionClosedException:
                            break

                        if not msg:
                            continue

                        payload = json.loads(msg)
                        if payload.get("type") != "Results":
                            continue

                        alts = payload.get("channel", {}).get("alternatives", [])
                        if not alts:
                            continue

                        transcript = (alts[0].get("transcript") or "").strip()
                        if not transcript:
                            continue

                        is_final = bool(payload.get("is_final"))
                        now = time.time()

                        if is_final:
                            last_interim_raw = ""
                            with trans_cond:
                                pending_interim[0] = None
                                pending_finals.append((transcript, now))
                                trans_cond.notify()
                        else:
                            # Stream live preview every ~0.90s once 3+ words are spoken
                            if (
                                transcript != last_interim_raw
                                and len(transcript.split()) >= 3
                                and (now - last_interim_ts >= 0.90)
                            ):
                                last_interim_ts = now
                                last_interim_raw = transcript
                                with trans_cond:
                                    pending_interim[0] = (transcript, now)
                                    trans_cond.notify()
                finally:
                    with ws_lock:
                        ws_ref[0] = None
                    try:
                        ws.send(json.dumps({"type": "CloseStream"}))
                    except Exception:
                        pass
                    try:
                        ws.close()
                    except Exception:
                        pass
        finally:
            self.running = False
            with trans_cond:
                trans_cond.notify_all()
            sender.join(timeout=1.0)
            translator.join(timeout=1.0)
            stream.stop_stream()
            stream.close()
            trans_session.close()
            if not fatal_error:
                self.status_update.emit("Stopped")

    def _run_groq(self, session: requests.Session, chunk_16k: np.ndarray):
        wav_bytes = self._to_wav_bytes(chunk_16k)
        direct_to_english = (self.target_lang == "en" and self.source_lang != "en")

        if direct_to_english:
            url = GROQ_TRANSLATE_URL
            form = {
                "model": "whisper-large-v3",
                "response_format": "verbose_json",
                "temperature": "0",
            }
        else:
            url = GROQ_TRANSCRIBE_URL
            form = {
                "model": self.model_size,
                "response_format": "verbose_json",
                "temperature": "0",
            }
            if self.source_lang != "auto":
                form["language"] = self.source_lang

        res = session.post(
            url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            files={"file": ("chunk.wav", wav_bytes, "audio/wav")},
            data=form,
            timeout=10,
        )
        if res.status_code in (401, 403):
            raise FatalAPIError("Invalid Groq API key. Click 'API Key' to update.")
        if res.status_code == 429:
            retry_after = float(res.headers.get("retry-after", "6"))
            if retry_after > 90 or "per day" in res.text.lower():
                raise FatalAPIError(
                    "Groq free daily cap (100 req/day) reached. Switch to Deepgram Live."
                )
            raise RateLimitError(retry_after, "Groq 10 RPM free limit")
        if res.status_code != 200:
            raise RuntimeError(f"Groq {res.status_code}: {res.text[:120]}")

        payload = res.json()
        segments = payload.get("segments") or []
        if segments:
            text = " ".join(
                seg.get("text", "").strip()
                for seg in segments
                if seg.get("no_speech_prob", 0.0) < 0.65 and seg.get("text", "").strip()
            ).strip()
        else:
            text = (payload.get("text") or "").strip()

        if direct_to_english:
            return text, "en"

        raw_lang = (payload.get("language") or "en").lower()
        detected_lang = LANG_NAME_TO_CODE.get(raw_lang, raw_lang[:2])
        if self.source_lang != "auto":
            detected_lang = self.source_lang
        return text, detected_lang

    def run(self) -> None:
        self.running = True

        p = pyaudio.PyAudio()
        try:
            loopback = p.get_default_wasapi_loopback()
        except Exception as e:
            self.status_update.emit(f"Audio device error: {e}")
            p.terminate()
            return

        if self.engine_mode == "deepgram":
            if not self.api_key and not self.auth_token:
                self.status_update.emit("Sign in to use LiveSub Cloud (or set an API Key).")
                p.terminate()
                return
            try:
                self._run_deepgram_streaming(loopback, p)
            finally:
                p.terminate()
            return

        # Batch mode for Groq Free or Local CPU models
        model = None
        http_session = requests.Session()
        fatal_error = False

        if self.engine_mode == "groq":
            if not self.api_key:
                self.status_update.emit("Missing Groq API key.")
                p.terminate()
                http_session.close()
                return
        else:
            self._refresh_installed_pairs()
            self.status_update.emit(f"Loading '{self.model_size}'...")
            try:
                model = WhisperModel(
                    self.model_size,
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=2,
                )
            except Exception as e:
                self.status_update.emit(f"Model load failed: {e}")
                p.terminate()
                http_session.close()
                return

        native_rate = int(loopback["defaultSampleRate"])
        channels = loopback["maxInputChannels"]
        chunk_frames = int(native_rate * 0.10)
        bytes_per_sec = native_rate * channels * 2

        raw_queue: queue.Queue[bytes] = queue.Queue()
        job_queue: queue.Queue[tuple[bytes, float]] = queue.Queue(maxsize=1)

        max_chunk_sec = 5.8 if self.engine_mode == "groq" else 2.0
        min_pause_sec = 3.0 if self.engine_mode == "groq" else 0.9

        def push_latest_job(raw_bytes: bytes):
            try:
                job_queue.get_nowait()
            except queue.Empty:
                pass
            job_queue.put_nowait((raw_bytes, time.time()))

        def audio_callback(in_data, frame_count, time_info, status):
            if self.running:
                raw_queue.put(in_data)
            return (None, pyaudio.paContinue)

        def collector_loop():
            audio_buffer = bytearray()
            last_speech_time = time.time()
            has_speech = False

            while self.running:
                try:
                    data = raw_queue.get(timeout=0.12)
                except queue.Empty:
                    if has_speech and (time.time() - last_speech_time >= 0.4):
                        if len(audio_buffer) / bytes_per_sec >= 0.6:
                            push_latest_job(bytes(audio_buffer))
                        audio_buffer.clear()
                        has_speech = False
                    continue

                samples = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
                rms = float(np.sqrt(np.mean(samples ** 2))) if len(samples) else 0.0

                if rms > 0.004:
                    audio_buffer.extend(data)
                    last_speech_time = time.time()
                    has_speech = True
                elif has_speech:
                    audio_buffer.extend(data)

                buf_sec = len(audio_buffer) / bytes_per_sec
                pause_detected = has_speech and (time.time() - last_speech_time >= 0.30)

                if (pause_detected and buf_sec >= min_pause_sec) or buf_sec >= max_chunk_sec:
                    push_latest_job(bytes(audio_buffer))
                    audio_buffer.clear()
                    has_speech = False

        stream = p.open(
            format=pyaudio.paInt16,
            channels=channels,
            rate=native_rate,
            input=True,
            input_device_index=loopback["index"],
            frames_per_buffer=chunk_frames,
            stream_callback=audio_callback,
        )

        collector = threading.Thread(target=collector_loop, daemon=True)
        collector.start()

        mode_tag = "Groq" if self.engine_mode == "groq" else "Local"
        listening_msg = f"Listening [{mode_tag}] ({loopback['name'][:20]})..."
        self.status_update.emit(listening_msg)

        try:
            while self.running:
                try:
                    raw_chunk, captured_at = job_queue.get(timeout=0.2)
                except queue.Empty:
                    continue

                if time.time() - captured_at > (max_chunk_sec + 1.5):
                    continue

                t0 = time.perf_counter()
                chunk_16k = self._resample_to_16k_float(raw_chunk, channels, native_rate)

                try:
                    if self.engine_mode == "groq":
                        text, detected_lang = self._run_groq(http_session, chunk_16k)
                    else:
                        is_en_only = self.model_size.endswith(".en")
                        direct_to_english = (
                            not is_en_only
                            and self.target_lang == "en"
                            and self.source_lang != "en"
                        )
                        lang_arg = (
                            "en"
                            if is_en_only
                            else (None if self.source_lang == "auto" else self.source_lang)
                        )
                        segments, info = model.transcribe(
                            chunk_16k,
                            language=lang_arg,
                            task="translate" if direct_to_english else "transcribe",
                            beam_size=1,
                            best_of=1,
                            temperature=0.0,
                            max_new_tokens=36,
                            condition_on_previous_text=False,
                            without_timestamps=True,
                            vad_filter=False,
                        )
                        text = " ".join(
                            seg.text.strip()
                            for seg in segments
                            if seg.no_speech_prob < 0.65 and seg.text.strip()
                        ).strip()
                        detected_lang = (
                            "en"
                            if (is_en_only or direct_to_english)
                            else (info.language if self.source_lang == "auto" else self.source_lang)
                        )
                except RateLimitError as rl:
                    wait_s = max(2, int(rl.retry_after) + 1)
                    self.status_update.emit(f"Rate limit — auto-resuming in {wait_s}s...")
                    self._sleep_interruptible(wait_s)
                    if self.running:
                        self.status_update.emit(listening_msg)
                    continue
                except FatalAPIError as fe:
                    fatal_error = True
                    self.status_update.emit(str(fe))
                    break
                except Exception as chunk_err:
                    print(f"[LiveSub Chunk Error]: {chunk_err}", flush=True)
                    continue

                if not text or text.lower() in HALLUCINATIONS:
                    continue

                final_text = self._translate_text(
                    text, detected_lang, self.target_lang, session=http_session
                )
                elapsed = time.perf_counter() - t0
                if final_text:
                    print(f"[LiveSub {mode_tag} {elapsed:.2f}s]: {final_text}", flush=True)
                    self.subtitle_ready.emit(final_text, True)
        finally:
            self.running = False
            collector.join(timeout=1.0)
            stream.stop_stream()
            stream.close()
            p.terminate()
            http_session.close()
            if not fatal_error:
                self.status_update.emit("Stopped")