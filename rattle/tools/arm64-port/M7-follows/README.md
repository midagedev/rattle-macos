# The original backend's processor interface on ARM64

The original proves its code generators on a
[small machine](../../../compiler/backend/x86/assembler/specs/Machine.antt).
[`Follows`](../../../compiler/backend/x86/assembler/specs/Follows.antt) says what
a processor owes that machine. This experiment proves `Follows` for a chip that
fetches and decodes ARM64 words. `check.py` replaces the instruction bytes in a
private copy of the original specs. `Assembler`, `Machine` and `Running` stay as
they are.

An x86 instruction is one step, but on ARM64 it can be several words. So
[`Follows`](../../../compiler/backend/x86/assembler/specs/Follows.antt) now lets an
instruction take as many steps as it needs, and
[`run_counted`](../../../compiler/backend/x86/assembler/specs/Lemmas/Running.antt)
follows them. An atomic access is still one step.

    ANTT=... python3 -B check.py

**Covered, between registers other than SP:**

- MOV and the 128-bit multiplication (UMULH, MUL, MOV)
- CMP, SUBS and ADDS with their flags
- CSEL and B.cond for every condition that the small machine knows
- B
- constants of 64 bits, with MOVZ, MOVN and MOVK. One of 16 bits takes one word.
- calls and returns
- LDR, STR, LDUR and STUR of 1, 2, 4 and 8 bytes, where the offset fits in the word

`InRange` is false for every other instruction, so the theorem says nothing about
them yet. It is also false for a branch or an offset out of reach.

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
are not all its bytes.

**Memory shared by threads.** The original lets a plain load or store stand for an
atomic access. That holds on x86. On ARM64 it takes LDAR and STLR, so `check.py`
removes those three lines of `Suits`, and checks that the theorem fails with them.
Three places in the original's proofs rely on them: two reads of the table cache
(`abi/tables/lemmas/Running/Shared.antt`) and the store that clears a lock
(`runtime/theory/lemmas/Locking.antt`).

What is left before the original's theorems can be used:

- The other instruction forms.
- LDAR and STLR for those three places. The compiler has both instructions already.
- `Div` divides 128 bits on x86. Our words divide only RAX, so they need RDX to be
  zero. The small machine doesn't ask for that.
- The compiler's assembler has to emit the same bytes. It writes some constants in
  fewer words, such as those that ORR can hold.
- Flags after a float comparison.
- The x86 proofs of the baseline code generator accept the new `Follows`, apart from
  two layout modules that we did not check. They have
  not been checked against these bytes.
- Native O3 selects its own instructions and doesn't use this assembler.
