# Immediate ADD and SUB in ARM64 O3

Run from tools/arm64-port with ANTT and RATTLE_BIN set to native executables.

```sh
python3 -B M7-immediate/check.py
export M6_O3_OBJECT="$(mktemp -d)/leaves.o"
python3 -B M6-o3/check.py
python3 -B M7-immediate/check.py
```

The index distinguishes width, operation and literal position. Addition can
swap operands. Subtraction with a literal on the left needs the register path.
AnTT checks the index, instruction fields and wrapping arithmetic in the local
model. The object test binds 30 concrete words to that model for every input
value and checks 26 complete register sequences. For the latter it checks MOVZ or ORR from XZR,
source order, arithmetic word and RET. The register model
decodes the shifted halfword or non-wrapping mask from the emitted word and truncates the input to
the register width. The M6 harness
compares execution with baseline and a C oracle.

Symbol extraction, mapping fixture indices to source operations and the
correspondence of the model to the processor remain trusted. The register proofs cover these concrete sequences. The general MIR
selector and its register allocation still need proofs.
