"""Minimal WAV handling so audio pieces from a speech API can be joined.

Python's `wave` module cannot read float WAV files, and an API may return either
format, so the header is parsed by hand. Everything is converted to 16-bit PCM.
"""
import io
import struct
import sys
import wave
from array import array
from dataclasses import dataclass


class AudioError(ValueError):
    pass


@dataclass(frozen=True)
class Pcm:
    rate: int
    channels: int
    data: bytes  # 16-bit little-endian PCM, interleaved


def parse_wav(data: bytes) -> Pcm:
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise AudioError("The speech service did not return a WAV file.")
    pos, fmt, raw = 12, None, None
    while pos + 8 <= len(data):
        cid = data[pos:pos + 4]
        size = struct.unpack_from("<I", data, pos + 4)[0]
        body = pos + 8
        if cid == b"fmt " and body + 16 <= len(data):
            tag, channels, rate, _, _, bits = struct.unpack_from("<HHIIHH", data, body)
            if tag == 0xFFFE and size >= 26 and body + 26 <= len(data):   # WAVE_FORMAT_EXTENSIBLE
                tag = struct.unpack_from("<H", data, body + 24)[0]
            fmt = (tag, channels, rate, bits)
        elif cid == b"data":
            if size == 0 or size == 0xFFFFFFFF or body + size > len(data):
                size = len(data) - body       # streamed or truncated header: use what is there
            raw = data[body:body + size]
            break
        pos = body + size + (size & 1)
    if fmt is None or raw is None:
        raise AudioError("The WAV file is missing its format or audio data.")
    tag, channels, rate, bits = fmt
    if channels < 1 or rate < 1:
        raise AudioError("The WAV file has invalid settings.")

    if tag == 1 and bits == 16:
        pcm = raw
    elif tag == 1 and bits == 8:                       # unsigned 8-bit
        pcm = b"".join(struct.pack("<h", (b - 128) << 8) for b in raw)
    elif tag == 3 and bits == 32:                      # float32
        floats = array("f")
        floats.frombytes(raw[: len(raw) // 4 * 4])
        if sys.byteorder == "big":
            floats.byteswap()
        ints = array("h", (int(max(-1.0, min(1.0, x)) * 32767) for x in floats))
        if sys.byteorder == "big":
            ints.byteswap()
        pcm = ints.tobytes()
    else:
        raise AudioError(f"Unsupported WAV format (tag {tag}, {bits} bits).")
    frame = 2 * channels
    return Pcm(rate, channels, pcm[: len(pcm) // frame * frame])


def join(pieces: list[Pcm], gap_ms: int = 80) -> Pcm:
    if not pieces:
        raise AudioError("There is no audio to join.")
    first = pieces[0]
    out = bytearray()
    for i, p in enumerate(pieces):
        if (p.rate, p.channels) != (first.rate, first.channels):
            raise AudioError("Audio pieces have different sample rates or channel counts.")
        if i:
            out += b"\x00\x00" * first.channels * (first.rate * gap_ms // 1000)
        out += p.data
    return Pcm(first.rate, first.channels, bytes(out))


def write_wav(pcm: Pcm) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(pcm.channels)
        w.setsampwidth(2)
        w.setframerate(pcm.rate)
        w.writeframes(pcm.data)
    return buf.getvalue()


def wav_info(data: bytes) -> str:
    """One-line description of a WAV header for debugging. Never raises."""
    try:
        if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            return f"not RIFF/WAVE (starts {data[:4]!r}), {len(data)} bytes"
        pos, info, chunks = 12, {}, []
        while pos + 8 <= len(data):
            cid = data[pos:pos + 4]
            size = struct.unpack_from("<I", data, pos + 4)[0]
            body = pos + 8
            chunks.append(f"{cid.decode('latin1')}:{size}")
            if cid == b"fmt " and body + 16 <= len(data):
                tag, ch, rate, _, _, bits = struct.unpack_from("<HHIIHH", data, body)
                info.update(tag=tag, channels=ch, rate=rate, bits=bits)
            if cid == b"data":
                info.update(data_declared=size, data_actual=len(data) - body)
                break
            pos = body + size + (size & 1)
        return f"{info} chunks={chunks} total={len(data)}"
    except Exception as exc:  # noqa: BLE001 - diagnostics must not fail
        return f"unreadable ({type(exc).__name__})"
