#!/usr/bin/env python3
"""Make test images and weights for tb_conv1_engine.sv, with the right answers from NumPy.

Every case is one set of weights, one image and all 25,088 results of conv1:
  case 0        the image and weights that ran on the real board (soc/test/)
  cases 1 to 4  the largest and smallest sums that can happen, and all zeros
  the rest      random

It also checks case 0 against soc/logs/board_rows.bin, which is what the board sent back.
So NumPy, the real board and the simulation all have to give the same 25,088 numbers.

Usage:  python tb/gen_conv1_vectors.py [--cases 10] [--seed 1]
        python tb/gen_conv1_vectors.py --weights w.bin --images images.bin    (your own files)
"""
import argparse
import pathlib

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
SOC = HERE.parent / "soc"
FILTERS, TERMS, SIZE, OUT = 32, 75, 32, 28


def conv1(weights, image):
    """conv1 in plain integers. weights [32][75], image [3][32][32], result [28 rows][32 filters][28 columns]"""
    w = weights.reshape(FILTERS, 3, 5, 5).astype(np.int64)
    x = image.astype(np.int64)
    out = np.zeros((OUT, FILTERS, OUT), dtype=np.int64)
    for dy in range(5):
        for dx in range(5):
            window = x[:, dy:dy + OUT, dx:dx + OUT]
            out += np.einsum("fc,cyx->yfx", w[:, :, dy, dx], window)
    return out


def board_answer():
    """The rows that the 8x8 engine on the real board sent back (soc/tcl/07_board_test.tcl)."""
    data = (SOC / "logs" / "board_rows.bin").read_bytes()
    length = 7 + FILTERS * OUT * 4 + 1
    rows = np.zeros((OUT, FILTERS, OUT), dtype=np.int64)
    clocks = 0
    for start in range(0, len(data), length):
        reply = data[start:start + length]
        mode, row = reply[1], reply[2]
        if mode == 2:                                  # 2 = the engine, the other modes are the slow ones
            rows[row] = np.frombuffer(reply[7:-1], dtype="<i4").reshape(FILTERS, OUT)
            clocks += int.from_bytes(reply[3:7], "little")
    return rows, clocks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=10)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--weights", help="2,400 signed bytes, [filter][term]")
    ap.add_argument("--images", help="3,072 bytes per image, 0..127, [channel][row][column]")
    ap.add_argument("--out", default=str(HERE / "vectors"))
    args = ap.parse_args()

    if args.weights:
        w = np.fromfile(args.weights, np.int8).reshape(FILTERS, TERMS)
        cases = [(w, x) for x in np.fromfile(args.images, np.int8).reshape(-1, 3, SIZE, SIZE)]
    else:
        rng = np.random.default_rng(args.seed)
        w = np.fromfile(SOC / "test" / "w_q.bin", np.int8).reshape(FILTERS, TERMS)
        x = np.fromfile(SOC / "test" / "img_q.bin", np.int8).reshape(3, SIZE, SIZE)
        board, clocks = board_answer()
        same = int((board == conv1(w, x)).sum())
        print(f"real board against NumPy: {same} of {board.size} results the same, {clocks} clocks")
        if same != board.size:
            raise SystemExit("the board and NumPy do not agree")
        full = lambda a, b: (np.full((FILTERS, TERMS), a, np.int8), np.full((3, SIZE, SIZE), b, np.int8))
        cases = [(w, x), full(127, 127), full(-128, 127), full(0, 127), full(-128, 0)]
        while len(cases) < args.cases:
            cases.append((rng.integers(-128, 128, (FILTERS, TERMS), dtype=np.int8),
                          rng.integers(0, 128, (3, SIZE, SIZE), dtype=np.int8)))
        cases = cases[:args.cases]

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    np.stack([c[0] for c in cases]).tofile(out / "conv1_weights.bin")
    np.stack([c[1] for c in cases]).tofile(out / "conv1_images.bin")
    # the simulator reads the highest byte first
    np.stack([conv1(*c) for c in cases]).astype(">i4").tofile(out / "conv1_expected.bin")
    print(f"wrote {len(cases)} cases to {out}")


if __name__ == "__main__":
    main()
