#!/usr/bin/env bash
# Build and run tb_conv1_engine with Verilator 5 (Linux, WSL or GitHub Actions).
#   bash tb/run_conv1_engine.sh          the 8x8 engine that is on the board
#   bash tb/run_conv1_engine.sh 2x2      the first version with 4 PEs (soc/earlier/conv1_engine_2x2.sv)
#   bash tb/run_conv1_engine.sh folder   the 8x8 engine with your own w_q.bin and images_q.bin,
#                                        for example from host/fpga_conv1/test_accuracy.py --export
set -euo pipefail
TB_DIR="$(cd "$(dirname "$0")" && pwd)"
RTL_DIR="$TB_DIR/../Matrix_multiplier.srcs/sources_1/new"
ENGINE="$RTL_DIR/conv1_engine.sv"; NAME=8x8; CLOCKS=1506; CASES=10
INPUT=(--cases 10)
if [ "${1:-8x8}" = 2x2 ]; then
    ENGINE="$TB_DIR/../soc/earlier/conv1_engine_2x2.sv"; NAME=2x2; CLOCKS=17478; CASES=3
    INPUT=(--cases 3)
elif [ "${1:-8x8}" != 8x8 ]; then
    NAME=own; CASES=$(( $(wc -c < "$1/images_q.bin") / 3072 ))
    INPUT=(--weights "$1/w_q.bin" --images "$1/images_q.bin")
fi
WORK="$TB_DIR/verilator_work_conv1_$NAME"

python3 "$TB_DIR/gen_conv1_vectors.py" "${INPUT[@]}" --out "$WORK/vectors"

verilator --binary --timing -Wno-fatal --top-module tb_conv1_engine --Mdir "$WORK" -o tb_conv1_engine \
    "$RTL_DIR/pe.sv" "$RTL_DIR/Systolic_NxN.sv" "$ENGINE" "$TB_DIR/tb_conv1_engine.sv" \
    > "$WORK/build.log" 2>&1 || { cat "$WORK/build.log"; exit 1; }

"$WORK/tb_conv1_engine" +VEC_DIR="$WORK/vectors" +CASES="$CASES" +ROW_CLOCKS="$CLOCKS" | tee "$WORK/sim.log"
grep -q "^TB PASS" "$WORK/sim.log"
