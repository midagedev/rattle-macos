# SPDX-License-Identifier: Apache-2.0
"""Produce leaf witnesses for a retained signed baseline test sequence."""
from pathlib import Path

HERE = Path(__file__).resolve().parent
LANES = {8: "byteLane", 16: "half", 32: "single", 64: "full"}


def _nat(n):
    if type(n) is not int or not 0 <= n < 2 ** 64:
        raise ValueError("expected an unsigned machine word")
    return n


def _bool(b):
    if type(b) is not bool:
        raise ValueError("expected a boolean selector")
    return str(b).lower()


def _path(name):
    parts = name.split("::")
    if not all(parts):
        raise ValueError("empty path component")
    return "[ " + ", ".join("[ " + ", ".join(map(str, s.encode())) + " ]" for s in parts) + " ]"


def _form(f):
    width = _nat(f["bits"])
    lane = LANES[width]
    if f["literal"] is not None:
        op = "imm8" if width == 8 else f"imm {lane}"
        return f"({op} {_bool(f['minus'])} {_nat(f['literal'])})"
    if "logical" in f:
        return f"(logic {lane} {_nat(f['logical'])})"
    if "compare" in f:
        return f"(compare {lane} {_nat(f['compare'])})"
    if "select" in f:
        return f"(pick {lane} {_bool(f['select'])})"
    return f"(arith {lane} {_bool(f['minus'])})"


def _calls(report, proposal):
    by_name = {}
    for i, f in enumerate(report["functions"]):
        if f["name"] in by_name:
            raise ValueError("ambiguous selected path")
        by_name[f["name"]] = i, f
    if not proposal["calls"]:
        raise ValueError("empty sequence")
    for j, call in enumerate(proposal["calls"]):
        i, f = by_name[call["name"]]
        unary = f["literal"] is not None
        if len(call["args"]) != (1 if unary else 2):
            raise ValueError("unexpected arity")
        x, y = map(_nat, [*call["args"], 0] if unary else call["args"])
        expected = _nat(call["expected"])
        for key in ("pos", "pc", "trap"):
            _nat(f[key])
        yield j, i, f, x, y, expected


def _call(j, i, f, x, y, v, typed):
    op = _form(f)
    pc, pos, trap = f["pc"], f["pos"], f["trap"]
    unary = f["literal"] is not None
    if unary:
        safe = "(omega, refl, omega)"
    elif f["minus"] is not None:
        safe = "(omega, omega, omega)"
    else:
        safe = "(omega, omega)"
    # Each occurrence carries its own safety proof and fresh arguments.
    # The underlying agreement covers all safe calls, not just the example.
    path = f"test-{j}.name" if typed else _path(f["name"])
    offset = f"test-{j}.pos" if typed else str(pos)
    target = f"test-{j}.pc" if typed else str(pc)
    result = f"test-{j}.expected" if typed else str(v)
    proof = f"""
pub allowed-{j} : Allowed {op} {x} {y}
allowed-{j} = {safe}

abbrev pub machine-{j} : Returns {target} {x} {y} {result}
machine-{j} = certify-leaf groups {op} {path} {offset} {target} {trap} {x} {y} {result}
    evidence-{i} agreement-{i}.1 allowed-{j} refl
"""
    if not typed:
        return proof
    width = f["bits"]
    value = "bool (eqb r 1)" if "compare" in f else f"int u{width} (pos r)"
    args = f"{x} 0" if unary else f"{x} {y} 0 0"
    # In addition to the two stack premises, the existing typed proof takes
    # width premises for non-byte-immediates and overflow premises for +/-.
    count = (0 if width == 8 else 1) if unary else 2
    checks = " ".join(["omega"] * (2 + count + int(f["minus"] is not None)))
    return proof + f"""
pub meaning-{j} : Meaning decoded test-{j}
meaning-{j} ctx =
    let typed = typed-{i} 128 0 0 0 {args} false (λ _. 0) {checks} ctx in
    let answer = (run-ok {op} {pos} {pc} {trap} {x} {y} agreement-{i}.1 allowed-{j}
        128 0 0 0 0 0 false (λ _. 0) omega omega).4 in
    subst (λ r. run_function ctx (decoded (body test-{j}.pos)) (args-of test-{j}) ≡ pure ({value}))
        answer typed
"""


