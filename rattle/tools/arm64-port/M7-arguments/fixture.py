# SPDX-License-Identifier: Apache-2.0
"""Read the scalar-call projection from the object and signed executable."""
import re
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "M7-writes"))
from measure import section


def bodies(path):
    symbols = subprocess.check_output(["nm", "-n", path], text=True)
    headers = subprocess.check_output(["otool", "-l", path], text=True)
    base, = re.findall(r"sectname __text\s+segname __TEXT\s+addr (0x[0-9a-fA-F]+)", headers)
    code = section(path.read_bytes())

    def body(name, count, target=None):
        suffix = r"\.thunk" if target is None else ""
        candidates = re.findall(r"^([a-fA-F0-9]+) [Tt] app::"+name+suffix+"$", symbols, re.M)
        addr, = [a for a in candidates if target is None or int(a, 16) == target + int(base, 16)]
        offset = int(addr, 16) - int(base, 16)
        if offset < 0 or offset % 4:
            raise ValueError(offset)
        return offset, struct.unpack_from(f"<{count}I", code, offset)

    return body


def read(path):
    body = bodies(path)
    main, a = body("main", 32)
    nine, b = body("nine", 141)
    for words in (a, b):
        if (words[:2] != (0xA9BF7BFD, 0x910003FD) or
                words[3:5] != (0xEB1B00DF, 0x5400004A) or
                words[5] >> 26 != 5 or words[6] != 0x910000DF):
            raise ValueError("review FP/LR save and guard")
    if a[8:10] != (0xEB3B63FF, 0x5400004A) or a[10] >> 26 != 5:
        raise ValueError("review outgoing guard")
    return main, nine, a[:5]+(0,)+a[6:10]+(0,)+a[11:], b[:5]+(0,)+b[6:]


def evidence(main, nine, a, b):
    # Ignore overflow branch targets only. BL is a resolved negative offset.
    result = f"""
pub linked-call : ({a[23]} / 2 ^ 26 ≡ 37)
    × ({main+23*4} + 4 * ({a[23]} % 2 ^ 26) ≡ {nine} + 4 * 2 ^ 26)
linked-call = (refl, refl)

pub frames : ({a[2]} ≡ 0xD10003A6 + 96 * 1024)
    × ({a[7]} ≡ 0xD10003FF + 96 * 1024)
    × ({b[2]} ≡ 0xD10003A6 + 224 * 1024)
    × ({a[25]} ≡ 0x910003FF + 96 * 1024)
    × ({a[24]} + 0 ≡ 0xF81E03A6) × ({a[26]} + 0 ≡ 0xF85E03A6)
frames = (refl, refl, refl, refl, refl, refl)
"""
    mutations = []
    for i in range(9):
        arg = a[11+i] if i < 6 else a[17+2*(i-6)]
        value = i+1 if i < 8 else 42
        read, save = b[7+2*i:9+2*i]
        if i < 6:
            src = f"0xAA0003E6 + {i} * 65536"
        else:
            src = f"0xF94003A6 + {i-4} * 1024"
            store = a[18+2*(i-6)]
            result += f"""
pub stack-{i} : ({store} ≡ 0xF90003E6 + {i-6} * 1024)
    × ((sp : ℕ) → 16 ≤ sp → sp + unsigned-offset {store} ≡
        sp - 16 + unsigned-offset {read})
stack-{i} = (refl, λ sp room. omega)
"""
            if i == 8:
                mutations.append((f"sp + unsigned-offset {store} ≡", f"sp + unsigned-offset {store-1024} ≡", "stack-8"))
        result += f"""
pub transfer-{i} : ({arg} ≡ 0xD2800000 + {value} * 32 + {min(6,i)})
    × ({read} ≡ {src}) × ({save} % 4096 ≡ 0x3A6) × ({save} / 2 ^ 21 ≡ 0xF8000000 / 2 ^ 21)
    × ((fp : ℕ) → fp - (512 - {save} / 4096 % 512) ≡ local fp {i})
transfer-{i} = (refl, refl, refl, refl, λ fp. omega)
"""
        if i == 5:
            mutations.append((f"({read} ≡ {src})", f"({read-65536} ≡ {src})", "transfer-5"))
        if i == 7:
            mutations.append((f"512 - {save} / 4096", f"512 - {save+32768} / 4096", "transfer-7"))
    return result, mutations


