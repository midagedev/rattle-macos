# The original backend's processor interface on ARM64

The original proves its code generators on a
[small machine](../../../compiler/backend/x86/assembler/specs/Machine.antt).
[`Follows`](../../../compiler/backend/x86/assembler/specs/Follows.antt) says what
a processor owes that machine. This experiment proves `Follows` for a chip that
fetches and decodes ARM64 words. `check.py` replaces the instruction bytes in a
private copy of the original specs, and adds LDAR and STLR to `Machine`. `Assembler`
and `Running` stay as they are. It needs GNU awk.

An x86 instruction is one step, but on ARM64 it can be several words. So
[`Follows`](../../../compiler/backend/x86/assembler/specs/Follows.antt) now lets an
instruction take as many steps as it needs, and
[`run_counted`](../../../compiler/backend/x86/assembler/specs/Lemmas/Running.antt)
follows them. An atomic access is still one step.

    ANTT=... python3 -B check.py

`src/Theorem.antt` has the one theorem, `follows`, over all the forms below. `InRange` in
`src/Forms.txt` is exact about each. `src/Words.txt` has the words.

**Covered, for integers.** Numbers and offsets are an `i32`, as in the instruction type.

- `Mov` from a register, memory or a number, and `MovAbs`
- `Load` and `Store` of 1, 2, 4 and 8 bytes, at any offset
- `Lea`, `LeaWide` and `LoadAddress` (ADR, 1 MiB either way)
- `Alu` in all its eight operations, and `Imul`, with a register, memory or a number
- `ZeroExtend`, `SignExtend`, `Set`, `Cmov`, `Cqo`, `Shift`, `ShiftImm`, `Rorx` and `Bits`
- `Mul`, `Div` and `Idiv`
- `Jump` and `Call` (128 MiB either way), `JumpIf` (1 MiB), `CallIndirect`, `JumpIndirect` and `Ret`
- `Ud2`, which the small machine never lets run, and `Pause`
- `LoadAcquire` and `StoreRelease` of 1, 2, 4 and 8 bytes, without an offset

RSP may be the target of `Mov`, `Load`, `Lea`, and `Alu` with Add, Sub or Cmp. It may also be the register that
`Store` writes, the base of any address above, and the source of `Mov`, `Alu` and `Imul`. The other forms ask for another register, and so
does a `Mov` of a number. The baseline compiler's source doesn't name RSP there.

**Covered, for S and D registers.** XMM0 to XMM7 are V0 to V7.

- FMOV to and from an X register, and from S to a W register
- FADD, FSUB, FMUL, FDIV, FSQRT, FMADD, and FRINTN, FRINTM, FRINTP and FRINTZ
- FCVT
- FCMP with its flags, SCVTF, and FCVTZS

**Covered, for YMM15.** It is V30, with V31 as its high half, as in the compiler. V28,
V29, X16 and X17 are free to use.

- LDP and STP of both, where the offset is a multiple of 16 from -1024 to 1008
- CMEQ of 64-bit lanes with memory, USHR and UMOV for the four sign bits, and DUP
- `ClearHighHalves`, which is a NOP here. The compiler emits nothing for it, because
  ARM64 has no such state to clear. But `Follows` wants every instruction to take a
  step, so this is one word more than the compiler emits.

`InRange` is false for these, so the theorem says nothing about them: `Locked`, `Syscall`,
`Fence`, `PushFrame`, `PopFrame`, LDAR and STLR with an offset or RSP, the YMM15 forms at
other offsets or based on RSP, and a branch, call or ADR out of reach.

**Don't use this theorem for the original's runtime yet.** `Is` contains `InRange`, and the runtime's
routines use forms from that list. So on this target no program meets a premise that says that
those routines are in memory, and anything follows from it. A theorem on top of `follows` that assumes one is
empty, though AnTT accepts it with no hole and may still refuse wrong words. Such a theorem needs a witness: a program
that meets all of its premises.

**One decoder for each word.** `act` in `src/Arm64.antt` asks the parts in turn: loads and
stores, wide moves, `perform`, `linking`, `ordering`, `floating` (by its top bytes),
`further` (the integer words, in `src/Integers.antt`), and `helping` (a few words that only the float
forms use). No word is in two of the last three. Where both had AND, ORR, CLZ, LSR or SXTW, the
integer decoder is the one that is left, and `acts_as` in `src/Floats.antt` proves that it gives
what the float proofs used.

**Div.** x86 divides RDX:RAX, and UDIV divides 64 bits. `CanExecute` says only that RDX is
less than the divisor, and the original's division of 128-bit integers needs that: it runs `Div` with an RDX that
isn't 0. So the words test RDX. When it is 0 they do UDIV, MSUB and MOV, and
otherwise 64 turns that find one bit each (`src/Quotients.antt`). The contract stays as it is.

**Calls.** The small machine pushes the return address, and BL puts it in X30. So a
call pushes it first and then does BL, and a return pops it into X30 and does RET.
BL and RET still pair. That is 8 more instructions for a call and its return than the
compiler emits now. SP is 8 below a multiple of 16 in between, where an ARM64
processor refuses a load or store through SP, so these go through X16.

The chip doesn't fault at a code address that isn't a multiple of 4, and a real one
does. Nothing in `Follows` says that code addresses are aligned.

**Flags.** The assembler in the compiler remembers whether C is x86's carry or its
inverse, so its bytes depend on earlier instructions. A theorem about one
instruction can't see those. Here C always means that nothing was borrowed, and
ADDS is followed by CFINV. The compiler's assembler doesn't do this yet, so these
are not all its bytes. Where the words differ from the compiler's:

