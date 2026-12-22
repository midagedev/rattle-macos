# Upstream verdict and selected functions

Check a retained direct call on u8 inputs, or two calls to the same strict
add/subtract-by-constant function. Binary calls support strict addition and
subtraction, AND, XOR, OR, minimum and maximum.

```sh
ANTT=/path/to/antt python3 -B check.py /path/to/entry.build/prove/entry.mir --mutations
```

Add `--stage /path/to/entry` to stage the portable translation certificate
and render the native module from the real report. This exercises the source
generator. Use the full native validator to type-check that module.
With the logical XOR fixture, `--logical-siblings` separately checks the
retained AND and OR function literals against their denotation templates.
Only XOR is invoked by that entry.

Keep the adjacent `entry.mir.cache`, `objects.tsv`, referenced proof units and
the entry and leaf `<crate>.contracts.cache/Rattle-<crate>-contracts.oantt`
artifacts beside those units.
The focused test compares literal upstream function terms with the denotation
templates using the selected MIR constants. Reader controls change the
limits, main ID, layer order/count, guarantee reference, target, loader and
function binding. They also alter the scope, interface and body digests.
AnTT controls alter the call destination, leaf local and digest list.
Use `--other /other/build/entry.mir` to test a genuine cross-build substitution
with the same entry name and a different body. `python3 -B test_tables.py`
checks the generic function projection and rejects replacing the units by an
empty list. Set `ANTT` to the checker path for both commands.
The full native validator additionally checks the entire selected MIR bodies.

## Native join

`supports(report)` selects the supported call families. `render(verdict, report,
checker, units=...)` returns an AnTT module to stage after VTyped. Unexpected
artifacts or unsupported quotation syntax fail closed.

* Read the sealed `Program.theorem` interface and compare its full printed
  type with the shape in [Verdict.antt](../../../compiler/proving/prover/specs/Verdict.antt).
  This checks the exact limit, ordered code references including lower layers,
  entry ID, Linux calls and loader, and the main crate's `main-guarantee` reference.
  Each quoted module must expose its own concrete code definition. A split
  layer may name a numbered piece.
* Match the checker’s recorded body, interface and scope dependencies from
  `Program` against exported records in the referenced quotation modules,
  including split pieces, and the selected contract modules. Require the same
  kernel identity. For both selected functions require an actual read of the
  code table, function body and contract. Require reads of the entry
  guarantee, claim and as-written postcondition too. These nine body tags
  are compared in AnTT as fixed-width digest values in `same-bodies`.
* Match each surviving row against the corresponding retained input in order.
  M7-replay separately checks inclusion and uniqueness in AnTT. For the entry
  and leaf crates, require the entire printed CrateCode table to have the
  expected ordered ID-to-definition bindings and no other declarations.
  Translate only closed literal constructor trees for the selected bodies.
* In the native checker, `installed-entry` and `installed-leaf` use the VTyped
  parser proofs, directory membership, VLookup.resolved and VBundle.same to
  identify the actual linked function lookups with those literals.
  `quoted-outcome` combines the two equalities and VTyped.only-result at the
  quoted entry ID. Uniqueness concerns successful returns. Stack exhaustion
  remains possible.
* `relink-functions` proves that relinking the *same ordered units* with
  upstream x86-64, any system call table and any extra loader statics
  preserves the function map. `upstream-lookup` applies this to VBundle’s
  decoded units and joins both selected lookups with the tag equalities.

## Trust boundary

This assumes the retained cache, checker and Python quotation reader are
faithful. Printing a sealed interface does not replay the upstream kernel
or authenticate the dependency graph. Only the selected two bodies are
compared to quoted terms. The tag proof compares values exported by the
checker. Python still associates each tag with a name and extracts the
literal terms. AnTT does not load `Program.oantt` as a proof premise, recompute
the tags, interpret the guarantee or prove source contract extraction.
The remaining layers are linked through dependency records and MIR replay,
without a term-by-term equality proof for every declaration. The upstream claim
uses x86-64 Linux. [NativePlatform.antt](../M7-resolve/NativePlatform.antt)
changes the page size to 16 KiB and the validator uses a separate call model.
No Linux correctness or host I/O guarantee transfers to Darwin here.
