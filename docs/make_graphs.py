"""Draws the graphs of the README, each one for GitHub's light and dark mode.

Every number is written here together with the file in this repository that it comes from.
Usage:  python docs/make_graphs.py      (needs matplotlib)
"""
import pathlib
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

DOCS = pathlib.Path(__file__).resolve().parent
MODES = {
    "light": dict(back="#ffffff", text="#191919", soft="#666666", grid="#e4e4e4", one="#257de0", two="#f47230"),
    "dark": dict(back="#0d1117", text="#efefef", soft="#9c9c9c", grid="#2b3138", one="#338ced", two="#e76624"),
}


def new_graph(c, title, note, height, left, bottom=0.38):
    fig, ax = plt.subplots(figsize=(8, height), facecolor=c["back"])
    fig.subplots_adjust(left=left, right=0.95, top=1 - 0.78 / height, bottom=bottom / height)
    ax.set_facecolor(c["back"])
    fig.text(0.02, 1 - 0.30 / height, title, color=c["text"], fontsize=13, fontweight="bold")
    fig.text(0.02, 1 - 0.55 / height, note, color=c["soft"], fontsize=9.5)
    for side in ax.spines.values():
        side.set_visible(False)
    ax.tick_params(length=0, colors=c["soft"], labelsize=9.5)
    ax.set_axisbelow(True)
    return fig, ax


def names_on_the_left(ax, c, names):
    ax.set_yticks(range(len(names)), names, color=c["text"], fontsize=10)
    ax.set_ylim(len(names) - 0.4, -0.6)


def cpu_against_array(c):
    # soc/logs/board_rows.bin, last row: the CPU needs 7,158,937 clocks for 1 of 16 filter pairs of 1 of 28 rows,
    # so 3.21 billion clocks or 66.8 s for the whole image at 48 MHz. The array needs 42,168 clocks.
    fig, ax = new_graph(c, "First CNN layer of one image: the CPU against the array",
                        "Both inside the same FPGA, at the same 48 MHz, with the same calculation.", 2.3, 0.21)
    cpu, array = 7158937 * 16 * 28 / 48e6, 42168 / 48e6
    ax.barh((0, 1), (cpu, array), height=0.42, color=(c["two"], c["one"]))
    for y, seconds, label in ((0, cpu, "about 67 s"), (1, array, "0.88 ms, too short to see here")):
        ax.annotate(label, (seconds, y), (6, 0), textcoords="offset points", va="center", color=c["text"],
                    fontsize=10.5, fontweight="bold")
    ax.set_xlim(0, 80)
    ax.set_xticks(range(0, 61, 20), [f"{t} s" for t in range(0, 61, 20)])
    ax.grid(axis="x", color=c["grid"], linewidth=1)
    names_on_the_left(ax, c, ["Small RISC-V CPU", "8 x 8 array"])
    return fig


def time_per_step(c):
    # soc/README_phase4.md and soc/README_phase5.md. The first two are measured on a part of the
    # image and scaled up, the last three on the whole image.
    steps = [("CPU alone\n12 MHz", 267, "267 s"),
             ("2 x 2 array, fed by the CPU\n12 MHz", 25.2, "25 s"),
             ("2 x 2 array, fed from block RAM\n12 MHz", 0.0408, "40.8 ms"),
             ("The same at\n48 MHz", 0.0102, "10.2 ms"),
             ("8 x 8 array\n48 MHz", 0.000878, "0.88 ms")]
    fig, ax = new_graph(c, "Time for the first CNN layer of one image, step by step",
                        "Measured on the board (the first two on a part of the image, then scaled up). Every grid line is 10 times more.", 4.2, 0.31)
    ax.set_xscale("log")
    ax.set_xlim(5e-5, 2500)
    ax.grid(axis="x", color=c["grid"], linewidth=1)
    ax.minorticks_off()
    ticks = {1e-4: "0.1 ms", 1e-3: "1 ms", 1e-2: "10 ms", 0.1: "0.1 s", 1: "1 s", 10: "10 s", 100: "100 s"}
    ax.set_xticks(list(ticks), list(ticks.values()))
    ax.plot([s[1] for s in steps], range(len(steps)), color=c["one"], linewidth=2, zorder=2)
    ax.scatter([s[1] for s in steps], range(len(steps)), s=95, color=c["one"], edgecolor=c["back"], linewidth=2, zorder=3)
    for y, (_, seconds, label) in enumerate(steps):
        ax.annotate(label, (seconds, y), (11, 0), textcoords="offset points", va="center", color=c["text"],
                    fontsize=10.5, fontweight="bold", zorder=4, bbox=dict(facecolor=c["back"], edgecolor="none", pad=1.5))
    names_on_the_left(ax, c, [s[0] for s in steps])
    return fig


