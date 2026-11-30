"""Generate separate clean and noise audio corpora. No downloads or external recordings."""
import hashlib
import json
from pathlib import Path
import wave
import numpy as np

DATA = Path(__file__).resolve().parent / "datasets"
SPLITS = {"train": (20261,180), "validation": (20262,36)}

def mixture(rng):
    t = np.arange(16000)/16000
    pitch = rng.uniform(85, 250)
    phase = 2*np.pi*(pitch*t + rng.uniform(0, .6)*np.sin(2*np.pi*t))
    formants = rng.uniform([300, 900, 2100], [850, 2150, 3650])
    voice = np.zeros_like(t)
    for h in range(1, int(6500/pitch)):
        amp = (.2 + np.exp(-((h*pitch-formants)/[125,220,320])**2).sum()*4) / h
        voice += amp*np.sin(h*phase + rng.uniform(0, 2*np.pi))
    env = np.maximum(0, np.sin(2*np.pi*rng.uniform(1,3)*t+rng.uniform(0,6)))**.7
    voice *= env
    voice *= rng.uniform(4000, 18000) / max(abs(voice))
    hum = rng.uniform(80, 175)
    noise = rng.uniform(.1,1)*np.sin(2*np.pi*hum*t) + .3*np.sin(4*np.pi*hum*t)
    noise += rng.uniform(.1,1.5)*np.sin(2*np.pi*rng.uniform(4400,7600)*t)
    noise += rng.uniform(.02,.24)*rng.normal(size=len(t))
    for _ in range(4):
        i = rng.integers(len(t)-256)
        noise[i:i+256] += np.hanning(256)*rng.normal(size=256)
    noise *= np.sqrt(np.mean(voice**2)/np.mean(noise**2))*10**(-rng.uniform(0,20)/20)
    scale = min(1,30000/max(abs(voice+noise)))
    return voice*scale,noise*scale


def generate():
    DATA.mkdir(exist_ok=True)
    manifest = {}
    for split, (seed, count) in SPLITS.items():
        rng = np.random.default_rng(seed)
        pairs = [mixture(rng) for _ in range(count)]
        for index, kind in enumerate(("clean", "noise")):
            # Preserve pre-quantization PCM amplitudes used in computing mask targets.
            audio = np.stack([pair[index] for pair in pairs])
            path = DATA / f"{split}_{kind}.npy"
            np.save(path, audio, allow_pickle=False)
            manifest[path.name] = dict(clips=count, seed=seed, sample_rate=16000,
                                       sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            with wave.open(str(DATA / f"{split}_{kind}_preview.wav"), "wb") as output:
                output.setparams((1,2,16000,0,"NONE","not compressed"))
                output.writeframes(np.rint(audio[0]).astype("<i2").tobytes())
        print(split, count, "paired one-second clips")
    (DATA / "manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")


if __name__ == "__main__":
    generate()
