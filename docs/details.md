# Details: interfaces, clock counts, timing and tests

The reference part of the project. The [README](../README.md) has the short version.

## The array

The array itself (`Systolic_NxN.sv`, shown for N = 2):

```
               b_in[0]       b_in[1]
                  |             |
                  v             v
  a_in[0] --> [ PE 0,0 ] --> [ PE 0,1 ]
                  |             |
                  v             v
  a_in[1] --> [ PE 1,0 ] --> [ PE 1,1 ]
```

Each processing element (`pe.sv`) registers its A input and passes it right, registers its
B input and passes it down, and adds `A * B` to its own 32-bit sum when both are valid.
`PE[i][j]` ends up holding `C[i][j]`.

`systolic_controller.sv` feeds the array. Row `i` and column `i` start `i` clocks after
row 0 and column 0, so term `k` of row `i` and term `k` of column `j` arrive at
`PE[i][j]` on the same clock, `k + i + j` clocks after the first term enters.

## Interface

### `systolic_controller` (the multiplier core)

| Port | Dir | Width | Meaning |
|---|---|---|---|
| `clk`, `rst` | in | 1 | Rising-edge clock, synchronous active-high reset |
| `start` | in | 1 | Starts a job when `busy` is 0 and `k_len` is legal. Ignored otherwise |
| `k_len` | in | `clog2(K_MAX+1)` | Terms per dot product, 1 to `K_MAX` |
| `A[N][K_MAX]` | in | 8, signed | Row operands. Latched on the accepting clock |
| `B[K_MAX][N]` | in | 8, signed | Column operands. Latched on the accepting clock |
| `busy` | out | 1 | High for the whole job |
| `done` | out | 1 | One-clock pulse when all N x N sums are final |
| `C[N][N]` | out | 32, signed | Results. Hold until the next accepted start or reset |

Parameters: `N` (array is N x N) and `K_MAX` (longest dot product, 75 here because one
5 x 5 x 3 convolution patch has 75 terms). The largest possible sum is
75 x 128 x 128 = 1,228,800, so a 32-bit accumulator cannot overflow.

### `AXIMatrix` (AXI4-Lite wrapper around a 2 x 2 controller, at `0x1000_0000`)

| Offset | Register | Access | Meaning |
|---|---|---|---|
| `0x00` | CONTROL | W | bit 0 = START |
| | | R | bit 0 = BUSY, bit 1 = DONE (stays set until the next START) |
| `0x04` | K_LEN | R/W | 1 to 75. Resets to 75 |
| `0x08` | TERM_INDEX | R/W | Which term the next TERM_DATA write goes to |
| `0x0C` | TERM_DATA | W | Bytes low to high: `A[0][k]`, `A[1][k]`, `B[k][0]`, `B[k][1]`. TERM_INDEX then increments |
| `0x10` to `0x1C` | C00, C01, C10, C11 | R | Signed 32-bit results |

Illegal writes (START while busy, K_LEN out of range, unknown address) return SLVERR.
`AXIConv` has its own map, described in [`soc/README_phase4.md`](../soc/README_phase4.md).

## Cycles per multiply

Latency is `K + 2N - 1` clocks from the clock that accepts `start` to the clock where
`done` is high: K clocks to feed the terms, `2(N - 1)` for the last term to reach the
bottom-right PE, and one to register the final sum. The testbench checks this exact
count on every job. A new job can start on the clock after `done`.

| Array | Job | Clocks | Time at 48 MHz |
|---|---|---|---|
| 2 x 2 | 2 x 2 times 2 x 2 (K = 2) | 5 | 104 ns |
| 2 x 2 | K = 75 (one conv patch, two filters) | 78 | 1.63 µs |
| 4 x 4 | 4 x 4 times 4 x 4 (K = 4) | 11 | 229 ns |
| 8 x 8 | 8 x 8 times 8 x 8 (K = 8) | 23 | 479 ns |
| 8 x 8 | K = 75 (eight conv patches, eight filters) | 90 | 1.88 µs |

Only the 2 x 2 and 8 x 8 arrays are built into the bitstream, and the 8 x 8 one always does K = 75. The 4 x 4 row and
the 8 x 8 row with K = 8 are from simulation.

