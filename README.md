# Speeding up a CNN layer on a small FPGA

[![tests](https://github.com/Setazzz15/systolic-matrix-multiplier/actions/workflows/tests.yml/badge.svg)](https://github.com/Setazzz15/systolic-matrix-multiplier/actions/workflows/tests.yml)

**The goal:** A small CPU is very slow at running a neural network, because it does one multiplication after the
other. I had already trained a CNN, so I put a small RISC-V CPU into an FPGA and built a systolic array next to it. The
array should calculate the first layer of the CNN much faster than this CPU can, without making the network worse.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/animation/array_dark.gif">
  <img src="docs/animation/array_light.gif" alt="Animation of the 8 x 8 array: pixels move in from the left and weights from the top, 64 sums build up in 90 clocks, and after 448 of these jobs the 32 result pictures of a horse are finished, after 0.88 ms" width="100%">
</picture>

*This is my real design in simulation, clock by clock, with a CIFAR-10 picture and the weights that are on the board.*

**Did it work?** Yes, the array is about **76,000 times faster**. It's a direct comparison: the CPU and the array are
inside the same FPGA, run at the same clock and do the same calculation, the first layer for one image.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/graphs/cpu_against_array_dark.png">
  <img src="docs/graphs/cpu_against_array_light.png" alt="First CNN layer of one image inside the same FPGA at 48 MHz: small RISC-V CPU about 67 s, 8 x 8 systolic array 0.88 ms" width="720">
</picture>

| | Small RISC-V CPU | My 8 x 8 systolic array |
|---|---|---|
| Clock | 48 MHz | 48 MHz |
| Clocks for one image | about 3.2 billion | **42,168** |
| Time for one image | about 67 s | **0.88 ms** |
| Multiply-adds per second | about 28,000 | **about 2.1 billion** |

The difference is this big because the CPU is a very small one: it has no multiply instruction and gets every
instruction over the bus, so it needs about 1,700 clocks for every multiply-add. I measured it at 48 MHz on a small
part of the image and scaled that up to 67 s.

Both times are for the calculation only. Sending the results over the cable to my PC takes about 5 s per image. That
can be fixed later, see [Next steps](#next-steps).

**How do I know it's right?** I sent 1,000 real pictures through the design in simulation and compared all **25 million
results** with NumPy. Every single one is the same, and so are the 25,088 results that I got back from the real board. I
also tested the tests: I put 20 bugs into copies of the design, one at a time, and **all 20 were noticed**.

**Why isn't the network more accurate now?** Because it's still the same network. The FPGA doesn't train anything,
it only does the calculation. The network gets 70% of the CIFAR-10 test images right in PyTorch, and still 70% when
the first layer is calculated the way the FPGA does it. That's what I wanted: faster, and just as good.

**What is this good for?** Cameras, drones and sensors often only have a small chip and no PC. The CPU on it is often
too slow for a neural network, so a block like this does the heavy part. The chips for AI in data centers use the same
idea: Google's first TPU is built around a [systolic array with 65,536 multipliers](https://arxiv.org/abs/1704.04760).
Mine has 64, on a small Artix-7 board (Digilent Cmod A7-35T). It only does the first layer, and the rest of the
network runs on my PC.

## The network is just as good

The FPGA only works with integers, so pixels and weights are rounded to 8 bits. That could make the network worse, so
I checked it on all 10,000 CIFAR-10 test images:

| First layer calculated | Right on 10,000 test images |
|---|---|
| in PyTorch, floating point | 7,035 (70.35%) |
| on the PC with the same 8-bit sums as the FPGA | 7,041 (70.41%) |

Both give the same answer on 9,931 of the 10,000 images, and the 6 extra right ones are chance, not an improvement.
I did this check on the PC, because 10,000 images on the board would take about 14 hours.

## How I tested it

The FPGA has to calculate exactly the same sums as NumPy:

| Test | What it compares | Result |
|---|---|---|
| Real board | All 25,088 results of one test image (random pixels, the CNN's real weights) against NumPy | all the same |
| Real board | 3 real CIFAR-10 images, whole network against PyTorch | same answer for all 3 |
| Multiplier, simulation | 1,000 random matrix products in five array sizes against NumPy | all the same, always the exact number of clocks |
| conv1 engine, simulation | 10 images, also the one from the board and the largest possible sums | all 250,880 results the same |
| conv1 engine, simulation | 1,000 real CIFAR-10 test images against NumPy | all 25,088,000 results the same |
| The tests themselves | 20 bugs, put into a copy of the design one at a time | all 20 noticed |

The simulation needs exactly as many clocks as the real board: 42,168 per image.

All of these except the board and the CIFAR-10 images run again on GitHub after every push.

## Why I built this

A friend of mine did a project on matrix multiplication, and that got me interested. I had already made a CNN
earlier, and I wanted to see if I could speed it up.

I picked an FPGA because it can do a lot of steps in parallel, and I wanted to see for myself how much faster
that really is. What I like about this project is that the before and after are so clear: the same layer on the
same chip, once on a small CPU and once on the array.

I used a systolic array because it suits an FPGA well. Every cell only talks to its neighbours, so the wires stay
short and the layout is regular. The speed itself comes from 64 multipliers working at the same time, and at this
size other parallel layouts, like adder trees, could be just as good.

## How it works

The network is a small PyTorch CNN with two convolution layers and two linear layers, from my earlier project
[Adv_Attack](https://github.com/Setazzz15/Adv_Attack). The first layer runs on the FPGA and the rest on the PC. How the
training went is in [docs/details.md](docs/details.md#training-the-cnn).

```mermaid
flowchart LR
    PC[PC over USB serial] <--> UART
    CPU[PicoRV32<br/>RISC-V CPU] -->|AXI4-Lite| SC[SmartConnect]
    SC --> RAM[Block RAM, 64 KB<br/>program and data]
    SC --> UART[AXI UART Lite]
    SC --> MAT[AXIMatrix<br/>2 x 2 array, fed by the CPU]
    SC --> CONV[AXIConv<br/>conv1 engine]
    CONV --> A8[8 x 8 array, 64 PEs<br/>fed from its own block RAM]
```

Pixels enter the array from the left and weights from the top. Every processing element (`pe.sv`) multiplies
the two numbers it gets, adds the result to its own sum, and passes both numbers on to its neighbours.

Row `i` and column `i` start `i` clocks late. That way the right pixel always meets the right weight.

The 8 x 8 array works on 8 positions of the image and 8 filters at the same time. It reads 8 pixels in every
clock, but a block RAM can only read 2, so the image is stored 4 times. That's more than it needs: because of the
stagger, at most 3 of those 8 pixels are different, so 2 copies would be enough.

After 90 clocks all 64 sums are ready. They get copied out in one clock and are stored one by one, while the
array is already working on the next job.

## Step by step

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/graphs/time_per_step_dark.png">
  <img src="docs/graphs/time_per_step_light.png" alt="Time for the first CNN layer of one image: CPU alone 267 s, 2 x 2 array fed by the CPU 25 s, fed from block RAM 40.8 ms, at 48 MHz 10.2 ms, 8 x 8 array 0.88 ms" width="720">
</picture>

The first three steps ran at 12 MHz, the last two at 48 MHz. At 48 MHz the CPU alone needs 67 s and not 267 s, so
that's the number to compare the 0.88 ms with.

After step 3 the serial link was already the slowest part, but I wanted to see how fast the array itself can get.

1. **CPU alone, 267 s.** A PicoRV32 does the whole layer in software at 12 MHz. It has no multiply
   instruction, so every multiplication is a loop of shifts and adds. It can also be built with one, but I haven't
   measured that version.
2. **2 x 2 array, 25 s.** The array multiplies, but the CPU still brings every number over the bus. Out of
   48,300 clocks per job the array works for 78. The rest is waiting for the CPU.
3. **Fed from block RAM, 40.8 ms.** The image and the weights now sit in block RAM right next to the array,
   and a few counters work out which number each lane needs next. During a row the CPU only says start. Same 4
   multipliers as before, 619 times faster.
4. **48 MHz, 10.2 ms.** Timing had a lot of room at 12 MHz, so I made the clock 4 times faster.
5. **8 x 8 array, 0.88 ms.** 16 times more multipliers only made it 11.6 times faster, for three reasons:
   - A row has 28 positions. That's not a multiple of 8, so the array does 32 and throws 4 away.
   - The numbers have a longer way through the bigger array, 90 clocks per job and not 78.
   - Storing the last 64 results takes 66 more clocks per row.

   That's 45 multiply-adds per clock out of 64 possible, so the array is 70% busy. The 2 x 2 array was at 96%
   when it was fed from block RAM.

The last three times go from the start until the results are in the engine's own block RAM.

## What was hard

In the order I did it:

1. **Understanding the systolic array.** I first built a 2 x 2 array to understand how the numbers move
   (`systolic_2x2.sv`), and then scaling it up to N x N was pretty challenging too.
2. **Vivado.** Finding all the components and connecting the CPU, the memory and the UART was completely new to
   me, and pretty complicated.
3. **Connecting it to the real CNN.** This took me the longest. The array was fast, but with the CPU feeding it, it
   was waiting almost all the time (step 2 above). It needed its own way to get the right pixel and the right weight
   to every lane in every clock, without the CPU. That became the conv1 engine in step 3.

## Size and speed

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/graphs/chip_use_dark.png">
  <img src="docs/graphs/chip_use_light.png" alt="Chip use, 2 x 2 array against 8 x 8 array: LUTs 34% and 66%, flip-flops 26% and 37%, block RAMs 38% and 46%, DSP multipliers 0% and 0%" width="720">
</picture>

The old 2 x 2 array is still on the chip next to the 8 x 8 one, so that the old way can still be measured.

The clock is 48 MHz with 5.5 ns of slack, and Vivado estimates 0.31 W for the whole design. The reports are in
[`reports/`](reports), and [docs/details.md](docs/details.md) has the register maps, clock counts and timing.

## What's slow now

The calculation is not the slow part any more. The serial cable to my PC is. One image takes about 5 s in total, and
that's for every image, because each one has its own results to send back.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/graphs/where_the_time_goes_dark.png">
  <img src="docs/graphs/where_the_time_goes_light.png" alt="Time for every image: sending it 160 ms, computing 0.88 ms, getting the results back 4,927 ms" width="720">
</picture>

The board sends back 25,088 results of 4 bytes, about 100 KB per image, over a UART at 230,400 baud. Before that the
CPU copies every result over the bus, and I estimate about 0.1 s per image for that.

## Next steps

These are ideas, I haven't built them yet:

- **Send less over the cable.** With ReLU and pooling on the chip too, and 8-bit results, 16 times less would have to
  go back. I estimate about 0.5 s per image then, and not 5 s.
- **More layers on the chip.** The first layer is about a quarter of all the multiplications in the network. With all
  four layers on the chip, only 10 numbers per image would have to go back. But the last two layers have 412,160
  weights, and that's more than the chip's own memory can hold.
- **A faster clock.** The ten slowest paths in the design are all the reset of the PEs. The same signal also clears the
  sums after every job, so it goes to about 3,000 inputs. It's almost only wire delay, so the multipliers are not the
  limit yet.
- **Use the DSP blocks.** Vivado built all 64 multipliers out of LUTs, and the 90 DSP blocks of the chip are empty.
  Moving the multipliers there would free a big part of the logic.

## Run it

The tests need Verilator 5 and NumPy (Linux or WSL):

```
bash tb/run_verilator.sh        # the multiplier
bash tb/run_conv1_engine.sh     # the conv1 engine, add 2x2 for the first version
python3 tb/plant_bugs.py        # the 20 bugs, takes a few minutes
```

The CNN needs PyTorch, matplotlib and pyserial, the [Python version of CIFAR-10](https://www.cs.toronto.edu/~kriz/cifar.html) unpacked in
`host/Data`, and the trained network `model.pt` from
[Adv_Attack](https://github.com/Setazzz15/Adv_Attack) in `host/`:

```
cd host/fpga_conv1
python test_accuracy.py                 # the accuracy table above
python test_accuracy.py --export ../../cifar    # weights and 1,000 images for the simulation
bash ../../tb/run_conv1_engine.sh ../../cifar   # those 1,000 images through the conv1 engine
python compare_speed.py --emulate       # without --emulate it uses the real board
```

`python train_with_seed.py 1` in `host/` trains a new network. The graph in [docs/details.md](docs/details.md#training-the-cnn)
comes from there. It overwrites `model.pt`, so keep a copy of the first one.

For the board, open `Matrix_multiplier.xpr` in Vivado 2025.2 and add `ip_repo/` under Settings, IP, Repository.
Open the block design `matrix_soc`, then run Generate Output Products and Create HDL Wrapper on it, because those
files are not in the repository. Then source `soc/tcl/03_build.tcl` in the Tcl Console. It comes back right away, so
wait until the bitstream is done before you source `04_program.tcl`.

## Where things are

| Folder | What's in it |
|---|---|
| `Matrix_multiplier.srcs/sources_1/new/` | The SystemVerilog: `pe.sv`, `systolic_2x2.sv`, `Systolic_NxN.sv`, `systolic_controller.sv`, `AXIMatrix.sv`, `conv1_engine.sv`, `AXIConv.sv` |
| `tb/` | Tests against NumPy, and the script with the 20 bugs |
| `soc/` | Firmware, Vivado scripts, logs from the board, notes for every step, and the first 2 x 2 engine in `earlier/` |
| `host/` | PC side: the CNN, its training and the link to the board |
| `docs/` | Details, graphs, the training log, the accuracy results, and the script that makes the animation |
| `reports/` | Vivado's timing, size and power reports |

The CPU is [PicoRV32](https://github.com/YosysHQ/picorv32) by Claire Xenia Wolf (ISC licence). SmartConnect, the
block RAM parts, UART, clock and reset blocks are Xilinx IP.

## And my PC?

Beating my PC was not the goal, and the FPGA doesn't:

| | FPGA | PC (Intel Core i7-14700KF) |
|---|---|---|
| Clock | 48 MHz | 3,418 MHz |
| Time for one image | 0.88 ms | 0.085 ms |
| Clocks for one image | 42,168 | about 291,000 |

The PC is about 10 times faster at this layer, but its clock is 71 times faster. How I measured this is in
[docs/details.md](docs/details.md#compared-with-my-pc).
