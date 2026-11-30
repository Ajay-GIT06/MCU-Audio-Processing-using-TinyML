"""Train the deployed mask estimator on reproducible synthetic mixtures using NumPy."""
import hashlib
import json
import os
from pathlib import Path

os.environ["OPENBLAS_NUM_THREADS"] = "1"
import numpy as np

from export_header import export_c_header_weights
from make_datasets import DATA

HERE = Path(__file__).resolve().parent
CENTERS = [2,4,6,8,11,14,17,20,23,27,31,35,40,45,50,56,63,70,77,85,94,104,114,125,137,150,164,179,195,213,232,253]
WINDOW = np.hanning(513)[:-1]
BANK = np.stack([np.interp(np.arange(257), CENTERS, row) for row in np.eye(32)])


def energies(x):
    padded = np.pad(x, (256, 0))
    frames = np.lib.stride_tricks.sliding_window_view(padded, 512)[::256]
    return abs(np.fft.rfft(frames*WINDOW))**2 @ BANK.T


def dataset(split):
    # The row index pairs one clean clip with the noise mixed at its chosen SNR.
    clean = np.load(DATA / f"{split}_clean.npy", mmap_mode="r")
    noises = np.load(DATA / f"{split}_noise.npy", mmap_mode="r")
    if clean.shape != noises.shape:
        raise ValueError("Clean and noise datasets must have identical dimensions")
    xs, ys = [], []
    for speech, noise in zip(clean, noises):
        es, en = energies(speech), energies(noise)
        feat = np.log10(energies(np.rint(speech+noise))+1e-6)
        past = np.maximum(0,np.arange(len(feat))[:,None]-np.arange(3))
        xs.append(feat[past].reshape(-1,96))
        ys.append(np.sqrt(es/(es+en+1e-6)))
    return np.vstack(xs).astype("f"), np.vstack(ys).astype("f")


def main():
    rng = np.random.default_rng(73)
    # Train on train-only statistics; validation uses the same scaler.
    manifest = json.loads((DATA / "manifest.json").read_text())
    for name, entry in manifest.items():
        if hashlib.sha256((DATA / name).read_bytes()).hexdigest() != entry["sha256"]:
            raise ValueError(f"Dataset checksum mismatch: {name}")
    x,y = dataset("train")
    vx,vy = dataset("validation")
    mean,std = x[:,:32].mean(0), x[:,:32].std(0)+1e-6
    x = (x-np.tile(mean,3))/np.tile(std,3)
    vx = (vx-np.tile(mean,3))/np.tile(std,3)
    w,b,v,c = [rng.normal(0,.09,(96,64)).astype("f"),np.zeros(64,"f"),
               rng.normal(0,.09,(64,32)).astype("f"),np.zeros(32,"f")]
    params = [w,b,v,c]
    m = [np.zeros_like(a) for a in params]
    s = [np.zeros_like(a) for a in params]
    step = 0
    for epoch in range(32):
        for ids in np.array_split(rng.permutation(len(x)), 80):
            h = np.maximum(x[ids]@w+b,0)
            pred = 1/(1+np.exp(-np.clip(h@v+c,-60,60)))
            # Backpropagate the mask prediction error through sigmoid and ReLU.
            delta = (pred-y[ids])*pred*(1-pred)/len(ids)
            dh = (delta@v.T)*(h>0)
            grads = [x[ids].T@dh,dh.sum(0),h.T@delta,delta.sum(0)]
            step += 1
            for i,g in enumerate(grads):
                m[i] = .9*m[i]+.1*g
                s[i] = .999*s[i]+.001*g*g
                params[i] -= .002*(m[i]/(1-.9**step))/(np.sqrt(s[i]/(1-.999**step))+1e-8)
    header = HERE/"tinyml_weights_int8.h"
    export_c_header_weights(w,b,v,c,mean,std,header)
    def quantized(a):
        scale = abs(a).max()/127
        return np.rint(a/scale)*scale
    logits = np.maximum(vx@quantized(w)+b,0)@quantized(v)+c
    pred = 1/(1+np.exp(-np.clip(logits,-60,60)))
    report = dict(datasets=manifest, train_seed=20261, validation_seed=20262, optimizer_seed=73,
                  training_clips=180, validation_clips=36, seconds_per_clip=1,
                  dataset="Procedural harmonic vowels, hum, whine, Gaussian noise and short bursts",
                  training_frames=len(x), validation_frames=len(vx),
                  quantized_validation_mask_mae=float(abs(pred-vy).mean()),
                  header_sha256=hashlib.sha256(header.read_bytes()).hexdigest())
    (HERE/"release_model.json").write_text(json.dumps(report, indent=2)+"\n")


if __name__ == "__main__":
    main()
