#!/usr/bin/env python3
"""Modelo de referencia e gerador dos testes do miniacelerador neural.

O script tem duas funcoes:

1. Montar os programas de teste novos (assembly -> hexadecimal) e gerar o
   arquivo de resultados esperados de cada um, no formato lido por tb/top.sv.
2. Executar um modelo de referencia, no nivel da ISA, de qualquer programa
   hexadecimal do repositorio e comparar o estado final com o arquivo
   expected/<teste>_expected.txt correspondente.

O modelo reproduz apenas o que o nucleo monociclo implementa e que os testes
usam: addi, instrucoes R (base e customizadas da Unidade 2), sw e as
instrucoes custom-0 acc_load/acc_exec. A memoria de dados usa o endereco como
indice de palavra, como DataMemory.sv.

Uso:
    python3 scripts/neural_tests.py generate   # reescreve programas e expected
    python3 scripts/neural_tests.py check      # confere todos os testes neurais
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MASK32 = 0xFFFFFFFF
MAX_TESTBENCH_CYCLES = 50  # limite do laco principal de tb/top.sv
IMEM_WORDS = 64            # tamanho de InstructionMemory.sv


# ---------------------------------------------------------------------------
# Montador minimo
# ---------------------------------------------------------------------------

def _r(funct7, rs2, rs1, funct3, rd, opcode):
    return ((funct7 << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12)
            | (rd << 7) | opcode) & MASK32


def addi(rd, rs1, imm):
    assert -2048 <= imm <= 2047, imm
    return (((imm & 0xFFF) << 20) | (rs1 << 15) | (0 << 12) | (rd << 7) | 0x13) & MASK32


def add(rd, rs1, rs2):
    return _r(0x00, rs2, rs1, 0b000, rd, 0x33)


def sub(rd, rs1, rs2):
    return _r(0x20, rs2, rs1, 0b000, rd, 0x33)


def mul(rd, rs1, rs2):   # Unidade 2: {funct7[5], funct3} = 1010
    return _r(0x20, rs2, rs1, 0b010, rd, 0x33)


def max_(rd, rs1, rs2):  # Unidade 2: 1001
    return _r(0x20, rs2, rs1, 0b001, rd, 0x33)


def mac(rd, rs1, rs2):   # Unidade 2: 1011, rd = rd + rs1*rs2
    return _r(0x20, rs2, rs1, 0b011, rd, 0x33)


def sign(rd, rs1):       # Unidade 2: 1100, rs2 = x0
    return _r(0x20, 0, rs1, 0b100, rd, 0x33)


def sw(rs2, offset, rs1):
    assert -2048 <= offset <= 2047
    imm = offset & 0xFFF
    return (((imm >> 5) << 25) | (rs2 << 20) | (rs1 << 15) | (0b010 << 12)
            | ((imm & 0x1F) << 7) | 0x23) & MASK32


def custom0(funct3, rd=0, rs1=0, rs2=0):
    return _r(0x00, rs2, rs1, funct3, rd, 0x0B)


def acc_load(rs1, rs2):
    return custom0(0b000, 0, rs1, rs2)


def acc_exec(rd):
    return custom0(0b001, rd, 0, 0)


# ---------------------------------------------------------------------------
# Modelo de referencia (nivel ISA, um ciclo por instrucao)
# ---------------------------------------------------------------------------

def s32(v):
    v &= MASK32
    return v - (1 << 32) if v & 0x80000000 else v


def s8(v):
    v &= 0xFF
    return v - 256 if v & 0x80 else v


class Accelerator:
    """Espelho de NeuralAccelerator.sv."""

    def __init__(self):
        self.x1 = self.w1 = self.x2 = self.w2 = 0
        self.load_second_pair = False

    def load(self, a, b):
        if self.load_second_pair:
            self.x2, self.w2 = s8(a), s8(b)
        else:
            self.x1, self.w1 = s8(a), s8(b)
        self.load_second_pair = not self.load_second_pair

    @property
    def sum(self):
        return self.x1 * self.w1 + self.x2 * self.w2

    @property
    def y(self):
        return max(0, self.sum) & MASK32


def run(words, initial_memory):
    regs = [None] * 32          # None = nunca escrito (X na simulacao)
    regs[0] = 0
    mem = list(initial_memory)
    acc = Accelerator()
    stores = []                 # (ciclo, endereco, dado)

    def rd_val(i):
        if i == 0:
            return 0
        if regs[i] is None:
            raise ValueError(f"leitura de x{i} antes de qualquer escrita")
        return regs[i]

    for cycle, w in enumerate(words, start=1):
        op = w & 0x7F
        rd = (w >> 7) & 0x1F
        f3 = (w >> 12) & 0x7
        rs1 = (w >> 15) & 0x1F
        rs2 = (w >> 20) & 0x1F
        f7b5 = (w >> 30) & 1
        result = None

        if op == 0x13 and f3 == 0:                       # addi
            imm = s32(w) >> 20
            result = rd_val(rs1) + imm
        elif op == 0x33:                                 # R
            a, b = rd_val(rs1), rd_val(rs2)
            code = (f7b5 << 3) | f3
            if code == 0b0000:
                result = a + b
            elif code == 0b1000:
                result = a - b
            elif code == 0b0100:
                result = a ^ b
            elif code == 0b0110:
                result = a | b
            elif code == 0b0111:
                result = a & b
            elif code == 0b1010:                         # mul
                result = a * b
            elif code == 0b1001:                         # max (com sinal)
                result = a if s32(a) > s32(b) else b
            elif code == 0b1011:                         # mac
                result = rd_val(rd) + a * b
            elif code == 0b1100:                         # sign
                result = -1 if s32(a) < 0 else (0 if s32(a) == 0 else 1)
            else:
                raise NotImplementedError(f"R {code:04b} em {w:08X}")
        elif op == 0x23 and f3 == 0b010:                 # sw
            imm = (s32(w) >> 25 << 5) | ((w >> 7) & 0x1F)
            addr = (rd_val(rs1) + imm) & MASK32
            data = rd_val(rs2) & MASK32
            mem[addr] = data
            stores.append((cycle, addr, data))
        elif op == 0x0B:                                 # custom-0
            if f3 == 0b000:
                acc.load(rd_val(rs1), rd_val(rs2))
            elif f3 == 0b001:
                result = acc.y
            # outros funct3: nenhum efeito (decode de CoreControlUnit.sv)
        else:
            raise NotImplementedError(f"opcode {op:07b} em {w:08X}")

        if result is not None and rd != 0:
            regs[rd] = result & MASK32

    return regs, mem, stores


def read_hex(path):
    return [int(t, 16) for t in path.read_text().split()]


def initial_memory():
    words = read_hex(ROOT / "Data_Memory_Load.txt")
    return words + [0] * (64 - len(words))


def parse_expected(path):
    regs, mems, complete = {}, {}, None
    for line in path.read_text().split("\n"):
        parts = line.split()
        if len(parts) != 3:
            continue
        kind, idx, val = parts[0], int(parts[1]), int(parts[2], 16)
        if kind == "REGISTER":
            regs[idx] = val
        elif kind == "MEMORY":
            mems[idx] = val
        elif kind == "COMPLETE":
            complete = (idx, val)
    return regs, mems, complete


def completion_cycle(stores, complete):
    """Ciclo em que tb/top.sv detecta o store de conclusao."""
    for cycle, addr, data in stores:
        if (addr, data) == complete:
            return cycle
    return None


def check(name, program_file):
    words = read_hex(ROOT / program_file)
    regs, mem, stores = run(words, initial_memory())
    exp_regs, exp_mems, complete = parse_expected(ROOT / "expected" / f"{name}_expected.txt")
    errors = []
    for i, v in exp_regs.items():
        if regs[i] is None or regs[i] != v:
            errors.append(f"x{i}: esperado {v:08x}, modelo {regs[i]}")
    for i, v in exp_mems.items():
        if mem[i] != v:
            errors.append(f"MEM[{i}]: esperado {v:08x}, modelo {mem[i]:08x}")
    cyc = completion_cycle(stores, complete)
    if cyc is None:
        errors.append("store de conclusao nunca ocorre")
    elif cyc >= MAX_TESTBENCH_CYCLES:
        errors.append(f"conclusao no ciclo {cyc}, acima do limite do testbench")
    status = "OK" if not errors else "ERRO"
    print(f"{name:24s} {len(words):3d} instrucoes  conclusao no ciclo {cyc}  {status}")
    for e in errors:
        print("   ", e)
    return not errors


# ---------------------------------------------------------------------------
# Programas novos
# ---------------------------------------------------------------------------

def li(rd, v):
    return addi(rd, 0, v)


def program_edge():
    """Limites do intervalo signed de 8 bits e a fronteira da ReLU."""
    p = []
    p += [li(1, 127), li(2, 127), acc_load(1, 2), acc_load(1, 2), acc_exec(5), sw(5, 0, 0)]
    # (127*127) + (127*127) = 32258
    p += [li(3, -128), acc_load(3, 3), acc_load(3, 3), acc_exec(6), sw(6, 1, 0)]
    # (-128*-128) + (-128*-128) = 32768: nao cabe em 16 bits com sinal
    p += [acc_load(3, 1), acc_load(1, 3), acc_exec(7), sw(7, 2, 0)]
    # (-128*127) + (127*-128) = -32512 -> ReLU = 0
    p += [li(4, 1), li(8, -1), acc_load(4, 8), acc_load(4, 4), acc_exec(9), sw(9, 3, 0)]
    # (1*-1) + (1*1) = 0 -> fronteira da ReLU (soma igual a zero)
    p += [acc_load(8, 8), acc_load(0, 4), acc_exec(10), sw(10, 4, 0)]
    # (-1*-1) + (0*1) = 1 -> menor resultado positivo
    p += [acc_load(1, 8), acc_load(0, 0), acc_exec(11), sw(11, 5, 0)]
    # (127*-1) + (0*0) = -127 -> ReLU = 0
    p += [acc_load(3, 4), acc_load(0, 0), acc_exec(12), sw(12, 6, 0)]
    # (-128*1) + 0 = -128 -> ReLU = 0
    p += [acc_load(1, 1), acc_load(3, 4), acc_exec(13), sw(13, 7, 0)]
    # (127*127) + (-128*1) = 16001 -> soma positiva com parcela negativa
    return p


def program_trunc():
    """Os registradores tem 32 bits; o acelerador so le os 8 bits baixos."""
    p = []
    p += [li(1, 128), li(2, 1), li(3, 383), li(4, 1),
          acc_load(1, 2), acc_load(3, 4), acc_exec(5), sw(5, 0, 0)]
    # 128 -> 0x80 = -128 ; 383 = 0x17F -> 0x7F = 127 ; soma -1 -> 0
    # (sem truncamento seria 128 + 383 = 511)
    p += [li(6, 261), li(7, 259), li(8, -255), li(9, 4),
          acc_load(6, 7), acc_load(8, 9), acc_exec(10), sw(10, 1, 0)]
    # 261 = 0x105 -> 5 ; 259 = 0x103 -> 3 ; -255 = 0xFFFFFF01 -> 1 ; 5*3 + 1*4 = 19
    p += [li(11, 200), li(12, -1), li(13, 384),
          acc_load(11, 12), acc_load(13, 0), acc_exec(14), sw(14, 2, 0)]
    # 200 = 0xC8 -> -56 ; -56*-1 = 56 ; 384 = 0x180 -> -128, *0 = 0 ; y = 56
    # (sem truncamento: 200*-1 = -200 -> 0)
    p += [li(15, 2047), li(16, -2048), acc_load(15, 2), acc_load(16, 2), acc_exec(17), sw(17, 3, 0)]
    # 2047 = 0x7FF -> -1 ; -2048 = 0xFFFFF800 -> 0 ; (-1*1) + (0*1) = -1 -> 0
    p += [li(18, 255), acc_load(18, 18), acc_load(0, 0), acc_exec(19), sw(19, 4, 0)]
    # 255 = 0xFF -> -1 ; (-1*-1) = 1 (sem truncamento seria 65025)
    return p


def program_protocol():
    """Estado interno: reset, carga unica, alternancia, releitura e decode."""
    p = []
    p += [acc_exec(5), sw(5, 0, 0)]
    # sem nenhuma carga apos o reset: pares zerados -> y = 0
    p += [li(1, 6), li(2, 7), acc_load(1, 2), acc_exec(6), sw(6, 1, 0)]
    # uma carga so: (6*7) + (0*0) = 42
    p += [li(3, -2), li(4, 5), acc_load(3, 4), acc_exec(7), sw(7, 2, 0)]
    # segunda carga: 42 + (-2*5) = 32
    p += [add(20, 1, 2), sw(20, 8, 0), acc_exec(8), sw(8, 3, 0)]
    # ADD e SW no meio nao alteram o acelerador; acc_exec repetido le 32 de novo
    p += [acc_load(4, 4), acc_exec(9), sw(9, 4, 0)]
    # terceira carga volta para o primeiro par: (5*5) + (-2*5) = 15
    p += [acc_load(3, 3), acc_exec(10), sw(10, 5, 0)]
    # quarta carga vai para o segundo par: (5*5) + (-2*-2) = 29
    p += [acc_exec(0)]
    # acc_exec x0: a escrita em x0 e descartada
    p += [li(11, 77), custom0(0b010, 11, 1, 2), custom0(0b111, 11, 3, 4), acc_exec(12), sw(12, 6, 0)]
    # funct3 010 e 111 sem efeito: x11 continua 77 e os pares nao mudam (y = 29)
    p += [acc_load(1, 2), acc_load(3, 4), acc_exec(13), sw(11, 7, 0), sw(13, 9, 0)]
    # recarga completa depois das instrucoes ignoradas: (6*7) + (-2*5) = 32
    return p


def program_sw_hw():
    """Mesmo neuronio em hardware (acc_*) e em software (mul/mac/max)."""
    p = []
    # vetor A: (9,-4) e (7,6): -36 + 42 = 6
    p += [li(1, 9), li(2, -4), li(3, 7), li(4, 6),
          acc_load(1, 2), acc_load(3, 4), acc_exec(5),     # hardware: 3 instrucoes
          mul(6, 1, 2), mac(6, 3, 4), max_(7, 6, 0),       # software: 3 instrucoes
          sub(8, 5, 7), sw(5, 0, 0), sw(8, 1, 0)]          # diferenca = 0
    # vetor B: (-9,8) e (3,5): -72 + 15 = -57 -> 0 ; sign da soma = -1
    p += [li(1, -9), li(2, 8), li(3, 3), li(4, 5),
          acc_load(1, 2), acc_load(3, 4), acc_exec(9),
          mul(10, 1, 2), mac(10, 3, 4), max_(11, 10, 0), sign(12, 10),
          sub(13, 9, 11), sw(9, 2, 0), sw(13, 3, 0), sw(12, 4, 0)]
    # vetor C: fora do intervalo de 8 bits: (300,2) e (0,0)
    # hardware: 300 = 0x12C -> 44 ; 44*2 = 88 ; software: 300*2 = 600
    p += [li(1, 300), li(2, 2),
          acc_load(1, 2), acc_load(0, 0), acc_exec(14),
          mul(15, 1, 2), max_(15, 15, 0), sub(16, 15, 14), sw(14, 5, 0), sw(16, 6, 0)]
    return p


NEW_TESTS = {
    "neural_edge_test": program_edge,
    "neural_trunc_test": program_trunc,
    "neural_protocol_test": program_protocol,
    "neural_sw_hw_test": program_sw_hw,
}

ALL_TESTS = ["neural_test", "neural_alu_test", *NEW_TESTS]


def write_expected(name, words):
    regs, mem, stores = run(words, initial_memory())
    assert len(words) <= IMEM_WORDS, (name, len(words))
    last_cycle, addr, data = stores[-1]
    first = completion_cycle(stores, (addr, data))
    assert first == last_cycle, f"{name}: store de conclusao repetido no ciclo {first}"
    assert last_cycle < MAX_TESTBENCH_CYCLES, (name, last_cycle)
    written = sorted({a for _, a, _ in stores})
    lines = [f"REGISTER {i} {v:08x}" for i, v in enumerate(regs) if i > 0 and v is not None]
    lines += [f"REGISTER 0 00000000"]
    lines += [f"MEMORY {a} {mem[a]:08x}" for a in written]
    lines += [f"COMPLETE {addr} {data:08x}"]
    (ROOT / f"{name}.txt").write_text("".join(f"{w:08X}\n" for w in words))
    (ROOT / "expected" / f"{name}_expected.txt").write_text("\n".join(lines) + "\n")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "generate":
        for name, build in NEW_TESTS.items():
            write_expected(name, build())
    ok = all(check(name, f"{name}.txt") for name in ALL_TESTS)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
