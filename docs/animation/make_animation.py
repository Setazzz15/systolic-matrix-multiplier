"""Draws the animation at the top of the README, once for GitHub's light and once for its dark mode.

Nothing in it is made up: the script runs the real SystemVerilog (tb/trace_conv1_engine.sv) with a CIFAR-10
picture and the weights that are on the board, and draws what the simulation wrote down.

  part 1  one job, clock by clock: 8 positions of the picture with 8 filters, 90 clocks
  part 2  all 448 jobs of the picture: the 32 result pictures fill up

Usage:  python docs/animation/make_animation.py              (needs Verilator 5, NumPy and Pillow)
        python docs/animation/make_animation.py --sheet      only a few frames on one page, to check the look
"""
import argparse
import concurrent.futures as cf
import pathlib
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
RTL, TB = REPO / "Matrix_multiplier.srcs" / "sources_1" / "new", REPO / "tb"

# The network sees every picture turned by its diagonal, so a row of the engine is a column of the picture.
COLUMN, GROUP, FILTERS = 13, 1, 0      # the job of part 1: picture column, position group, filter group
CLOCK_HZ = 48e6
JOBS, JOB_CLOCKS, ROW_CLOCKS, OUT = 448, 90, 1506, 28

W, H, SS = 1200, 690, 2                # size of the animation, and how much bigger it is drawn first
PITCH, CELL = 63, 57                   # the array: distance of two PEs, size of one
GX, GY = 486, 158                      # its top left corner
PX, PY, PIX = 40, 158, 9               # the picture: top left corner, size of one pixel
MX, MY, MAP_PITCH, MAP = 400, 158, 98, 84   # the 32 result pictures: corner, distance and size (3 per pixel)

MODES = {
    "light": dict(back="#ffffff", text="#191919", soft="#666666", line="#d5d5d5", zero="#f3f3f3",
                  plus="#f47230", minus="#257de0", mark="#191919"),
    "dark": dict(back="#0d1117", text="#efefef", soft="#9c9c9c", line="#30363d", zero="#1c2128",
                 plus="#e76624", minus="#338ced", mark="#efefef"),
}
FONTS = {False: ["Inter-Regular.otf", "arial.ttf", "DejaVuSans.ttf"],
         True: ["Inter-Bold.otf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]}


# ------------------------------------------------------------------ the simulation
def simulate():
    """Returns the 90 clocks of the job in part 1, the sums of all jobs and the picture."""
    picture = np.asarray(Image.open(HERE / "horse.png").convert("RGB"))
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        # the same rounding as in host/fpga_conv1/models_fpga.py
        np.round(picture.transpose(2, 1, 0) / 255 * 127).astype(np.int8).tofile(tmp / "picture.bin")
        subprocess.run([sys.executable, str(TB / "gen_conv1_vectors.py"), "--weights", str(REPO / "soc/test/w_q.bin"),
                        "--images", str(tmp / "picture.bin"), "--out", str(tmp)], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["verilator", "--binary", "--timing", "-Wno-fatal", "--top-module", "trace_conv1_engine",
                        "--Mdir", str(tmp / "obj"), "-o", "sim",
                        *[str(RTL / f) for f in ("pe.sv", "Systolic_NxN.sv", "conv1_engine.sv")],
                        str(TB / "tb_conv1_engine.sv"), str(TB / "trace_conv1_engine.sv")],
                       check=True, capture_output=True)
        log = subprocess.run([str(tmp / "obj" / "sim"), f"+VEC_DIR={tmp}", "+CASES=1", f"+TRACE={tmp / 'trace.txt'}",
                              f"+TRACE_ROW={COLUMN}"], check=True, capture_output=True, text=True).stdout
        if "TB PASS" not in log:
            sys.exit(log)
        print(next(line for line in log.splitlines() if line.startswith("TB ")))
        lines = [line.split() for line in (tmp / "trace.txt").read_text().splitlines()]

    clocks = [np.array(l[4:], int).reshape(8, 8, 4) for l in lines
              if l[0] == "clock" and int(l[2]) == FILTERS and int(l[3]) == GROUP]
    jobs = [(int(l[1]), int(l[2]), int(l[3]), np.array(l[4:], int).reshape(8, 8)) for l in lines if l[0] == "sums"]
    assert len(clocks) == JOB_CLOCKS and len(jobs) == JOBS
    finished = np.zeros((8, 8, 4), int)                  # one more picture: nothing moves, all sums are final
    finished[..., 3] = next(sums for x, f, g, sums in jobs if (x, f, g) == (COLUMN, FILTERS, GROUP))
    return np.array(clocks + [finished]), jobs, picture


# ------------------------------------------------------------------ drawing
def rgb(colour):
    return np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)], float)


