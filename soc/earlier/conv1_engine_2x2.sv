`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// conv1_engine
//
// Computes one output row of a 5x5, 3-channel, 32-filter convolution (the first layer of
// Adv_Attack's Net) on the 2x2 systolic array, with NO processor in the data path.
//
// Why this exists
//   With AXIMatrix the CPU writes every operand over the AXI bus: 75 writes per job at
//   roughly 600 clocks each, while the array itself only needs 78 clocks. Here the image
//   and the weights sit in block RAM beside the array, and a few counters work out which
//   byte each lane needs next. One operand per lane per clock, so a job takes 78 clocks.
//
// What one "job" is (same as before)
//   The 4 PEs compute 2 image positions x 2 filters. A lanes carry pixels, B lanes weights:
//       A lane 0 = patch at column x0      B lane 0 = filter f0   (f0 = 2*fp)
//       A lane 1 = patch at column x0 + 1  B lane 1 = filter f0+1 (x0 = 2*xp)
//   Each dot product has 75 terms, in PyTorch's order: term = channel*25 + dy*5 + dx.
//   One start runs all 16 filter pairs x 14 column pairs = 224 jobs = one output row.
//
// Timing of one job, cycle s = 0..77
//   cycle s      : put read addresses on the RAMs for lane 0's term s and lane 1's term s-1
//   cycle s+1    : RAM outputs arrive at the array inputs (block RAM answers one clock later)
//   Lane 1 runs one term behind lane 0. That is the same stagger systolic_controller makes
//   with k = counter - i; here it falls out of a one-clock delay register.
//   The last product reaches the bottom-right PE at the end of cycle 77. In the next cycle
//   (which is already cycle 0 of the next job) the four sums are captured and the PEs cleared.
//////////////////////////////////////////////////////////////////////////////////
module conv1_engine (
    input  logic clk,
    input  logic rst,

    // Loading, done by the CPU while the engine is idle.
    input  logic        img_we,
    input  logic [11:0] img_waddr,   // {channel[1:0], row[4:0], col[4:0]}
    input  logic [7:0]  img_wdata,   // pixel, 0..127
    input  logic        wgt_we,
    input  logic [10:0] wgt_waddr,   // {filter_pair[3:0], term[6:0]}
    input  logic [15:0] wgt_wdata,   // {weight of filter 2p+1, weight of filter 2p}

    // Run one output row.
    input  logic        start,
    input  logic [4:0]  row,         // output row, 0..27
    output logic        busy,
    output logic        done,        // one-clock pulse when all 896 results are stored

    // Results of the last row: address {filter[4:0], col[4:0]}.
    input  logic [9:0]  res_raddr,
    output logic signed [31:0] res_rdata
);
    localparam int K        = 75;      // terms per dot product: 3 channels * 5 * 5
    localparam int LAST_S   = K + 2;   // 77: last cycle of a job (2 = travel to the bottom-right PE)
    localparam int LAST_XP  = 13;      // 14 column pairs cover output columns 0..27
    localparam int LAST_FP  = 15;      // 16 filter pairs cover filters 0..31

    // ------------------------------------------------------------------ job position
    logic        running;              // feeding jobs
    logic [6:0]  s;                    // cycle within the current job
    logic [1:0]  c;                    // channel of lane 0's term
    logic [2:0]  dy, dx;               // row / column inside the 5x5 window
    logic [1:0]  c_d;                  // the same three, one clock later: lane 1's term
    logic [2:0]  dy_d, dx_d;
    logic [3:0]  fp, xp;               // filter pair and column pair of the current job
    logic [4:0]  row_r;                // output row being computed

    // ------------------------------------------------------------------ image RAM
    // One true dual-port block RAM: two pixels can be read in the same clock, one per A lane.
    (* ram_style = "block" *) logic [7:0] img_mem [0:4095];
    logic [11:0] img_addr_a, img_addr_b;
    logic [7:0]  pix_a, pix_b;
    wire  [4:0]  x0 = {xp, 1'b0};

    // Pixel for patch (row_r, x0) at window offset (dy, dx) is image[c][row_r+dy][x0+dx].
    // Because the image is 32 wide and 32 tall, "times 32" and "times 1024" are just bit positions.
    assign img_addr_a = img_we ? img_waddr : {c,   row_r + 5'(dy),   x0 + 5'(dx)};
    assign img_addr_b =                      {c_d, row_r + 5'(dy_d), x0 + 5'd1 + 5'(dx_d)};

    always_ff @(posedge clk) begin
        if (img_we) img_mem[img_addr_a] <= img_wdata;
        pix_a <= img_mem[img_addr_a];
    end
    always_ff @(posedge clk) pix_b <= img_mem[img_addr_b];

    // ------------------------------------------------------------------ weight RAM
    // Each word holds the same term of two neighbouring filters, so one read feeds both B lanes.
    (* ram_style = "block" *) logic [15:0] wgt_mem [0:2047];
    logic [15:0] wq;
    logic [7:0]  w1_d;                 // filter 2p+1's weight, delayed one clock for lane 1
    always_ff @(posedge clk) begin
        if (wgt_we) wgt_mem[wgt_waddr] <= wgt_wdata;
        wq   <= wgt_mem[{fp, s}];
        w1_d <= wq[15:8];
    end

    // ------------------------------------------------------------------ the systolic array
    logic v0, v1;                      // "the RAM output this clock is a real term" for lane 0 / lane 1
    logic cap;                         // capture cycle: sums are final, read them and clear the PEs
    logic signed [7:0]  a_lane [0:1];
    logic signed [7:0]  b_lane [0:1];
    logic               lane_valid [0:1];
    logic signed [31:0] C [0:1][0:1];

    assign a_lane[0] = pix_a;          assign a_lane[1] = pix_b;
    assign b_lane[0] = wq[7:0];        assign b_lane[1] = w1_d;
    assign lane_valid[0] = v0;         assign lane_valid[1] = v1;

    Systolic_NxN #(.N(2)) array (
        .clk     (clk),
        .rst     (rst || cap),
        .a_in    (a_lane),
        .valid_a (lane_valid),
        .b_in    (b_lane),
        .valid_b (lane_valid),
        .PE      (C)
    );

    // ------------------------------------------------------------------ result RAM
    // C[i][j] pairs patch lane i with filter lane j. The four sums of a job are written
    // one per clock while the next job is already being fed.
    (* ram_style = "block" *) logic signed [31:0] res_mem [0:1023];
    logic signed [31:0] resq [0:3];
    logic [3:0] cap_fp, cap_xp;        // which job the captured sums belong to
    logic [2:0] wr_left;               // result words still to store
    logic [1:0] wr_idx;                // 0: C00, 1: C01, 2: C10, 3: C11
    logic       finishing;             // last job fed; waiting for its results to be stored

    // wr_idx[0] picks the filter of the pair, wr_idx[1] picks the column of the pair.
    wire [9:0] res_waddr = {cap_fp, wr_idx[0], cap_xp, wr_idx[1]};
    always_ff @(posedge clk) begin
        if (wr_left != 0) res_mem[res_waddr] <= resq[wr_idx];
        res_rdata <= res_mem[res_raddr];
    end

    // ------------------------------------------------------------------ control
    always_ff @(posedge clk) begin
        if (rst) begin
            running <= 1'b0;  busy <= 1'b0;  done <= 1'b0;  finishing <= 1'b0;
            cap <= 1'b0;  v0 <= 1'b0;  v1 <= 1'b0;  wr_left <= '0;  wr_idx <= '0;
            s <= '0;  c <= '0;  dy <= '0;  dx <= '0;  fp <= '0;  xp <= '0;
        end else begin
            done <= 1'b0;
            cap  <= 1'b0;

            // A lane-0 read is issued in cycles 0..74; its data is valid one clock later.
            // Lane 1 does the same one clock behind.
            v0 <= running && (s < K);
            v1 <= v0;
            c_d <= c;  dy_d <= dy;  dx_d <= dx;

            if (start && !busy) begin
                busy <= 1'b1;  running <= 1'b1;  row_r <= row;
                s <= '0;  c <= '0;  dy <= '0;  dx <= '0;  fp <= '0;  xp <= '0;
            end else if (running) begin
                if (s == LAST_S) begin
                    // Job finished feeding and draining: capture next clock, move to the next job.
                    cap <= 1'b1;  cap_fp <= fp;  cap_xp <= xp;
                    s <= '0;  c <= '0;  dy <= '0;  dx <= '0;
                    if (xp == LAST_XP) begin
                        xp <= '0;
                        if (fp == LAST_FP) begin running <= 1'b0; finishing <= 1'b1; end
                        else fp <= fp + 1'b1;
                    end else xp <= xp + 1'b1;
                end else begin
                    s <= s + 1'b1;
                    // Step through the window: dx fastest, then dy, then channel.
                    if (dx == 3'd4) begin
                        dx <= '0;
                        if (dy == 3'd4) begin dy <= '0; c <= c + 1'b1; end
                        else dy <= dy + 1'b1;
                    end else dx <= dx + 1'b1;
                end
            end

            if (cap) begin
                resq[0] <= C[0][0];  resq[1] <= C[0][1];
                resq[2] <= C[1][0];  resq[3] <= C[1][1];
                wr_left <= 3'd4;     wr_idx <= '0;
            end else if (wr_left != 0) begin
                wr_left <= wr_left - 1'b1;
                wr_idx  <= wr_idx + 1'b1;
            end else if (finishing) begin
                finishing <= 1'b0;  busy <= 1'b0;  done <= 1'b1;
            end
        end
    end
endmodule
