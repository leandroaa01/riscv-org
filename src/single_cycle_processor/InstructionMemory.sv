/***************************************************************************
* Copyright (c) 2022 Hariesh Anbalagan
* SPDX-License-Identifier: GPL-3.0-only
* 
* Module: InstructionMemory.sv
*
* Description:
*
* Temporiraly added module to test the instruction memory.
***************************************************************************/

module InstructionMemory
(
    output logic [31:0]   instruction_data_o,
    input  logic [31:0]   instruction_address_i
);

    logic [31:0]instruction [63:0];
    string program_file;

    // +IMEM=<arquivo> escolhe o programa sem recompilar; sem o argumento,
    // carrega o programa padrao abaixo.
    initial
    begin
        if (!$value$plusargs("IMEM=%s", program_file))
            program_file = "neural_alu_test.txt";
        $readmemh(program_file, instruction);
    end

    always_comb
    begin
        assign instruction_data_o = instruction[instruction_address_i[31:2]];
    end

endmodule
