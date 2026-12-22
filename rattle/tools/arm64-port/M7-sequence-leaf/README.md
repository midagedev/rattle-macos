# Typed calls in the Apple Silicon matrix

Given a retained native validation directory with portable/ and VTyped.antt,
and the matching main MIR, run

    ANTT=/path/to/antt python3 -B check.py WORK sample.mir --negative

The matrix has 78 calls. The standalone check proves the machine obligations
from the portable certificates. It checks the MIR adapter **conditionally**
on the exact typed-i signatures and a decoder. For an unconditional use of
those declarations within the model, replay the native project with
sequence_leaf.render(report, manifest) after VTyped, VSequenceMir and
VSequenceARM. The generated machine and meaning witnesses use the same
leaf evidence, name, MIR position and checked PC. The CPU-only stage()
is available for testing the caller separately.

Oracle.run-ok covers strict immediate and binary arithmetic, bitwise
operations, comparisons and min/max. Inputs must be normalized, strict
arithmetic must be defined and the second argument of unary calls is a
zero placeholder. The CPU theorem quantifies over incoming FP, LR, scratch
values and word memory, with SP below 2^63 and at least 128 bytes above
the stack limit. It proves return to LR, restoration of SP, FP and LR,
the expected X6 and preservation outside [SP-64, SP). It does not prove
byte aliasing, stack availability in the host, or the surrounding caller.

Cases.antt targets the 78-call fixture. Nine required rejections cover
target, input, output, unary arity, overflow, underflow, lane, row and name.

For the MIR call boundary, stage VSequenceAdmit with
sequence_leaf.render_enter(report, manifest) after VTyped, VSequenceMir
and VSequenceEnter. The generated enterable theorem rewrites each decoded
function with parsed-i.1, then discharges the table, context, continuation
and result checks by reduction. Resolving the function ID in the program
is a distinct obligation.

Mapped.antt is an optional Validate.OracleMapped module after Oracle and
FetchSlide. For any 4-byte aligned slide that keeps the mapped image
within the address space, mapped gives a checked RX fetch for every word
of the certified leaf and the same Frame for execution at the slid
target. The interpreter uses a local instruction index and an absolute
return address supplied in LR. This result covers the normal return with
sufficient stack, leaving fault dispatch and loader behavior separate.
The standalone check instantiates this theorem at a 16 KiB slide for
each call. Three more controls reject a misaligned slide, an overflowing
image and an attempt to use the stack theorem with only 127 bytes free.
