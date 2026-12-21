# SPDX-License-Identifier: Apache-2.0
"""Prove the linked _enter stack decision after pthread_getspecific."""
import json
from pathlib import Path
import tempfile

from check import HERE, check, fill

TEMPLATE = (HERE/"paths/Selection.antt.in").read_text()


def guards(names):
    # The chosen TLS path rejoins at MOV X20,X6. The two conditional
    # branches target BL _borrowed_size. The fallthrough starts MOV X7,SP.
    expected = """
    aa0003e6 f10000df 54000061 d503201f _adopt_thread aa0603f4 f27ffa94
    f940029c f9400686 eb2663ff 54000302 d503201f f94000db 914067e6
    b14400c6 eb1b00df 54000243 d503201f 910003e7 _borrowed_size
    """.split()
    checks = []
    for i, word in enumerate(expected):
        if word.startswith("_"):
            pc = names["_enter"] + (0xd0 if i == 19 else 0x48 + 4*i)
            checks.extend([f"(W{i} / 33554432 ≡ 74)",
                           f"({pc} + 4 * (W{i} % 67108864) ≡ {names[word]})"])
        else:
            checks.append(f"(W{i} + 0 ≡ 0x{word})")
    return ("\npub linked : " + " × ".join(checks) +
            "\nlinked = (" + ", ".join(["refl"]*len(checks)) + ")\n")


def verify(names, text):
    enter = names["_enter"]
    words = [text[enter + 0x48 + 4*i] for i in range(19)] + [text[enter + 0xd0]]
    project = json.loads((HERE/"antt-project.json").read_text())
    for key, dep in project["mounts"].items():
        project["mounts"][key] = str((HERE/dep).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"src").mkdir()
        (root/"antt-project.json").write_text(json.dumps(project))
        source = fill(TEMPLATE, words)
        check(root, source + fill(guards(names), words))

        # These checks bypass the exact-word guards. Each mutation gets
        # its own branch evaluation, including tests at both equalities.
        bad = {}
        for label, index, mask, sp, top, limit, pc in [
            ("hs", 10, 1, 4096, 4096, 0, 208),
            ("lo", 16, 1, 4096, 4097, 1155072, 144),
            ("firstpc", 10, 32, 4096, 4096, 0, 208),
            ("secondpc", 16, 32, 4096, 4097, 1155073, 208),
            ("reserve", 13, 1024, 4096, 4097, 1155072, 144),
            ("guard", 14, 1024, 4096, 4097, 1155073, 208),
        ]:
            changed = words.copy()
            changed[index] ^= mask
            key = "bad-" + label
            bad[key] = fill(f"""
pub {key} : cond (takeBranch W10 {sp} {top}) (destination 112 W10)
    (cond (takeBranch W16 (advance (advance {sp} W13) W14) {limit})
      (destination 136 W16) 144) ≡ {pc}
{key} = refl
""", changed)
        for tag, index, mask in [("offset", 8, 1024), ("ne", 2, 1)]:
            key = "bad-" + tag
            word = words[index] ^ mask
            term = f"({word} / 1024 % 4096) * 8 ≡ 8" if tag == "offset" else f"{word} % 16 ≡ 1"
            bad[key] = f"pub {key} : {term}\n{key} = refl\n"
        check(root, source + "\n".join(bad.values()), bad)
