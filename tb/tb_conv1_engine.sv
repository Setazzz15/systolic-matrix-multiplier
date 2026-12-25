`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Test for the whole conv1_engine: image RAMs, weight RAMs, the array and the result RAM.
//
// gen_conv1_vectors.py makes the weights, the images and the right answers with NumPy.
// For every case this testbench loads both, runs all 28 rows and compares all 25,088 results.
// It also counts the clocks of every row, because that is the number that the speed in the
// README comes from. The first case is the image that ran on the real board.
//
//   +VEC_DIR=<folder>   where the three .bin files are
//   +CASES=<n>          how many cases are in them
//   +ROW_CLOCKS=<n>     clocks for one row: 1506 for the 8x8 engine, 17478 for the old 2x2 one
//
// Prints "TB PASS" or "TB FAIL" as its last line.
//////////////////////////////////////////////////////////////////////////////////
module tb_conv1_engine;
    localparam int FILTERS = 32, TERMS = 75, PIXELS = 3 * 32 * 32, OUT = 28;

    logic clk = 1'b0;
    always #5 clk = ~clk;

    logic rst = 1'b1;
    logic img_we = 1'b0, wgt_we = 1'b0, start = 1'b0;
    logic [11:0] img_waddr;
    logic [7:0]  img_wdata;
    logic [10:0] wgt_waddr;
    logic [15:0] wgt_wdata;
    logic [4:0]  row;
    logic busy, done;
    logic [9:0]  res_raddr;
    logic signed [31:0] res_rdata;

    conv1_engine dut (.*);

    logic [7:0]  weights  [0:FILTERS*TERMS-1];
    logic [7:0]  image    [0:PIXELS-1];
    logic [31:0] expected [0:OUT*FILTERS*OUT-1];

    int fw, fi, fe, cases, row_clocks, clocks, n;
    int errors = 0, checked = 0;
    string dir;

    initial begin
        if (!$value$plusargs("VEC_DIR=%s", dir))           dir = "vectors";
        if (!$value$plusargs("CASES=%d", cases))           cases = 10;
        if (!$value$plusargs("ROW_CLOCKS=%d", row_clocks)) row_clocks = 1506;
        fw = $fopen({dir, "/conv1_weights.bin"}, "rb");
        fi = $fopen({dir, "/conv1_images.bin"}, "rb");
        fe = $fopen({dir, "/conv1_expected.bin"}, "rb");
        if (fw == 0 || fi == 0 || fe == 0) begin
            $display("TB FAIL: no test files in %s. Run gen_conv1_vectors.py first.", dir);
            $finish;
        end

        repeat (4) @(negedge clk);
        rst = 1'b0;

        for (int c = 0; c < cases && errors == 0; c++) begin
            n = $fread(weights, fw);
            n += $fread(image, fi);
            n += $fread(expected, fe);
            if (n != FILTERS*TERMS + PIXELS + 4*OUT*FILTERS*OUT) begin
                errors++;
                $display("ERROR: the test files end in case %0d", c);
            end

            // load the image, one pixel per clock
            for (int p = 0; p < PIXELS; p++) begin
                img_we = 1'b1;  img_waddr = 12'(p);  img_wdata = image[p];
                @(negedge clk);
            end
            img_we = 1'b0;

            // load the weights, two filters per word
            for (int f = 0; f < FILTERS; f += 2)
                for (int k = 0; k < TERMS; k++) begin
                    wgt_we = 1'b1;
                    wgt_waddr = {4'(f / 2), 7'(k)};
                    wgt_wdata = {weights[(f+1)*TERMS + k], weights[f*TERMS + k]};
                    @(negedge clk);
                end
            wgt_we = 1'b0;

            for (int y = 0; y < OUT && errors < 10; y++) begin
                row = 5'(y);
                start = 1'b1;
                @(negedge clk);
                start = 1'b0;
                clocks = 0;
                while (busy && clocks < 100000) begin
                    clocks++;
                    @(negedge clk);
                end
                if (!done) begin
                    errors++;
                    $display("ERROR case %0d row %0d: done did not come together with the end of busy", c, y);
                end
                if (clocks != row_clocks) begin
                    errors++;
                    $display("ERROR case %0d row %0d: %0d clocks, expected %0d", c, y, clocks, row_clocks);
                end

                for (int f = 0; f < FILTERS; f++)
                    for (int x = 0; x < OUT; x++) begin
                        res_raddr = {5'(f), 5'(x)};
                        @(negedge clk);
                        checked++;
                        if (res_rdata !== $signed(expected[(y*FILTERS + f)*OUT + x])) begin
                            errors++;
                            if (errors < 10)
                                $display("ERROR case %0d row %0d filter %0d column %0d: %0d, NumPy says %0d",
                                         c, y, f, x, res_rdata, $signed(expected[(y*FILTERS + f)*OUT + x]));
                        end
                    end
            end
        end

        if (errors == 0)
            $display("TB PASS: %0d images, %0d results matched NumPy, %0d clocks per image.",
                     cases, checked, 28 * row_clocks);
        else
            $display("TB FAIL: %0d errors in %0d results.", errors, checked);
        $finish;
    end
endmodule
