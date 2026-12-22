# SPDX-License-Identifier: Apache-2.0
"""Expand a library request using all its retained layers, then certify exact coverage."""
from pathlib import Path
import re

from check import case, directory

HERE = Path(__file__).resolve().parent


def select(requests, data, units, explicit):
    if not requests:
        return explicit, []
    if len(requests) != len(set(requests)):
        raise ValueError("repeated validation crate")
    layers = []
    directory(data, layers)
    if len(units) != len(layers):
        raise ValueError("proof layer count differs from the verdict")
    names = list(explicit)
    known = set(explicit)
    result = []
    for crate in requests:
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*", crate):
            raise ValueError("invalid validation crate")
        indices = [i for i, unit in enumerate(units) if unit.path.stem == crate]
        if not indices:
            raise ValueError(f"missing validation crate {crate}")
        positions = []
        for index in indices:
            for pos, name in layers[index]:
                positions.append(pos)
                if name not in known:
                    names.append(name)
                    known.add(name)
        if not positions:
            raise ValueError(f"no surviving functions for validation crate {crate}")
        result.append(dict(name=crate, layers=indices, positions=positions))
    return names, result


def constructor(family):
    module = family or "Bridge"
    source = {"": "Leaves", "Pair": "Binary"}.get(family, module)
    imports = f"""from Rattle.mir.specs.V{module} use Evidence as {module}Evidence, Agreement as {module}Agreement
from Rattle.mir.specs.{source} use fn as {module}Fn"""
    literal = family in ("", "Wide")
    op = "ℕ" if family in ("Compare", "Logical") else "Bool"
    parameters = (" (lane : Lane)" if family else "") + f" (op : {op})" + (" (c : ℕ)" if literal else "")
    arguments = (" lane" if family else "") + " op" + (" c" if literal else "")
    fn = module + "Fn" + (" (ty lane)" if family else "") + " op" + (" c" if literal else "")
    declaration = f"""    certify-{module} : (path : List (List ℕ)) (at pc trap : ℕ){parameters} →
        {module}Evidence groups path at pc trap{arguments} →
        {module}Agreement at pc trap{arguments} → Parsed at ({fn}) → Validated at"""
    return imports, declaration


def listing(values):
    items = ", ".join(map(str, values))
    return f"[ {items} ]" if items else "[]"


def render(report):
    wanted = {pos for crate in report["crates"] for pos in crate["positions"]}
    evidence = {}
    families = {}
    lib = ["groups"]
    typed = ["Parsed", "proved-replay"]
    for i, item in enumerate(report["functions"]):
        if item["pos"] not in wanted:
            continue
        path, args, name, *_ = case(item)
        family = name.removesuffix("Evidence")
        families[family] = constructor(family)
        lib.extend((f"evidence-{i}", f"agreement-{i}"))
        typed.append(f"parsed-{i}")
        evidence[item["pos"]] = (f"certify-{family or 'Bridge'} {path} {args} "
                                 f"evidence-{i} agreement-{i}.1 parsed-{i}")
    if evidence.keys() != wanted:
        raise ValueError("missing evidence for a requested crate member")
    imports = ["from Rattle.mir.specs.VLib use " + ", ".join(lib),
               "from Rattle.mir.specs.VTyped use " + ", ".join(typed)]
    if any(families):
        imports.append("from Rattle.mir.specs.VWide use Lane, ty, byteLane, half, single, full")
    text = (HERE / "Crates.antt").read_text()
    owners = listing(listing(Path(u["file"]).stem.encode()) for u in report["retained_units"])
    text = text.replace("SCOPE_OWNERS", owners)
    text = text.replace("SCOPE_IMPORTS", "\n".join(imports + [i for i, _ in families.values()]))
    text = text.replace("SCOPE_CONSTRUCTORS", "\n".join(d for _, d in families.values()))
    for index, crate in enumerate(report["crates"]):
        witnesses = "tt"
        for pos in reversed(crate["positions"]):
            witnesses = f"({evidence[pos]},\n    {witnesses})"
        text += f"""
-- All function positions of {crate['name']} in verdict order.
pub crate-{index} : Covers {listing(crate['name'].encode())} {listing(crate['layers'])} {listing(crate['positions'])}
crate-{index} = (verified-sum, proved-replay, refl, refl, refl, refl,
    {witnesses})
"""
    return text
