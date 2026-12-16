
No modo gráfico:

```tcl
add wave /top/clk
add wave /top/reset
add wave -radix hexadecimal /top/instruction_address
add wave -radix hexadecimal /top/instruction_data
add wave /top/write_enable
add wave -radix hexadecimal /top/data_address
add wave -radix hexadecimal /top/write_data
```

Sinais internos do núcleo:

```tcl
add wave /top/PrCore/accelerator_load_enable
add wave /top/PrCore/accelerator_result
add wave /top/PrCore/reg_write_enable
add wave -radix hexadecimal /top/PrCore/reg_data
add wave -radix hexadecimal /top/PrCore/reg_source_1
add wave -radix hexadecimal /top/PrCore/reg_source_2
```

Sinais do acelerador:

```tcl
add wave /top/PrCore/neural_accelerator/load_second_pair
add wave -radix signed /top/PrCore/neural_accelerator/x1
add wave -radix signed /top/PrCore/neural_accelerator/w1
add wave -radix signed /top/PrCore/neural_accelerator/x2
add wave -radix signed /top/PrCore/neural_accelerator/w2
add wave -radix signed /top/PrCore/neural_accelerator/prod1
add wave -radix signed /top/PrCore/neural_accelerator/prod2
add wave -radix signed /top/PrCore/neural_accelerator/sum
add wave -radix signed /top/PrCore/neural_accelerator/y
```

Comandos:

```tcl
run -all
wave zoom full
```