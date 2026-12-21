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
value and checks the start of 26 register sequences in Python. The M6 harness
compares execution with baseline and a C oracle.

Symbol extraction, mapping fixture indices to source operations and the
correspondence of the model to the processor remain trusted. The theorem
covers a single immediate operation. The fallback sequences and the general
MIR selector still need proofs.
