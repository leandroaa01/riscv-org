`timescale 1ns/1ps

/***************************************************************************
* Module: neural_accelerator_tb.sv
*
* Description:
*
* Testbench unitario e autoverificavel do NeuralAccelerator, sem o nucleo
* RISC-V. Valida a aritmetica do neuronio (dois produtos 8x8 com sinal,
* soma em 32 bits e ReLU) e o protocolo de carga com alternancia de pares.
*
* Grupos de teste:
*   1. Estado apos reset
*   2. Vetores dirigidos (casos de borda e exemplos do relatorio)
*   3. Alternancia dos pares e retencao com load_enable = 0
*   4. Varredura exaustiva do primeiro par (65 536 combinacoes) com o
*      segundo par fixo em tres valores diferentes
*   5. Vetores aleatorios
*   6. Reset assincrono no meio de uma sequencia
*
* Execucao (ModelSim/Questa):
*   vlog -work work -sv src/single_cycle_processor/risc_v_32_i_pkg.sv \
*        src/single_cycle_processor/NeuralAccelerator.sv tb/neural_accelerator_tb.sv
*   vsim -c work.neural_accelerator_tb -do "run -all; quit -f"
***************************************************************************/

module neural_accelerator_tb;

    localparam int RANDOM_VECTORS = 20000;

    logic              clk;
    logic              reset;
    logic              load_enable;
    logic signed [7:0] operand_a;
    logic signed [7:0] operand_b;
    logic signed [31:0] y;

    int check_count;
    int error_count;

    NeuralAccelerator dut
    (
        .clk_i          (clk),
        .reset_i        (reset),
        .load_enable_i  (load_enable),
        .operand_a_i    (operand_a),
        .operand_b_i    (operand_b),
        .y              (y)
    );

    always #5 clk = ~clk;

    // Modelo de referencia: y = max(0, x1*w1 + x2*w2), em inteiros de 32 bits.
    function automatic int neuron_sum(input int x1, input int w1, input int x2, input int w2);
        return x1 * w1 + x2 * w2;
    endfunction

    function automatic int relu(input int value);
        return (value < 0) ? 0 : value;
    endfunction

    // Aplica um par na borda de descida para que ele seja registrado na
    // proxima borda de subida, como ocorre dentro do nucleo monociclo.
    task automatic load_pair(input int a, input int b);
        begin
            @(negedge clk);
            operand_a   = a[7:0];
            operand_b   = b[7:0];
            load_enable = 1'b1;
            @(negedge clk);
            load_enable = 1'b0;
            operand_a   = 8'sh00;
            operand_b   = 8'sh00;
        end
    endtask

    task automatic expect_output(input string name, input int expected_sum);
        int expected_y;
        begin
            #1;
            check_count++;
            expected_y = relu(expected_sum);
            if (y !== expected_y || dut.sum !== expected_sum)
            begin
                error_count++;
                if (error_count <= 20)
                    $display("MISMATCH %s: sum esperado %0d obtido %0d | y esperado %0d obtido %0d",
                             name, expected_sum, dut.sum, expected_y, y);
            end
        end
    endtask

    task automatic run_vector(input string name, input int x1, input int w1, input int x2, input int w2);
        begin
            load_pair(x1, w1);
            load_pair(x2, w2);
            expect_output(name, neuron_sum(x1, w1, x2, w2));
        end
    endtask

    initial
    begin
        int x1, w1, x2, w2, k, seed, random_word;
        int fixed_x2 [3];
        int fixed_w2 [3];

        clk         = 1'b0;
        reset       = 1'b1;
        load_enable = 1'b0;
        operand_a   = 8'sh00;
        operand_b   = 8'sh00;
        check_count = 0;
        error_count = 0;

        repeat (2) @(posedge clk);
        #1 reset = 1'b0;

        // 1. Estado apos reset -------------------------------------------
        expect_output("reset", 0);
        if (dut.load_second_pair !== 1'b0)
        begin
            error_count++;
            $display("MISMATCH reset: load_second_pair deveria ser 0");
        end

        // 2. Vetores dirigidos -------------------------------------------
        run_vector("exemplo 5*3 + 4*(-2)",         5,    3,    4,   -2);  //  7
        run_vector("negativo -5*4 + 2*(-3)",      -5,    4,    2,   -3);  // -26 -> 0
        run_vector("zero 0*7 + 4*0",               0,    7,    4,    0);  //  0
        run_vector("positivo 7*8 + (-3)*(-2)",     7,    8,   -3,   -2);  //  62
        run_vector("maximo 127*127 + 127*127",   127,  127,  127,  127);  //  32258
        run_vector("minimo (-128)^2 + (-128)^2", -128, -128, -128, -128); //  32768 (> 16 bits)
        run_vector("misto -128*127 + 127*-128",  -128,  127,  127, -128); // -32512 -> 0
        run_vector("fronteira 1*(-1) + 1*1",       1,   -1,    1,    1);  //  0
        run_vector("menor positivo (-1)*(-1)",    -1,   -1,    0,    0);  //  1
        run_vector("menor negativo 1*(-1)",        1,   -1,    0,    0);  // -1 -> 0
        run_vector("parcelas que se anulam",      64,    2, -128,    1);  //  0
        run_vector("exemplo do estudo 3*4+2*(-10)", 3,   4,    2,  -10);  // -8 -> 0

        // 3. Alternancia e retencao ---------------------------------------
        run_vector("base alternancia", 2, 3, 4, 5);              // 6 + 20 = 26
        load_pair(10, 10);                                       // 3a carga -> par 1
        expect_output("3a carga substitui o par 1", 100 + 20);
        load_pair(-1, 1);                                        // 4a carga -> par 2
        expect_output("4a carga substitui o par 2", 100 - 1);
        @(negedge clk);
        operand_a = 8'sd99;                                      // muda as entradas
        operand_b = 8'sd99;                                      // sem habilitar a carga
        repeat (3) @(negedge clk);
        expect_output("load_enable=0 preserva o estado", 99);
        load_pair(6, 7);                                         // carga isolada -> par 1
        expect_output("carga isolada so troca o par 1", 42 - 1);

        // 4. Varredura exaustiva do primeiro par --------------------------
        // A proxima carga vai para o par 2; uma carga de alinhamento deixa
        // o ponteiro no par 1 antes da varredura.
        load_pair(0, 0);
        fixed_x2[0] = 0;    fixed_w2[0] = 0;
        fixed_x2[1] = -128; fixed_w2[1] = 127;
        fixed_x2[2] = 127;  fixed_w2[2] = 127;
        for (k = 0; k < 3; k++)
        begin
            for (x1 = -128; x1 <= 127; x1++)
            begin
                for (w1 = -128; w1 <= 127; w1++)
                begin
                    run_vector("varredura", x1, w1, fixed_x2[k], fixed_w2[k]);
                end
            end
        end

        // 5. Vetores aleatorios ------------------------------------------
        seed = 2026;  // semente fixa: a sequencia e reproduzivel
        for (k = 0; k < RANDOM_VECTORS; k++)
        begin
            random_word = $random(seed);
            x1 = $signed(random_word[7:0]);
            w1 = $signed(random_word[15:8]);
            x2 = $signed(random_word[23:16]);
            w2 = $signed(random_word[31:24]);
            run_vector("aleatorio", x1, w1, x2, w2);
        end

        // 6. Reset assincrono no meio de uma sequencia --------------------
        load_pair(9, 9);                                         // so o par 1
        #2 reset = 1'b1;
        #2 reset = 1'b0;
        expect_output("reset zera os pares", 0);
        if (dut.load_second_pair !== 1'b0)
        begin
            error_count++;
            $display("MISMATCH reset: ponteiro de par nao voltou ao par 1");
        end
        run_vector("primeira carga apos reset vai para o par 1", 3, 3, 1, 1); // 10

        $display("neural_accelerator_tb: %0d verificacoes, %0d erros", check_count, error_count);
        if (error_count == 0)
            $display("neural_accelerator_tb TEST: PASS");
        else
            $display("neural_accelerator_tb TEST: FAIL");
        $finish(error_count != 0);
    end

endmodule