Measured on the board, the array is not the bottleneck when the CPU feeds it. A K = 75
job through `AXIMatrix` takes 45,900 clocks, of which the array computes for 78. The
rest is about 600 clocks for each of the 75 operand words: the CPU gets its own instructions and the data over the
same bus before it can write the word. With the second firmware a job takes about 48,300 clocks. That is why
`conv1_engine` reads its operands straight from block RAM.

## Timing and resources

Vivado 2025.2, `xc7a35tcpg236-1`, whole design (`matrix_soc_wrapper`), routed.

| | Value | Source |
|---|---|---|
| Clock constraint | 48 MHz (20.833 ns), from the 12 MHz oscillator through an MMCM | `clk_wiz_0` |
| Worst setup slack | 5.520 ns, all constraints met | `reports/timing_summary_routed.rpt` |
| Fmax as placed | about 65 MHz, from 1 / (20.833 ns - 5.520 ns) | derived |
| Worst hold slack | 0.020 ns | same report |
| Critical path | Reset from `proc_sys_reset_0` to the PE registers of the 8 x 8 array: 14.3 ns, 96% of it routing, one LUT | same report |
| Total on-chip power | 0.310 W (estimate) | `reports/power_routed.rpt` |

The ten worst setup paths are all that reset net, so the limit today is reset fan-out and
not the multiply-add inside a PE.

| | LUTs | Flip-flops | Block RAM tiles | DSPs |
|---|---|---|---|---|
| **Whole design, placed** | **13,800** of 20,800 (66%) | **15,521** of 41,600 (37%) | **23** of 50 (46%) | **0** of 90 |
| `AXIConv`: 8 x 8 array, engine, RAMs (synthesis) | 7,345 | 5,445 | 7 | 0 |
| `AXIMatrix`: 2 x 2 array, controller, registers (synthesis) | 1,726 | 5,135 | 0 | 0 |
| PicoRV32 (synthesis) | 931 | 579 | 0 | 0 |

The placed total is from `reports/utilization_placed.rpt`. The per-block rows are from each block's own synthesis run, before optimization across
blocks, so they do not add up to the placed total. The remainder is SmartConnect, the
block RAM controller, the UART and reset logic. The 8 x 8-bit multipliers are built from
LUTs and carry chains; none were mapped to DSP blocks.

## How it was verified

**1. Random jobs against a NumPy reference** (`tb/`)

`tb/gen_vectors.py` picks operands, computes `A[:, :k] @ B[:k, :]` with NumPy and writes
operands and expected results to `tb/vectors/`. `tb/tb_systolic_controller.sv` loads them,
drives `systolic_controller`, and compares every result word. One run is 200 jobs for each
of N = 1, 2, 3, 4 and 8 (1,000 jobs), with K random from 1 to 75.

Checked on every job:

- all N x N results equal NumPy's
- `done` rises exactly `K + 2N - 1` clocks after the start is accepted, for one clock
- `busy` is high for the whole job and low with `done`
- operands are latched at start (the inputs are overwritten with random data one clock later)
- operands past `k_len` are ignored (they are random in every job)
- results hold while idle

Checked on a random subset: a start with an illegal `k_len` is ignored, a start while
busy is ignored, and a reset in the middle of a job clears everything and the rerun is
correct. About half the jobs start on the clock right after the previous `done`.

Directed jobs cover a true N x N product with the identity matrix, K = 1, and K = 75 with
all operands at -128 or +127 (the largest sums in both directions).

`tb/plant_bugs.py` checks the test itself. It puts 13 bugs into copies of the RTL, one at a time, and the
test has to report every one: unsigned multiply, valid ignored in the PE, 16-bit accumulator, `done` one
clock early, `done` one clock late, start accepted while busy, no `k_len` range check, operands not
latched, no stagger between lanes, sums not cleared at start, one term too many, reset leaving `busy` set,
and reversed B columns.

Run it:

```
python tb/gen_vectors.py                 # NumPy reference, add --seed N for other data
bash tb/run_verilator.sh                 # Verilator 5 on Linux or WSL
```

or in the Vivado Tcl Console:

```
source <path to this repo>/tb/run_xsim.tcl
```

Expected last line: `TB PASS: 1000 jobs matched the NumPy reference (N = 1, 2, 3, 4, 8).`
It passes in both Verilator 5.020 and the Vivado 2025.2 simulator.

