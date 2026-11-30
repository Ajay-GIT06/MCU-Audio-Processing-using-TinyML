"""Rebuild the frozen Hello benchmark from the included spoken source."""
import hashlib
import json
from pathlib import Path
import wave

import numpy as np

DEST = Path(__file__).resolve().parents[1] / "audio" / "hello"
FS = 16000
SEED = 20261125


def rms(samples):
    return np.sqrt(np.mean(samples.astype(float) ** 2))


def write_wav(path, pcm):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, FS, 0, "NONE", "not compressed"))
        out.writeframes(pcm.astype("<i2").tobytes())


def main():
    source = DEST / "source" / "hello.wav"
    with wave.open(str(source)) as reader:
        assert reader.getsampwidth() == 2 and reader.getnchannels() == 1
        rate = reader.getframerate()
        voice = np.frombuffer(reader.readframes(reader.getnframes()), "<i2").astype(float)
    # Fourier resampling of the silence-padded spoken recording.
    length = round(len(voice) * FS / rate)
    spectrum = np.fft.rfft(voice)[:length // 2 + 1].copy()
    if length % 2 == 0 and length < len(voice):
        spectrum[-1] = 2 * spectrum[-1].real
    voice = np.fft.irfft(spectrum, n=length) * length / len(voice)
    # Keep 30 ms around audible speech before adding known silent margins.
    audible = np.flatnonzero(abs(voice) > max(abs(voice)) * 0.003)
    voice = voice[max(0, audible[0]-480):audible[-1]+481]
    speech = slice(8000, 8000 + len(voice))
    clean = np.pad(voice / max(abs(voice)) * 15000, (8000, 8000))
    t = np.arange(len(clean)) / FS
    rng = np.random.default_rng(SEED)
    clicks = np.zeros_like(t)
    click_starts = [int(f * FS) for f in (0.21, 0.56, 0.81, 1.13)]
    for start in click_starts:
        spectrum = np.fft.rfft(rng.normal(size=192))
        hz = np.fft.rfftfreq(192, 1 / FS)
        spectrum[(hz < 650) | (hz > 3400)] = 0
        pulse = np.fft.irfft(spectrum) * np.hanning(192)
        clicks[start:start+192] += pulse
    raw = {"whine": np.sin(2*np.pi*6000*t),
           "fan": np.sin(2*np.pi*120*t) + 0.45*np.sin(2*np.pi*240*t),
           "clicks": clicks}
    gains = {k: w / rms(raw[k][speech]) for k, w in
             zip(raw, [0.72, 0.60, 0.30])}
    mix_noise = sum(gains[k]*raw[k] for k in raw)
    scale = rms(clean[speech]) / (10**0.5 * rms(mix_noise[speech]))
    headroom = min(1, 30000 / max(abs(clean + scale*mix_noise)))
    stems = {k: np.rint(v*gains[k]*scale*headroom).astype(np.int32)
             for k, v in raw.items()}
    clean = np.rint(clean*headroom).astype(np.int32)
    noise = sum(stems.values())
    noisy = clean + noise
    if max(np.max(abs(a)) for a in [clean,noisy,*stems.values()]) > 32767:
        raise ValueError("Mix exceeds PCM16 range")
    write_wav(DEST/"clean.wav", clean)
    write_wav(DEST/"noisy.wav", noisy)
    for k, v in stems.items():
        write_wav(DEST/"noise"/(k+".wav"), v)
    (DEST/"noisy.pcm").write_bytes(noisy.astype("<i2").tobytes())
    files = [source, DEST/"clean.wav", DEST/"noisy.wav", DEST/"noisy.pcm",
             *sorted((DEST/"noise").glob("*.wav"))]
    report = dict(source="See source/README.md", sample_rate=FS, seed=SEED,
                  samples=len(noisy), speech_interval_samples=[speech.start, speech.stop],
                  silence_samples_each_end=8000, target_speech_interval_snr_db=10,
                  measured_snr_db=float(20*np.log10(rms(clean[speech])/rms(noise[speech]))),
                  peak_pcm=int(max(abs(noisy))), clipped_samples=0,
                  click_starts_samples=click_starts, clean_headroom_factor=headroom,
                  noise_gains_pcm={k:gains[k]*scale*headroom for k in gains},
                  sha256={p.relative_to(DEST).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in files})
    (DEST/"manifest.json").write_text(json.dumps(report, indent=2)+"\n")


if __name__ == "__main__":
    main()
