"""Export quantized matrices, float biases, and feature statistics consumed by firmware."""
import numpy as np


def export_c_header_weights(w1,b1,w2,b2,feat_mean,feat_std,filename):
    scale_w1 = float(np.max(np.abs(w1)) / 127.0)
    w1_int8 = np.clip(np.round(w1 / scale_w1), -128, 127).astype(np.int8)

    scale_w2 = float(np.max(np.abs(w2)) / 127.0)
    w2_int8 = np.clip(np.round(w2 / scale_w2), -128, 127).astype(np.int8)

    feat_inv_std = 1.0 / feat_std

    with open(filename, "w") as f:
        f.write("/* Auto-generated TinyML Model Weights (Bare-Metal C Header) */\n")
        f.write("#ifndef TINYML_WEIGHTS_INT8_H_\n#define TINYML_WEIGHTS_INT8_H_\n\n")
        f.write("#include <stdint.h>\n\n")
        f.write("#define MODEL_INPUT_DIM   96\n")
        f.write("#define MODEL_HIDDEN_DIM  64\n")
        f.write("#define MODEL_OUTPUT_DIM  32\n\n")

        f.write(f"static const float SCALE_W1 = {scale_w1:.8f}f;\n")
        f.write(f"static const float SCALE_W2 = {scale_w2:.8f}f;\n\n")

        f.write("static const float FEAT_MEAN[32] = {\n  ")
        f.write(", ".join([f"{x:.6f}f" for x in feat_mean]))
        f.write("\n};\n\n")

        f.write("static const float FEAT_INV_STD[32] = {\n  ")
        f.write(", ".join([f"{x:.6f}f" for x in feat_inv_std]))
        f.write("\n};\n\n")

        f.write("static const int8_t W1_INT8[96][64] = {\n")
        for i in range(96):
            row = ", ".join([f"{int(w):4d}" for w in w1_int8[i]])
            f.write(f"  {{{row}}},\n")
        f.write("};\n\n")

        f.write("static const float B1[64] = {\n  ")
        f.write(", ".join([f"{x:.6f}f" for x in b1]))
        f.write("\n};\n\n")

        f.write("static const int8_t W2_INT8[64][32] = {\n")
        for j in range(64):
            row = ", ".join([f"{int(w):4d}" for w in w2_int8[j]])
            f.write(f"  {{{row}}},\n")
        f.write("};\n\n")

        f.write("static const float B2[32] = {\n  ")
        f.write(", ".join([f"{x:.6f}f" for x in b2]))
        f.write("\n};\n\n")

        f.write("#endif /* TINYML_WEIGHTS_INT8_H_ */\n")
    print(f"[EXPORTED] {filename} successfully written.")