**2. The whole conv1 engine** (`tb/tb_conv1_engine.sv`)

Loads weights and images, runs all 28 rows and compares all 25,088 results with NumPy. It also counts the
clocks: 1,506 per row for the 8 x 8 engine and 17,478 for the 2 x 2 one, the same numbers as on the board.
The first image is the one that ran on the real board, and `tb/gen_conv1_vectors.py` compares NumPy with
the answers the board sent back (`soc/logs/board_rows.bin`). The other images have the largest and
smallest possible sums, zeros and random numbers. 7 of the 20 bugs in `tb/plant_bugs.py` are for this test.

```
bash tb/run_conv1_engine.sh              # 8 x 8, the one on the board
bash tb/run_conv1_engine.sh 2x2          # the first version, soc/earlier/conv1_engine_2x2.sv
```

**3. Cycle-by-cycle test of the bare array** (`Matrix_multiplier.srcs/sim_1/new/systolic_NxN_test.sv`)

Drives `Systolic_NxN` directly for N = 1 to 4 and checks every PE's partial sum on every
clock, not only the final result.

**4. Full-system simulation** (`soc/sim/tb_matrix_soc.sv`)

Simulates the whole block design. The PicoRV32 runs the real firmware, and the testbench
decodes the UART pin and passes when the firmware's self-test reports success.

**5. On the board**

The firmware runs each test on the array and again in plain C on the CPU, and checks both
against values computed in Python. Captured from the board's serial port (`soc/logs/uart.txt`):

```
SMOKE C = [[22, 28], [9, 10]] PASS hw_cycles=3288 sw_cycles=9440
CONV1 C = [[-1512, -20605], [-1689, -20555]] PASS hw_cycles=45900 sw_cycles=868614
END ALL PASS
```

With the 8 x 8 engine, all 25,088 outputs of conv1 for one 32 x 32 image match the integer
reference and take 42,168 clocks, 0.88 ms at 48 MHz. Details and the comparison with the
CPU-only version are in [`soc/README_phase4.md`](../soc/README_phase4.md) and [`soc/README_phase5.md`](../soc/README_phase5.md).

The last run of `host/fpga_conv1/compare_speed.py` on the board used 3 real CIFAR-10 test images. All 3 predictions
were the same as in PyTorch and right (cat, ship, ship), and the largest difference in a conv1 output was 0.047,
which comes from rounding to 8 bits.

| | conv1 of one image |
|---|---|
| Engine, computing only | 878.5 us |
| Engine with sending the image and the results | 5.09 s |
| PC, PyTorch on an i7-14700KF | 85.1 us |

The accuracy on all 10,000 test images and the simulation with 1,000 of them are in [accuracy.txt](accuracy.txt).

## Compared with my PC

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="graphs/pc_comparison_dark.png">
  <img src="graphs/pc_comparison_light.png" alt="FPGA against PC. Clock speed: 48 MHz and 3,418 MHz. Time per image: 0.88 ms and 0.085 ms. Clocks per image: 42,168 and about 291,000" width="720">
</picture>

The PC is an Intel Core i7-14700KF running PyTorch, one image at a time, median of 200 runs. 3.4 GHz is its base
clock. It can go up to 5.6 GHz, which would be about 477,000 clocks. PyTorch can use several cores, calculates with
32-bit floating point instead of 8-bit integers, and a part of its time is overhead. The FPGA time doesn't include
the cable, so in practice the PC wins easily.

## Training the CNN

This was done on the PC, before the FPGA part. The FPGA only runs the finished network.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="graphs/training_dark.png">
  <img src="graphs/training_light.png" alt="Correct answers on the 10,000 CIFAR-10 test images during training: 10% at the start, 66% after 5,000 steps, 70.5% at the end" width="720">
</picture>

The network on the board gets **70.4%** of the 10,000 CIFAR-10 test images right. I only had a picture of its
training, so this graph is from running the same script again with a fixed seed. That second network ends at 70.5%.
From about step 5,500 on, the test result stays between 69.6% and 70.7%, while the training loss still falls until
about step 11,500. So it's overfitting, and the last 10,000 steps bring almost nothing. The numbers behind the graph are in
[training_log.txt](training_log.txt).