def combined(main, nine, a, b):
    reg = "0"
    for i in reversed(range(6)):
        reg = f"cond (ltb i {i+1}) (literal {a[11+i]}) ({reg})"
    continuation = main + 24*4
    target = b[24]
    proof = f"""
abbrev pub registers : ℕ → ℕ
registers i = {reg}

abbrev pub parameters : ℕ → ℕ
parameters i = cond (ltb i 6) (registers i)
    (cond (ltb i 7) (literal {a[17]}) (cond (ltb i 8) (literal {a[19]}) (literal {a[21]})))

abbrev pub call-sp : ℕ → ℕ
call-sp start = start - 16 - immediate {a[2]} - immediate {a[7]}

pub linked-handoff : (start base : ℕ) (m : Bytes) →
    448 ≤ start → start < 2 ^ 64 → start % 16 ≡ 0 → base + {continuation} < 2 ^ 64 →
    let sp = call-sp start in
    let fp = sp - 16 in
    let lr = base + {continuation} in
    let args = store 8 (store 8 (store 8 m (sp + unsigned-offset {a[18]}) (literal {a[17]}))
                            (sp + unsigned-offset {a[20]}) (literal {a[19]}))
                            (sp + unsigned-offset {a[22]}) (literal {a[21]}) in
    let saved = save 9 fp registers (enter sp (start - 16) lr args) in
    ((fp - immediate {b[2]}) % 16 ≡ 0)
    × (sp + immediate {a[25]} ≡ start - 16 - immediate {a[2]})
    × (load 8 saved (fp - (512 - {target} / 4096 % 512)) ≡ 42)
    × (load 8 saved fp ≡ start - 16)
    × (load 8 saved (fp + 8) ≡ lr)
unfolding pack
linked-handoff start base m room word aligned fits =
    let sp = call-sp start in
    let live : (i : ℕ) → i < 6 → registers i ≡ parameters i = λ i valid. grind in
    let fact = nine sp (start - 16) (base + {continuation}) parameters registers m
                    omega omega omega live fits omega in
    let link : sp - 16 + 8 ≡ sp - 8 = omega in
    (omega, omega, fact.0 8 omega omega, fact.1, rw link fact.2)
"""
    return proof, [
        (f"load 8 saved (fp - (512 - {target} / 4096", f"load 8 saved (fp - (512 - {target+32768} / 4096", "linked-handoff"),
        ("(load 8 saved (fp + 8) ≡ lr)", "(load 8 saved (fp + 8) ≡ lr + 4)", "linked-handoff"),
    ]


def comparisons(main, nine, a, b):
    result = ""
    mutations = []
    for i in range(8):
        start = 25 + i*13 + (3 if i >= 6 else 0)
        row = b[start:start+12]
        distance = 16 if i in (5, 7) else 13
        # The false path is not taken. Pin both local edges, including NOP.
        if row[2:5] != (0x1A9F07F1, 0xB3401E26, 0xD3401CC6) or row[7:11] != (
                0xF10000DF, 0x54000060, 0xD503201F, 0x14000002):
            raise ValueError(("review predicate", i))
        result += f"""
pub test-{i} : ({row[0]} ≡ 0xF84003A6 + (512 - (24 + 8 * {i})) * 4096)
    × ({row[1]} ≡ 0xF10000DF + {i+1} * 1024)
    × ({row[5]} ≡ 0xF80003A6 + (512 - (104 + 8 * {i})) * 4096)
    × ({row[6]} ≡ 0xF84003A6 + (512 - (104 + 8 * {i})) * 4096)
    × ({row[11]} / 2 ^ 26 ≡ 5)
    × (8 + ({row[8]} / 32 % 524288) + ({row[11]} % 2 ^ 26) ≡ {distance})
test-{i} = (refl, refl, refl, refl, refl, refl)
"""
        if i == 5:
            mutations.append((f"({row[11]} % 2 ^ 26) ≡ 16)\ntest-5",
                              f"({row[11]-1} % 2 ^ 26) ≡ 16)\ntest-5", "test-5"))
    result += f"""
pub literals : (i : ℕ) → i < 8 → parameters i ≡ suc i
literals i small = grind

abbrev pub at-entry : ℕ → ℕ → ℕ → Bytes → Bytes
at-entry sp parent link m =
    save 9 (sp - 16) registers (enter sp parent link (pack 3 sp parameters m))

pub branch-path : (sp parent link : ℕ) (m : Bytes) →
    240 ≤ sp → sp % 16 ≡ 0 → outgoing sp 3 ≤ 2 ^ 64 →
    parent < 2 ^ 64 → link < 2 ^ 64 →
    Taken 8 (sp - 16) (at-entry sp parent link m)
branch-path sp parent link m room align limit fits ret =
    let live : (i : ℕ) → i < 6 → registers i ≡ parameters i = λ i valid. grind in
    let fact = nine sp parent link parameters registers m room align limit live ret fits in
    all-taken (sp - 16) (at-entry sp parent link m) omega
        (λ i valid. fact.0 i omega (omega (literals i valid)) ∙ literals i valid)
"""
    return result, mutations