def chip_use(c):
    # before: soc/README_phase4.md, now: reports/utilization_placed.rpt
    parts = [("LUTs", 7169, 13800, 20800), ("Flip-flops", 10635, 15521, 41600),
             ("Block RAMs", 19, 23, 50), ("DSP multipliers", 0, 0, 90)]
    fig, ax = new_graph(c, "How full the chip is",
                        "Whole design on the Artix-7 35T, in percent of what the chip has. From Vivado's reports.", 3.9, 0.17)
    ax.set_xlim(0, 100)
    ax.set_xticks(range(0, 101, 25), [f"{t}%" for t in range(0, 101, 25)])
    ax.grid(axis="x", color=c["grid"], linewidth=1)
    for y, (_, before, now, all_) in enumerate(parts):
        for value, dy, colour in ((before, -0.17, c["two"]), (now, 0.17, c["one"])):
            ax.barh(y + dy, 100 * value / all_, height=0.30, color=colour)
            ax.annotate(f"{100 * value / all_:.0f}%", (100 * value / all_, y + dy), (5, 0), textcoords="offset points",
                        va="center", color=c["text"], fontsize=10)
    names_on_the_left(ax, c, [p[0] for p in parts])
    handles = [plt.Rectangle((0, 0), 1, 1, color=c["two"]), plt.Rectangle((0, 0), 1, 1, color=c["one"])]
    ax.legend(handles, ["2 x 2 array", "8 x 8 array"], loc="lower right", frameon=False, labelcolor=c["text"], fontsize=10)
    return fig


def pc_comparison(c):
    # FPGA: soc/logs/07_board_test.log. PC: host/fpga_conv1/compare_speed.py on an i7-14700KF gave 85.1 us,
    # and Vivado's log on the same PC gives its clock as 3418 MHz. 85.1 us x 3418 MHz = 290,900 clocks.
    panels = [("Clock speed", (48, 3418), ("48 MHz", "3,418 MHz")),
              ("Time per image", (0.8785, 0.0851), ("0.88 ms", "0.085 ms")),
              ("Clocks per image", (42168, 290900), ("42,168", "about 291,000"))]
    height = 2.5
    fig, axes = plt.subplots(1, 3, figsize=(8, height), facecolor=c["back"])
    fig.subplots_adjust(left=0.08, right=0.97, top=0.56, bottom=0.08, wspace=0.12)
    fig.text(0.02, 1 - 0.30 / height, "The FPGA against my PC", color=c["text"], fontsize=13, fontweight="bold")
    fig.text(0.02, 1 - 0.55 / height, "First CNN layer of one image, computing only. Every part has its own scale.",
             color=c["soft"], fontsize=9.5)
    for ax, (name, values, labels) in zip(axes, panels):
        ax.set_facecolor(c["back"])
        ax.set_title(name, loc="left", color=c["text"], fontsize=10.5, pad=6)
        for side in ax.spines.values():
            side.set_visible(False)
        ax.set_xticks([])
        ax.tick_params(length=0)
        ax.barh((0, 1), values, height=0.42, color=(c["one"], c["two"]))
        for y, (value, label) in enumerate(zip(values, labels)):
            ax.annotate(label, (value, y), (5, 0), textcoords="offset points", va="center", color=c["text"], fontsize=10)
        ax.set_xlim(0, max(values) * 1.75)
        ax.set_ylim(1.5, -0.5)
        ax.set_yticks((0, 1), ("FPGA", "PC") if ax is axes[0] else ("", ""), color=c["text"], fontsize=10)
    return fig


