#!/usr/bin/env python3
"""Check the tests themselves: put one bug into a copy of the design and see if a test notices it.

13 bugs go into the multiplier (tb_systolic_controller) and 7 into the conv1 engine
(tb_conv1_engine). First both tests run on the real design, where they have to pass.
The files in the project are never changed, every bug gets its own temporary folder.

Usage:  python tb/plant_bugs.py            all of them, a few minutes (needs Verilator 5)
        python tb/plant_bugs.py latch      only the bugs with this word in their name
"""
import concurrent.futures as cf
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

TB = pathlib.Path(__file__).resolve().parent
RTL = TB.parent / "Matrix_multiplier.srcs" / "sources_1" / "new"
PE, CTRL, ENGINE = "pe.sv", "systolic_controller.sv", "conv1_engine.sv"

# (test, name, file, the original text, the text with the bug)
BUGS = [
    ("multiplier", "unsigned multiply", PE,
     "sum_out + A_in * B_in", "sum_out + $unsigned(A_in) * $unsigned(B_in)"),
    ("multiplier", "PE ignores valid", PE,
     "if (valid_a && valid_b)", "if (1'b1)"),
    ("multiplier", "sum only 16 bits wide", PE,
     "sum_out <= sum_out + A_in * B_in", "sum_out <= 32'(signed'(16'(sum_out + A_in * B_in)))"),
    ("multiplier", "done one clock early", CTRL,
     "int'(counter) == int'(k_active) + DRAIN_STEPS", "int'(counter) == int'(k_active) + DRAIN_STEPS - 1"),
    ("multiplier", "done one clock late", CTRL,
     "int'(counter) == int'(k_active) + DRAIN_STEPS", "int'(counter) == int'(k_active) + DRAIN_STEPS + 1"),
    ("multiplier", "start accepted while busy", CTRL,
     "start && !busy &&", "start &&"),
    ("multiplier", "no check of k_len", CTRL,
     " && (k_len >= 1) && (k_len <= K_MAX)", ""),
    ("multiplier", "operands not latched", CTRL,
     "a_lane[i]     <= a_reg[i][k];", "a_lane[i]     <= A[i][k];"),
    ("multiplier", "no stagger between lanes", CTRL,
     "k = int'(counter) - i;", "k = int'(counter);"),
    ("multiplier", "sums not cleared at start", CTRL,
     "assign array_rst    = rst || accept_start;", "assign array_rst    = rst;"),
    ("multiplier", "one term too many", CTRL,
     "k < int'(k_active)", "k <= int'(k_active) && k < K_MAX"),
    ("multiplier", "reset leaves busy on", CTRL,
     "        if (rst) begin\n            busy       <= 1'b0;", "        if (rst) begin"),
    ("multiplier", "B columns reversed", CTRL,
     "b_lane[i]     <= b_reg[k][i];", "b_lane[i]     <= b_reg[k][N-1-i];"),

    ("engine", "weights not delayed", ENGINE,
     "conv1_delay #(.W(8), .D(j))", "conv1_delay #(.W(8), .D(0))"),
    ("engine", "two filters swapped", ENGINE,
     "wq[j/2][8*(j%2) +: 8]", "wq[j/2][8*(1-j%2) +: 8]"),
    ("engine", "image row not added", ENGINE,
     "row_r + 5'(coord[i][5:3])", "5'(coord[i][5:3])"),
    ("engine", "PEs not cleared between jobs", ENGINE,
     ".rst     (rst || cap),", ".rst     (rst),"),
    ("engine", "sums captured one clock early", ENGINE,
     "localparam int LAST_S  = K + 2 * N - 2;", "localparam int LAST_S  = K + 2 * N - 3;"),
    ("engine", "row and column of a result swapped", ENGINE,
     "{5'({cap_fg, wr_idx[LW-1:0]}), 5'({cap_xg, wr_idx[2*LW-1:LW]})}",
     "{5'({cap_xg, wr_idx[2*LW-1:LW]}), 5'({cap_fg, wr_idx[LW-1:0]})}"),
    ("engine", "done before the last results are stored", ENGINE,
     "running <= 1'b0; finishing <= 1'b1; end", "running <= 1'b0; busy <= 1'b0; done <= 1'b1; end"),
]

TESTS = {
    "multiplier": ("tb_systolic_controller", [PE, "Systolic_NxN.sv", CTRL], ["gen_vectors.py"], []),
    "engine": ("tb_conv1_engine", [PE, "Systolic_NxN.sv", ENGINE], ["gen_conv1_vectors.py", "--cases", "2"], ["+CASES=2"]),
}


def run(test, vectors, change=None):
    """Build and run one test. Returns the last line it printed."""
    top, files, _, options = TESTS[test]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        for name in files:
            shutil.copy(RTL / name, tmp / name)
        if change:
            name, old, new = change
            text = (tmp / name).read_text()
            if text.count(old) != 1:
                return f"the text to change is {text.count(old)} times in {name}, it has to be there once"
            (tmp / name).write_text(text.replace(old, new))
        build = subprocess.run(["verilator", "--binary", "--timing", "-Wno-fatal", "--top-module", top,
                                "--Mdir", str(tmp / "obj"), "-o", "sim", *[str(tmp / f) for f in files],
                                str(TB / f"{top}.sv")], capture_output=True, text=True)
        if build.returncode:
            return "does not compile: " + build.stderr[-300:]
        sim = subprocess.run([str(tmp / "obj" / "sim"), f"+VEC_DIR={vectors}", *options],
                             capture_output=True, text=True)
        results = [line for line in sim.stdout.splitlines() if line.startswith("TB ")]
        return results[-1] if results else "the simulation ended without a result"


def main():
    word = sys.argv[1] if len(sys.argv) > 1 else ""
    with tempfile.TemporaryDirectory() as vectors, cf.ThreadPoolExecutor(os.cpu_count()) as pool:
        for _, _, make, _ in TESTS.values():
            subprocess.run([sys.executable, str(TB / make[0]), *make[1:], "--out", vectors],
                           check=True, stdout=subprocess.DEVNULL)
        for test, line in zip(TESTS, pool.map(lambda t: run(t, vectors), TESTS)):
            print(f"no bug, {test}: {line}")
            if not line.startswith("TB PASS"):
                sys.exit("The design without a bug has to pass first.")

        bugs = [b for b in BUGS if word in b[1]]
        lines = pool.map(lambda b: run(b[0], vectors, b[2:]), bugs)
        noticed = 0
        for (test, name, *_), line in zip(bugs, lines):
            ok = line.startswith("TB FAIL")
            noticed += ok
            print(f"{'noticed' if ok else 'MISSED '}  {test:10s}  {name:40s}  {line}", flush=True)
    print(f"{noticed} of {len(bugs)} bugs noticed")
    sys.exit(noticed != len(bugs))


if __name__ == "__main__":
    main()
