`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Writes down what happens inside the 8 x 8 array, for the animation in the README
// (docs/animation/make_animation.py). It runs the normal test, tb_conv1_engine, and only watches.
//
//   +TRACE=<file>   where to write
//   +TRACE_ROW=<n>  the image row whose jobs are written clock by clock
//
// Two kinds of lines:
//   clock <s> <filter group> <column group>   then for all 64 PEs: valid, pixel, weight, sum
//   sums  <row> <filter group> <column group> then the 64 finished sums of a job
//////////////////////////////////////////////////////////////////////////////////
module trace_conv1_engine;
    tb_conv1_engine tb ();

    int file, trace_row;
    string name;

    initial begin
        if (!$value$plusargs("TRACE=%s", name))          name = "trace.txt";
        if (!$value$plusargs("TRACE_ROW=%d", trace_row)) trace_row = 0;
        file = $fopen(name, "w");
    end

    // The testbench changes its inputs on the falling edge, so everything is stable just before the rising one.
    always @(posedge tb.clk) begin
        if (tb.dut.cap) begin
            $fwrite(file, "sums %0d %0d %0d", tb.dut.row_r, tb.dut.cap_fg, tb.dut.cap_xg);
            for (int i = 0; i < 8; i++)
                for (int j = 0; j < 8; j++) $fwrite(file, " %0d", tb.dut.C[i][j]);
            $fwrite(file, "\n");
        end
        if (tb.dut.running && int'(tb.dut.row_r) == trace_row) begin
            $fwrite(file, "clock %0d %0d %0d", tb.dut.s, tb.dut.fg, tb.dut.xg);
            for (int i = 0; i < 8; i++)
                for (int j = 0; j < 8; j++)
                    $fwrite(file, " %0d %0d %0d %0d", tb.dut.array.valid_a_next[i][j] && tb.dut.array.valid_b_next[i][j],
                            tb.dut.array.a_next[i][j], tb.dut.array.b_next[i][j], tb.dut.C[i][j]);
            $fwrite(file, "\n");
        end
    end
endmodule
