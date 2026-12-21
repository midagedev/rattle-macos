# M7.4 · Release/acquire relays

Run `ANTT=/path/to/antt python3 -B check.py`. No Mac or fixture is required.
The AnTT project imports the [atomic model](../M7-atomic/README.md) directly.
Its optional object checks bind the two endpoint words to Quick output.
This suite does not assume that Quick emits a multithreaded relay.

A hop consists of a publishing store and the remote load reading that
exact write. Event IDs distinguish two stores of the same value. One shared
rank function witnesses the acyclicity of all required edges. Ranks need
not be unique and are not timestamps.

* The first STLR orders a prior payload write. The final LDAR orders a
  later payload read.
* External reads-from edges point from the source write to its reader.
  Every intermediate thread has an incoming read before its outgoing write
  in program order. Either LDAR on entry or STLR on exit suffices to
  order that pair in this model.
* Coherence versions order writes to the same payload location. Reading
  a version older than the published one induces an external from-read edge
  back to that write. A version is a write index, never a payload value.

Given these assumptions, `forward` inducts over any finite nonempty relay.
`visible` orders the endpoints, and `fresh` rules out any older version,
allowing newer writes. `original` recovers the four-event result directly
from the original allowed histories. `mixed` and `example` exercise both
relay rules in a concrete three-hop history.

This is conditional on coherent normal shareable memory, aligned untorn
accesses, distinct relevant events, external communication at the stated
edges, successful observations of the specified sources, program order
and the existence of the shared rank witness. The model uses the exact
opcode classes in M7-atomic. It neither proves those rules from the Arm
architecture nor checks that compiler rewrites preserve them. It proves
no scheduling, liveness or eventual success property.

## Multiple payloads and a broken relay

`batch` handles any finite set of payload samples sharing one relay path
and rank witness. Each location has its own coherence order. A sample can
equal the published version or be newer, as `together` and `newer` show.
This does not give a consistent snapshot across locations.

`stale-relay` gives explicit ranks admitting an older sample when a relay
uses both a plain incoming load and a plain outgoing store. Either restoring
LDAR or restoring STLR invalidates that witness. This counterexample concerns
the projection only. It predicts no outcome frequency on hardware.

The checker rechecks ten independent mutations. These include changing the
source identity, reversing reads-from and from-read edges, weakening relay
opcodes, forcing an older observation, and claiming exact snapshot equality.
