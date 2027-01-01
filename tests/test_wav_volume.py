"""Safe Citizen's Volume (5.0.0): a WAV file's samples scaled in memory."""
import io
import wave
from array import array
from pathlib import Path

from src.utils import safe_citizen as sc
from src.utils.wav_volume import scaled_wav

ROOT = Path(__file__).resolve().parent.parent


def wav(samples, width=2):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(width)
        out.setframerate(24000)
        out.writeframes(array("h", samples).tobytes() if width == 2 else bytes(samples))
    return buffer.getvalue()


def samples_of(data):
    with wave.open(io.BytesIO(data)) as source:
        return list(array("h", source.readframes(source.getnframes())))


def test_half_volume_halves_every_sample():
    assert samples_of(scaled_wav(wav([1000, -2000, 32767, -32768]), 50)) == [
        500, -1000, 16383, -16384]


def test_full_volume_and_other_files_come_back_unchanged():
    data = wav([1, 2, 3])
    assert scaled_wav(data, 100) is data
    eight_bit = wav([10, 20, 30], width=1)
    assert scaled_wav(eight_bit, 50) == eight_bit
    assert scaled_wav(b"not a wav", 50) == b"not a wav"


def test_zero_is_silence_of_the_same_length():
    data = scaled_wav(wav([500, -500, 700]), 0)
    assert samples_of(data) == [0, 0, 0]


def test_a_real_voice_line_keeps_its_length():
    path = ROOT / sc.SOUND_DIR / sc.line_file(sc.VOICE_DEFAULT, "missile")
    data = path.read_bytes()
    quieter = scaled_wav(data, 30)
    assert len(quieter) == len(data)
    with wave.open(io.BytesIO(quieter)) as source:
        assert source.getnframes() > 0


def test_the_volume_is_kept_in_steps():
    assert sc.VOLUME_DEFAULT == 100
    assert [sc.clamp_volume(v) for v in (-5, 0, 7, 8, 52, 100, 140, "x", None)] == [
        0, 0, 5, 10, 50, 100, 100, 100, 100]