def epilogues(main, nine, a, b):
    if b[135:138] != (0xF85A83A6, 0xF81A03A6, 0xF85A03A6):
        raise ValueError("child result reload")
    if a[27:29] != (0xF81E83A6, 0xF85E83A6):
        raise ValueError("caller result reload")
    for tail in (a[29:], b[138:]):
        if tail != (0x910003BF, 0xA8C17BFD, 0xD65F03C0):
            raise ValueError("review epilogue SP, LDP or RET")
    return f"""
abbrev pub restored : ℕ → ℕ → ℕ
restored w fp = fp + 8 * (w / 32768 % 128)

pub return-path : (start base parent ret : ℕ) (m : Bytes) →
    448 ≤ start → start < 2 ^ 64 → start % 16 ≡ 0 →
    base + {main+96} < 2 ^ 64 → parent < 2 ^ 64 → ret < 2 ^ 64 →
    let fp = start - 16 in
    let sp = call-sp start in
    let link = base + {main+96} in
    let original = enter start parent ret m in
    let child = at-entry sp fp link original in
    let done = finish (sp - 16) child in
    let x = load 8 done (sp - 16 - 96) in
    let out = caller-word fp done x in
    Taken 8 (sp - 16) child
    × (restored {b[139]} (sp - 16) ≡ sp)
    × (load 8 done (sp - 16) ≡ fp)
    × (load 8 done (sp - 16 + 8) ≡ link)
    × (load 8 out (fp - 24) ≡ 42)
    × (load 8 out fp ≡ parent)
    × (load 8 out (fp + 8) ≡ ret)
    × (restored {a[30]} fp ≡ start)
return-path start base parent ret m room fits aligned pc-limit p l =
    let fp = start - 16 in
    let sp = call-sp start in
    let link = base + {main+96} in
    let original = enter start parent ret m in
    let child = at-entry sp fp link original in
    let done = finish (sp - 16) child in
    let x = load 8 done (sp - 16 - 96) in
    let live : (i : ℕ) → i < 6 → registers i ≡ parameters i = λ i valid. grind in
    let entry = nine sp fp link parameters registers original omega omega omega live pc-limit omega in
    let offset : sp - 16 + 8 ≡ sp - 8 = omega in
    let end = child-return (sp - 16) fp link child omega (entry.0 8 omega omega) entry.1 (rw offset entry.2) in
    let unchanged : (i : ℕ) → fp ≤ i → done i ≡ original i =
        λ i high. end.3 i omega
            ∙ above 9 (sp - 16) registers (enter sp fp link (pack 3 sp parameters original)) omega i omega
            ∙ intact sp fp link (pack 3 sp parameters original) omega i omega
            ∙ (outside 3 sp parameters original i).1 omega in
    let old = read_same 8 original done fp (λ i low high. unchanged i low)
        ∙ load_before 8 8 (store 8 m fp parent) (start - 8) ret fp omega
        ∙ roundtrip 8 m fp parent p in
    let addr : fp + 8 ≡ start - 8 = omega in
    let back = read_same 8 original done (fp + 8) (λ i low high. unchanged i omega)
        ∙ rw addr (roundtrip 8 (store 8 m fp parent) (start - 8) ret l) in
    let out = caller-return fp parent ret x done omega (omega end.0) old back in
    (branch-path sp fp link original omega omega omega omega pc-limit,
     omega, end.1, end.2, out.0 ∙ end.0, out.1, out.2, omega)
""", [
        (f"restored {a[30]} fp", f"restored {a[30]-32768} fp", "return-path"),
        ("(load 8 out (fp - 24) ≡ 42)", "(load 8 out (fp - 24) ≡ 41)", "return-path"),
    ]