def mix(a, b, t):
    return tuple(int(round(v)) for v in rgb(a) + (rgb(b) - rgb(a)) * t)


def pixel_colour(value, channel):
    """A pixel value from 0 to 127 as a shade of red, green or blue."""
    colour = [int(value * 0.75)] * 3
    colour[channel] = int(70 + value * 1.45)
    return tuple(colour)


def font(size, bold=False, cache={}):
    if (size, bold) not in cache:
        for name in FONTS[bold]:
            try:
                cache[size, bold] = ImageFont.truetype(name, size * SS)
                break
            except OSError:
                pass
    return cache[size, bold]


class Artist:
    def __init__(self, mode, clocks, jobs, picture):
        self.c, self.clocks, self.jobs, self.picture = MODES[mode], clocks, jobs, picture
        self.done = next(sums for x, f, g, sums in jobs if (x, f, g) == (COLUMN, FILTERS, GROUP))
        self.maps = np.zeros((32, OUT, OUT))             # [filter][y][x], upright again
        self.order = np.full((32, OUT, OUT), JOBS)       # after which job a result is there
        for n, (x, f, g, sums) in enumerate(jobs):
            for i in range(8):
                if 8 * g + i < OUT:
                    self.maps[8 * f:8 * f + 8, 8 * g + i, x] = sums[i]
                    self.order[8 * f:8 * f + 8, 8 * g + i, x] = n
        self.scale = np.abs(self.maps).max(axis=(1, 2))  # every filter has its own colour scale

    def sum_colour(self, value, column):
        t = max(-1.0, min(1.0, value / self.scale[8 * FILTERS + column]))
        return mix(self.c["zero"], self.c["plus" if t > 0 else "minus"], abs(t) ** 0.7)

    # helpers in the coordinates of the finished animation
    def box(self, x, y, w, h, r=0, **k):
        if "width" in k:
            k["width"] = int(k["width"] * SS)
        self.d.rounded_rectangle([x * SS, y * SS, (x + w) * SS - 1, (y + h) * SS - 1], r * SS, **k)

    def text(self, x, y, s, size, colour="text", bold=False, anchor="la"):
        self.d.text((x * SS, y * SS), s, font=font(size, bold), anchor=anchor,
                    fill=self.c.get(colour, colour))

    def start(self, title, note):
        self.im = Image.new("RGB", (W * SS, H * SS), self.c["back"])
        self.d = ImageDraw.Draw(self.im)
        self.text(PX, 26, title, 27, bold=True)
        self.text(PX, 66, note, 18, "soft")

    def finish(self):
        return self.im.resize((W, H), Image.LANCZOS)

    def draw_picture(self):
        size = 32 * PIX
        self.im.paste(Image.fromarray(self.picture).resize((size * SS, size * SS), Image.NEAREST), (PX * SS, PY * SS))

    def counter(self, small, big, of, note, extra=""):
        y = PY + 32 * PIX + 18
        self.text(PX, y, small, 18, "soft")
        self.text(PX, y + 22, big, 40, bold=True)
        wide = self.d.textlength(big, font=font(40, True)) / SS
        self.text(PX + wide + 10, y + 44, of, 18, "soft")
        self.text(PX, y + 82, note, 18, "soft")
        self.text(PX, y + 106, extra, 18, "soft")

    def pixel(self, x, y, value, channel, size=17):
        self.box(x - size / 2, y - size / 2, size, size, 3, fill=pixel_colour(value, channel), outline=self.c["soft"], width=1)

    def weight(self, x, y, value, size=17):
        colour = mix(self.c["zero"], self.c["plus" if value > 0 else "minus"], min(1, abs(value) / 70) ** 0.6)
        self.d.ellipse([(x - size / 2) * SS, (y - size / 2) * SS, (x + size / 2) * SS, (y + size / 2) * SS],
                       fill=colour, outline=self.c["soft"], width=SS)

    def cell(self, i, j, value, active):
        x, y = GX + j * PITCH, GY + i * PITCH
        fill = self.sum_colour(value, j)
        self.box(x, y, CELL, CELL, 7, fill=fill, outline=self.c["mark" if active else "line"], width=2 if active else 1)
        light = np.dot(fill, (0.299, 0.587, 0.114))
        self.text(x + CELL / 2, y + 41, f"{value:,}" if value else "0", 14 if abs(value) < 100000 else 13,
                  "soft" if value == 0 and not active else "#191919" if light > 140 else "#ffffff",
                  bold=True, anchor="mm")

    def legend(self):
        x, y = GX + 8 * PITCH + 24, GY + 6
        self.pixel(x + 9, y + 10, 110, 0), self.pixel(x + 30, y + 10, 110, 1), self.pixel(x + 51, y + 10, 110, 2)
        self.text(x, y + 26, "pixels: red,", 17, "soft"), self.text(x, y + 47, "green, blue", 17, "soft")
        y += 104
        self.weight(x + 9, y + 10, 70), self.weight(x + 30, y + 10, -70)
        self.text(x, y + 26, "weights: orange", 17, "soft"), self.text(x, y + 47, "is +, blue is \u2212", 17, "soft")
        y += 104
        self.box(x, y, 60, 24, 5, fill=self.c["zero"], outline=self.c["line"], width=1)
        self.text(x + 30, y + 12, "1,234", 14, bold=True, anchor="mm")
        self.text(x, y + 32, "the sum of this", 17, "soft"), self.text(x, y + 53, "cell so far", 17, "soft")

    # ------------------------------------------------------------------ the scenes
    def job(self, s, move):
        """Clock s of the job in part 1. move goes from 0 to 1 while the numbers travel to the next cell."""
        self.start("64 small multipliers work at the same time",
                   "Pixels come in from the left, weights from the top. Every cell multiplies the two and adds the result to its sum.")
        self.draw_picture()
        x0, y0 = PX + COLUMN * PIX, PY + 8 * GROUP * PIX
        self.box(x0 - 2, y0 - 2, 5 * PIX + 4, 12 * PIX + 4, 2, outline="#ffffff", width=4)
        self.box(x0 - 1, y0 - 1, 5 * PIX + 2, 12 * PIX + 2, 2, outline=self.c["plus"], width=2)
        now = self.clocks[s]
        for i in range(8):                               # the pixel that enters each line of the array now
            k = s - 1 - i
            if 0 <= k < 75:
                self.box(x0 + (k // 5) % 5 * PIX, y0 + (i + k % 5) * PIX, PIX, PIX, 0, outline="#ffffff", width=1.5)
        for i in range(8):
            for j in range(8):
                self.cell(i, j, int(now[i, j, 3]), bool(now[i, j, 0]))
        step = move * PITCH
        for i in range(8):
            for j in range(-3, 8):
                # column -1 enters the array one clock later, column -2 two clocks later
                t = s - min(j, 0)
                if t < JOB_CLOCKS and self.clocks[t][i, max(j, 0), 0]:
                    k = t - 1 - i - max(j, 0)
                    x, y = (GX + j * PITCH, GY + i * PITCH) if j >= 0 else (GX + j * 40 - 4, GY + i * PITCH)
                    go = step if j >= 0 else move * (40 if j < -1 else 44)
                    if j < 7 or move == 0:
                        self.pixel(x + 17 + go, y + 16, int(self.clocks[t][i, max(j, 0), 1]), k // 25)
                t = s - min(j, 0)
                if j >= -1 and t < JOB_CLOCKS and self.clocks[t][max(j, 0), i, 0]:
                    x, y = (GX + i * PITCH, GY + j * PITCH) if j >= 0 else (GX + i * PITCH, GY - 40 + 3)
                    go = step if j >= 0 else move * 37
                    if j < 7 or move == 0:
                        self.weight(x + CELL - 17, y + 16 + go, int(self.clocks[t][max(j, 0), i, 2]))
        self.legend()
        self.counter("clock", str(min(s + 1, JOB_CLOCKS)), f"of {JOB_CLOCKS}", "On the FPGA these 90", "clocks take 0.0000019 s")
        return self.finish()

    def result_pictures(self, jobs, alpha=1.0, also_first=False):
        """The 32 result pictures after this many jobs."""
        there = self.order < jobs
        if also_first:
            there |= self.order == self.order[8 * FILTERS, 8 * GROUP, COLUMN]
        t = np.clip(self.maps / self.scale[:, None, None], -1, 1)
        t = np.sign(t) * np.abs(t) ** 0.7
        zero, plus, minus = (rgb(self.c[n]) for n in ("zero", "plus", "minus"))
        colour = np.where(t[..., None] > 0, zero + (plus - zero) * t[..., None], zero - (minus - zero) * t[..., None])
        colour = np.where(there[..., None], colour, zero)
        colour = rgb(self.c["back"]) + (colour - rgb(self.c["back"])) * alpha
        for f in range(32):
            x, y = MX + f % 8 * MAP_PITCH, MY + f // 8 * MAP_PITCH
            tile = Image.fromarray(np.round(colour[f]).astype(np.uint8)).resize((MAP * SS, MAP * SS), Image.NEAREST)
            self.im.paste(tile, (x * SS, y * SS))

    TITLE2 = "448 of these jobs make the first layer of the CNN"
    NOTE2 = "Every small picture is what one of the 32 filters finds in the horse: edges, dark areas, bright areas."

    def fly(self, t):
        """The 64 sums become 64 pixels of the result pictures."""
        t = t * t * (3 - 2 * t)
        self.start(self.TITLE2, self.NOTE2)
        self.draw_picture()
        self.result_pictures(0, alpha=t)
        for i in range(8):
            for j in range(8):
                x0, y0 = GX + j * PITCH, GY + i * PITCH
                x1, y1 = MX + j * MAP_PITCH + COLUMN * 3, MY + FILTERS * MAP_PITCH + (8 * GROUP + i) * 3
                size = CELL + (3 - CELL) * t
                self.box(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, size, size, 7 * (1 - t),
                         fill=self.sum_colour(int(self.done[i, j]), j))
        self.counter("clock", "0", f"of {OUT * ROW_CLOCKS:,}", "")
        return self.finish()

    def fill(self, jobs):
        self.start(self.TITLE2, self.NOTE2)
        self.draw_picture()
        self.result_pictures(jobs, also_first=True)
        if jobs < JOBS:
            x, _, g, _ = self.jobs[jobs]
            self.box(PX + x * PIX - 1, PY + 8 * g * PIX - 1, 5 * PIX + 2, min(12, 32 - 8 * g) * PIX + 2, 2,
                     outline=self.c["plus"], width=2)
        clocks = jobs // 16 * ROW_CLOCKS + jobs % 16 * JOB_CLOCKS
        self.counter("clock", f"{clocks:,}", f"of {OUT * ROW_CLOCKS:,}", f"{clocks / CLOCK_HZ * 1000:.2f} ms")
        return self.finish()

    def end(self):
        self.start("Done after 0.88 ms", "The small CPU next to the array, inside the same FPGA, needs about 67 seconds for this.")
        self.draw_picture()
        self.result_pictures(JOBS)
        self.counter("clock", f"{OUT * ROW_CLOCKS:,}", "", "at 48 MHz: 0.88 ms")
        return self.finish()


def storyboard():
    """Every frame: which scene, its settings, and how long it stays (in ms)."""
    frames = []
    for s in range(1, 17):                               # slow enough to follow one number
        frames += [("job", (s, 0), 100)] + [("job", (s, m), 50) for m in (0.25, 0.75)]
    frames += [("job", (s, 0), 80) for s in range(17, JOB_CLOCKS, 2)]
    frames += [("job", (JOB_CLOCKS - 1, 0), 80), ("job", (JOB_CLOCKS, 0), 900)]
    frames += [("fly", (t / 14,), 40) for t in range(15)]
    frames += [("fill", (n,), 60) for n in range(0, JOBS, 7)]
    frames += [("end", (), 3500)]
    return frames


def palette(c, picture):
    """A GIF has at most 256 colours for everything, so they are picked by hand. One is left for "nothing changed"."""
    def ramp(a, b, steps):
        return [mix(a, b, n / (steps - 1)) for n in range(steps)]
    colours = ramp(c["back"], c["text"], 14) + ramp(c["back"], c["soft"], 6) + [mix(c["line"], c["line"], 0)]
    colours += ramp(c["zero"], c["plus"], 28) + ramp(c["zero"], c["minus"], 28)
    colours += ramp(c["plus"], "#ffffff", 5)[1:] + ramp(c["minus"], "#ffffff", 5)[1:] + ramp(c["zero"], "#191919", 5)[1:]
    colours += [pixel_colour(v, channel) for channel in range(3) for v in range(0, 128, 14)]
    left = 255 - len(set(colours))
    photo = Image.fromarray(picture).quantize(left, method=Image.Quantize.MEDIANCUT).getpalette()[:3 * left]
    return np.array([v for colour in dict.fromkeys(colours) for v in colour] + photo, int).reshape(-1, 3)


def with_palette(im, colours, table={}):
    """Every pixel becomes the nearest palette colour. Pillow only does this roughly, and white has to stay white."""
    pixels = np.asarray(im).astype(int) @ (65536, 256, 1)
    for value in np.unique(pixels):
        if value not in table:
            table[value] = ((colours - (value >> 16, value >> 8 & 255, value & 255)) ** 2).sum(axis=1).argmin()
    keys = np.fromiter(sorted(table), int)
    index = np.array([table[k] for k in keys], np.uint8)[np.searchsorted(keys, pixels)]
    out = Image.frombytes("P", im.size, index.tobytes())
    out.putpalette(colours.astype(np.uint8).tobytes())
    return out


def draw_part(args):
    mode, trace, frames = args
    artist, colours = Artist(mode, *trace), palette(MODES[mode], trace[2])
    return [with_palette(getattr(artist, scene)(*settings), colours) for scene, settings, _ in frames]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", help="write a few frames to this file and stop")
    args = ap.parse_args()
    trace, frames = simulate(), storyboard()

    if args.sheet:
        few = [frames[n] for n in (0, 16, 36, 60, 80, len(frames) - 73, len(frames) - 40, len(frames) - 1)]
        sheet = Image.new("RGB", (4 * W, 4 * H))
        for row, mode in enumerate(MODES):
            for n, im in enumerate(draw_part((mode, trace, few))):
                sheet.paste(im, (n % 4 * W, (2 * row + n // 4) * H))
        sheet.save(args.sheet)
        return

    for mode in MODES:
        parts = [frames[n:n + 12] for n in range(0, len(frames), 12)]
        with cf.ProcessPoolExecutor() as pool:
            images = [im for part in pool.map(draw_part, [(mode, trace, p) for p in parts]) for im in part]
        file = HERE / f"array_{mode}.gif"
        images[0].save(file, save_all=True, append_images=images[1:], duration=[f[2] for f in frames], loop=0,
                       optimize=True, disposal=1)
        print(f"{file.name}: {len(images)} frames, {sum(f[2] for f in frames) / 1000:.1f} s, {file.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