def render(report, manifest):
    """Native VSequenceLeaf after VOracle, VSequenceARM, VSequenceMir and VTyped."""
    calls = list(_calls(report, manifest))
    refs = list(dict.fromkeys(i for _, i, *_ in calls))
    evidence = ", ".join(f"evidence-{i}, agreement-{i}" for i in refs)
    typed = ", ".join(f"typed-{i}" for i in refs)
    tests = ", ".join(f"test-{j}" for j, *_ in calls)
    header = f"""-- SPDX-License-Identifier: Apache-2.0
from Prim.Native.Nat use ℕ
from std.Path use ◌≡◌, refl, subst
from std.Bool use true, false
from native.Bool use eqb
from Rattle.mir.specs.VOracle use Allowed, imm8, imm, arith, logic, compare, pick, ReturnsAt, certify-leaf, run-ok
from Rattle.mir.specs.VWide use byteLane, half, single, full
from Rattle.mir.specs.VDirectory use body
from Rattle.mir.specs.VLib use groups, {evidence}
from Rattle.mir.specs.VTyped use {typed}
from Rattle.mir.specs.Probe use decoded
from Rattle.mir.specs.VSequenceMir use All, Meaning, tests, args-of, {tests}
from Rattle.mir.specs.VSequenceARM use All as MachineAll, test-returns
from RattleDenotation.Denotation use run_function
from RattleLanguage.Syntax use u8, u16, u32, u64
from RattleLanguage.Value use int, bool
from RattleIntegers.Integer use pos
from RattleTrees.Tree use pure

abbrev pub Returns : ℕ → ℕ → ℕ → ℕ → Type 0
Returns = ReturnsAt groups
"""
    machines, meanings = "refl", "tt"
    for j, *_ in reversed(calls):
        machines = f"(machine-{j}, {machines})"
        meanings = f"(meaning-{j}, {meanings})"
    return header + "".join(_call(*args, True) for args in calls) + f"""
abbrev pub machines : MachineAll (test-returns Returns) tests
machines = {machines}

pub certified-machines : MachineAll (test-returns Returns) tests
certified-machines = machines

pub meanings : All (Meaning decoded) tests
meanings = {meanings}
"""


def stage(src, lib, report, manifest):
    """Portable CPU-only stage for selected leaves in the matrix project."""
    marker = "abbrev pub groups :"
    if lib.count(marker) != 1 or "pub mod Oracle" in lib:
        raise ValueError("expected an unextended leaf library")
    (src / "Oracle.antt").write_bytes((HERE / "Oracle.antt").read_bytes())
    imports = """pub mod Oracle
from Validate.Oracle use Allowed, imm8, imm, arith, logic, compare, pick, ReturnsAt, certify-leaf
from Prim.Native.Nat use ℕ
"""
    decls = """
abbrev pub Returns : ℕ → ℕ → ℕ → ℕ → Type 0
Returns = ReturnsAt groups
"""
    return lib.replace(marker, imports + marker) + decls + "".join(
        _call(*args, False) for args in _calls(report, manifest))


def _fn(f):
    """Exact normal form on the right of parsed-i.1 in VTyped."""
    ty = f"u{_nat(f['bits'])}"
    if f["literal"] is not None:
        head = "fn" if ty == "u8" else f"wide-fn {ty}"
        return f"({head} {_bool(f['minus'])} {_nat(f['literal'])})"
    for key, convert in (("logical", _nat), ("compare", _nat), ("select", _bool)):
        if key in f:
            return f"({key}-fn {ty} {convert(f[key])})"
    return f"(pair-fn {ty} {_bool(f['minus'])})"


def render_enter(report, manifest):
    """VSequenceAdmit bridges the parser results to the four entry checks."""
    calls = list(_calls(report, manifest))
    refs = list(dict.fromkeys(i for _, i, *_ in calls))
    parsed = ", ".join(f"parsed-{i}" for i in refs)
    tests = ", ".join(f"test-{j}" for j, *_ in calls)
    header = f"""-- SPDX-License-Identifier: Apache-2.0
from std.Path use refl
from std.Bool use true, false
from RattleLanguage.Syntax use u8, u16, u32, u64
from Rattle.mir.specs.Leaves use fn
from Rattle.mir.specs.Wide use fn as wide-fn
from Rattle.mir.specs.Binary use fn as pair-fn
from Rattle.mir.specs.Logical use fn as logical-fn
from Rattle.mir.specs.Compare use fn as compare-fn
from Rattle.mir.specs.Select use fn as select-fn
from Rattle.mir.specs.Probe use decoded
from Rattle.mir.specs.VTyped use {parsed}
from Rattle.mir.specs.VSequenceMir use All, tests, {tests}
from Rattle.mir.specs.VSequenceEnter use Admitted, admit
"""
    items = []
    for j, i, f, *_ in calls:
        items.append(f"""
pub enterable-{j} : Admitted decoded test-{j}
enterable-{j} p = rw (parsed-{i}.1) (admit p test-{j} {_fn(f)} refl refl refl refl)
""")
    proofs = "tt"
    for j, *_ in reversed(calls):
        proofs = f"(enterable-{j}, {proofs})"
    return header + "".join(items) + f"""
pub enterable : All (Admitted decoded) tests
enterable = {proofs}
"""