| Form | Here | The compiler |
| --- | --- | --- |
| `Alu Add` | CFINV after ADDS | remembers what C means |
| `Alu Adc` | CFINV before and after ADCS | the same |
| `Alu Add` and `Sub` to RSP | ADDS or SUBS to X16, and MOV SP, X16 | ADD or SUB, which leave the flags |
| `Load`, `Store` and operands based on RSP | MOV X16, SP first | SP as the base |
| numbers that ORR or AND can hold as a bitmask | MOVZ or MOVN, and MOVK | one word |
| `ZeroExtend` and `SignExtend` of 64 bits | UBFM or SBFM of all bits | nothing |
| `Div` | 16 words, which test RDX | UDIV, MSUB, MOV |
| `Call`, `CallIndirect` and `Ret` | push and pop the address | BL, BLR and RET alone |
| `ClearHighHalves` | NOP | nothing |

The compiler never emits its three words for a `Div` whose RDX isn't 0. `divide_wide` in the baseline has its own
loop on ARM64, so the baseline's code there differs from the original's specification, which has `Div`.

**Flags after a float comparison.** FCMP says "unordered" with C and V, and x86 with
ZF, PF and CF. So CSETM X16, VS; AXFLAG; RMIF X16, #0, #9 come after it, as in the
compiler:

| | N | Z | C | V |
| --- | --- | --- | --- | --- |
| less | 0 | 0 | 0 | 0 |
| equal | 0 | 1 | 1 | 0 |
| greater | 0 | 0 | 1 | 0 |
| unordered | 1 | 1 | 0 | 1 |

So Z and C mean the same as after CMP, and `code_of` stays as it is. Every condition
that the small machine knows after `Ucomis` takes one CSEL or B.cond, and so do
`Parity` and `NoParity` (VS and VC). AXFLAG needs FEAT_FlagM2, which every Apple chip from M1 has.

**A float to an integer.** x86 gives 2^63 for a NaN and for a value out of range. FCVTZS
saturates, and gives 0 for a NaN. The words after it turn 2^63 - 1 into 2^63 (no float
of either size is 2^63 - 1) and put 2^63 in place of a NaN's 0.

**Floats.** `src/FloatWords.antt` decodes these words and `src/Floats.antt` has their
proofs. Taken as given:

- FPCR is 0. macOS starts a program so, and no word here writes it. So results round to
  nearest with ties to even, subnormals are kept, nothing traps, and the default NaN
  isn't forced.
- For numbers, these instructions give what the small machine's own IEEE functions give.
- An operation on a NaN gives a quiet copy of the first signaling operand, or else the
  first quiet one. An invalid operation gives the positive default NaN. FMADD looks at
  the addend first, but infinity times zero hides a quiet one.
- A scalar result clears the bits above it.

`MayGive` lets the result be any NaN where IEEE 754 gives a NaN, and says nothing about
the bits above a single. So ARM64's NaNs are allowed, though x86 picks others.

**Checked against this Mac.** A model that is wrong in the same way as the words would prove nothing. So
`hardware.py` takes the words of samples of each form from `clang`, runs them here from many states (NaNs of both
kinds and signs, infinities, zeros, subnormals, values out of range, and all flags), and has
AnTT compute the same states with the decoder. Forms with SP, `Ud2` and `JumpIndirect` have only
their words compared. The other branches, calls and ADR aren't in it, nor are LDAR and STLR.
`Div` has only its answers compared.

**Memory shared by threads.** The original let a plain load or store stand for an
atomic access. That holds on x86. On ARM64 it takes LDAR and STLR. So `Suits` now
asks the target's own `Targets.antt`: `IsShared` is MOV on x86 and only `LoadAcquire`
and `StoreRelease` on ARM64. `check.py` uses ARM64's instruction type and `Targets.antt`
here, and checks that the theorem fails if a plain load or store is let in.

LDAR and STLR of 1, 2, 4 and 8 bytes are proved (`acquired` and `released`). The model
covers these facts:

- The word makes exactly one access, to the address and with the size that the small machine says.
- That access is the instruction's only step.
- A load gives the bytes that are there, and a store leaves the bytes that it should.

The model does **not** cover ordering between threads. Its `Step` is one step of one
thread, so nothing in it tells LDAR from LDR except the rule that we wrote: an atomic
access needs LDAR or STLR. That rule takes these facts about ARM64 as given:

- LDAR and STLR of an aligned address are single-copy atomic.
- They order the thread's other accesses as an acquire and a release.

Two conditions limit it:

- The offset is 0. LDAR has none, so the assembler adds a SUB or ADD before it, and
  `Settles` lets an atomic access take only one step. Most reads of a table's ready
  slot have an offset, so they are not covered yet.
- The address is aligned. The small machine doesn't ask that of an access by one
  thread, so `CanExecute` asks it here. Code that uses these has to show it.

These are the places in the original's proofs that use `Suits` for a shared access:

| Where | What |
| --- | --- |
| `abi/tables/lemmas/Running/Shared.antt` | the reads of a table's slots, and the exchange that fills one |
| `runtime/theory/lemmas/Locking.antt` | the store that zeroes a new thread's locals, and two locked instructions |
| `codegen/baseline/refinement/lemmas/Intrinsics/Locked.antt` | every atomic operation of a program |
| `bootstrap/proof/src/Control/Atomics` | the same in the bootstrap's own copy |
| `x86/assembler/theory/lemmas/Chip.antt` | the proof that x86 follows |

The locked instructions are not covered on ARM64. Their sequences have several words.

What is left before the original's theorems can be used:

- An atomic access with an offset, and the locked instructions.
- The compiler's assembler has to emit the same bytes, or the words here have to come closer to it.
- The x86 proofs of the baseline code generator accept the new `Follows`, apart from
  two layout modules that we did not check. They have
  not been checked against these bytes.
- Native O3 selects its own instructions and doesn't use this assembler.