def where_the_time_goes(c):
    # soc/logs/07_board_test.log: all 30 rows 5437 ms, minus the two slow-mode rows (191 and 319 ms),
    # and 160 ms for the image. Computing: 42,168 clocks at 48 MHz.
    parts = [("Sending the image", 160, "160 ms"), ("Computing", 0.8785, "0.88 ms"),
             ("Getting the results back", 5437 - 191 - 319, "4,927 ms")]
    fig, ax = new_graph(c, "Where the time goes, for every image",
                        "Measured on the board, all three happen for every image. The serial link runs at 230,400 baud.", 2.9, 0.26)
    ax.set_xlim(0, 5600)
    ax.set_xticks(range(0, 5001, 1000), [f"{t} s" for t in range(6)])
    ax.grid(axis="x", color=c["grid"], linewidth=1)
    for y, (_, ms, label) in enumerate(parts):
        ax.barh(y, ms, height=0.42, color=c["one"])
        ax.annotate(label, (ms, y), (6, 0), textcoords="offset points", va="center", color=c["text"],
                    fontsize=10.5, fontweight="bold")
    names_on_the_left(ax, c, [p[0] for p in parts])
    return fig


def training(c):
    # docs/training_log.txt: what host/cifar10_training.py printed
    log = (DOCS / "training_log.txt").read_text()
    points = [(int(i), 100 * (1 - float(e))) for i, e in re.findall(r"iter: (\d+)/\d+ .*?test_error: ([\d.]+)", log)]
    x, y = zip(*points)
    fig, ax = new_graph(c, "Training the CNN on CIFAR-10",
                        "Correct answers on the 10,000 test images, checked every 100 training steps.", 3.9, 0.09, 0.62)
    ax.set_xlim(0, 17000)
    ax.set_ylim(0, 80)
    ax.set_yticks(range(0, 81, 20), [f"{t}%" for t in range(0, 81, 20)])
    ax.set_xticks(range(0, 15001, 5000), ["0", "5,000", "10,000", "15,000"])
    ax.set_xlabel("Training steps (64 images each)", color=c["soft"], fontsize=9.5)
    ax.grid(axis="y", color=c["grid"], linewidth=1)
    for step in (5000, 10000):
        ax.axvline(step, color=c["soft"], linewidth=1.2, linestyle=(0, (5, 3)))
        ax.text(step + 150, 6, "learning rate\n10 times smaller", color=c["soft"], fontsize=9)
    ax.plot(x, y, color=c["one"], linewidth=2)
    ax.scatter(x[-1:], y[-1:], s=80, color=c["one"], edgecolor=c["back"], linewidth=2, zorder=3)
    ax.annotate(f"{y[-1]:.1f}%", (x[-1], y[-1]), (8, 0), textcoords="offset points", va="center", color=c["text"],
                fontsize=10.5, fontweight="bold")
    return fig


if __name__ == "__main__":
    for name, draw in dict(cpu_against_array=cpu_against_array, time_per_step=time_per_step, chip_use=chip_use,
                           pc_comparison=pc_comparison,
                           where_the_time_goes=where_the_time_goes, training=training).items():
        for mode, colours in MODES.items():
            fig = draw(colours)
            fig.savefig(DOCS / "graphs" / f"{name}_{mode}.png", dpi=180, facecolor=colours["back"])
            plt.close(fig)
        print("drew", name)
