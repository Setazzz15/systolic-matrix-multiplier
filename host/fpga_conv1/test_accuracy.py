"""How many of the 10,000 CIFAR-10 test images does the CNN get right, with conv1 as the FPGA computes it?

    python test_accuracy.py                    uses model.pt and Data/ next to models.py
    python test_accuracy.py --export folder    also writes 1,000 images for the simulation of the engine,
                                               then: bash tb/run_conv1_engine.sh folder

No board needed. The board returns exact integer sums (tb/tb_conv1_engine.sv checks that), so
PyTorch can compute the same sums much faster than the serial link could bring them back.
"""
import argparse
import os
import pathlib

import torch as t
import torch.nn.functional as F

from compare_speed import CLASSES, REPO, find_model, load_test_images
from fpga_emulator import EmulatedBoard
from fpga_link import FpgaLink
from models import Net
from models_fpga import FpgaConv1, NetFPGA


class FastBoard:
    """Same answers as the board. Float32 holds every integer up to 16.7 million, the largest sum is 1.2 million."""

    def load_weights(self, w_q):
        self.w = t.from_numpy(w_q).float()

    def conv1_batch(self, images_q):
        return F.conv2d(images_q.float(), self.w)


class NetFast(Net):
    """NetFPGA for many images at once."""

    def __init__(self, state):
        super().__init__()
        self.load_state_dict(state)
        self.board = FastBoard()
        self.fpga = FpgaConv1(self.conv1, self.board)
        self.conv1.forward = self.conv1_on_board

    def conv1_on_board(self, x):
        sums = self.board.conv1_batch(self.fpga.quantize_image(x))
        return sums * (self.fpga.w_scale / 127.0) + self.fpga.bias[:, None, None]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None)
    ap.add_argument("--data", default=os.path.join(REPO, "Data"))
    ap.add_argument("--export", default=None)
    args = ap.parse_args()

    state = t.load(find_model(args.model), map_location="cpu", weights_only=True)
    images, labels = load_test_images(10_000, args.data, synthetic=False)
    labels = t.tensor(labels)

    net = Net()
    net.load_state_dict(state)
    fast = NetFast(state)

    with t.no_grad():
        # first make sure that the shortcut really gives the same as the board's protocol
        slow = NetFPGA(FpgaLink(EmulatedBoard()), state_dict=state)
        assert t.equal(slow(images[:20]), fast(images[:20])), "the shortcut and the board protocol differ"

        a = t.cat([net(x).argmax(1) for x in images.split(500)])
        b = t.cat([fast(x).argmax(1) for x in images.split(500)])

    n = len(images)
    print(f"conv1 in PyTorch (float)      {(a == labels).sum()} of {n} right, {100 * (a == labels).float().mean():.2f}%")
    print(f"conv1 as on the FPGA (8 bit)  {(b == labels).sum()} of {n} right, {100 * (b == labels).float().mean():.2f}%")
    print(f"same answer from both         {(a == b).sum()} of {n}")
    for i, name in enumerate(CLASSES):
        print(f"   {name:11s} {100 * (b[labels == i] == i).float().mean():5.1f}%")

    if args.export:
        out = pathlib.Path(args.export)
        out.mkdir(parents=True, exist_ok=True)
        fast.fpga.w_q.numpy().tofile(out / "w_q.bin")
        FpgaConv1.quantize_image(images[:1000]).numpy().tofile(out / "images_q.bin")
        print(f"wrote the weights and 1,000 images to {out}")


if __name__ == "__main__":
    main()
