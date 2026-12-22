# SPDX-License-Identifier: Apache-2.0
"""Bind selected upstream IsVerified quotations to native VTyped proofs."""
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from verdict_dependencies import evidence, witness, read_module, read_modules
sys.path.pop(0)
sys.path.insert(0, str(HERE.parent / 'M7-replay'))
from retained import load
from boundary import Reader, read_program, item_id, checked
sys.path.pop(0)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def printed(cache, name, checker, *, expand=True, infos=None):
    path = cache / (name + '.oantt')
    cmd = [checker, 'print', '-j', '1']
    info = infos[name] if infos and name in infos else read_module(path, checker)
    if name == 'Program':
        theorem, = [g for g in info['interface']['globals'] if g['name'] == 'theorem']
        require(theorem['kind'] == 'def' and not theorem['private'] and not theorem['axiom']
                and theorem['kernel'].get('sealed') == 'Program.theorem', 'missing verdict seal')
    else:
        code, = [g for g in info['interface']['globals'] if g['name'] == 'code']
        require(code['kind'] == 'def' and not code['private'] and not code['axiom']
                and code['kernel'].get('def') == name + '.code', 'missing quotation')
    if infos is not None:
        infos[name] = info
    if not expand:
        return
    # Only Program and the two small, selected quotation modules need text.
    text = subprocess.check_output([*cmd, path], text=True)
    require('--@ seal ' + info['seal'] in text.splitlines(), 'inconsistent module seal')
    return text


def nat(n):
    raw = n.to_bytes((n.bit_length() + 7) // 8, 'little')
    return '(lit nat [' + raw.hex(' ') + '])'


def terms(ty, values):
    tail = f'((def "RattleGenerated.Terms.nil" 0) {ty})'
    for value in reversed(values):
        tail = f'((((def "RattleGenerated.Terms.cons" 0) {ty}) {value}) {tail})'
    return tail


def statement(names, depth, main, crate):
    code = terms('(record "RattleGuarantees.Crates.CrateCode")',
                 [f'(def "{name}.code")' for name in names])
    target = '(def "RattleLanguage.Target.x86_64")'
    instance = f'((def "RattleSpecs.ThisTarget.targeting") {target})'
    claim = '(record "RattleGuarantees.Verified.IsVerified" 0 0)'
    for arg in (target, f'(rec (max_type_depth {nat(depth)}))',
                '(def "RattleLinux.SystemCalls.linux_calls")',
                '(record "RattleLinuxInputs.Inputs.Inputs")',
                '(def "RattleLinuxInputs.Inputs.linux_loader")', code, nat(main),
                f'((def "Rattle-{crate}-contracts.main-guarantee" 𝓁) {instance})'):
        claim = f'({claim} {arg})'
    return (f'sealed "Program.theorem" {{𝓁}} : (Sub (let unnamed-variable '
            f'(record "RattleSpecs.ThisTarget.ThisTarget") {instance} {claim}) '
            '(sym "Program.@{theorem}") ((def "Program.theorem.@unfolding" 𝓁) *))')


def group_keys(data, units):
    # Slice with the proof driver's stable order. Lower layers are serialized
    # before the main layer in the input and in reverse order in the verdict.
    r = Reader(checked(data))
    r.take(12)
    require(r.count() == len(units), 'layer count')
    groups = {}
    names = []
    for i, unit in enumerate(units):
        crate = unit.path.stem
        require(re.fullmatch('[A-Za-z0-9_-]+', crate), 'unsafe crate name')
        base = 'Quoted-' + crate
        if i and units[i-1].path == unit.path:
            ordinal = sum(u.path == unit.path for u in units[i+1:])
            base += '-lower' + str(ordinal)
        require(base not in groups, 'ambiguous layer name')
        rows, original = {}, {}
        r.unit(rows)
        src = Reader(unit.data)
        src.unit(original)
        src.finish()
        require(list(rows.items()) == [(k, v) for k, v in original.items() if k in rows],
                'changed retained layer ' + base)
        groups[base] = [int.from_bytes(k, 'little') for k, v in rows.items() if v[0] == 'function']
        names.append(base)
    return names, groups


def match_verdict(text, names, depth, main, crate):
    line, = [s for s in text.splitlines() if s.startswith('sealed "Program.theorem" ')]
    refs = re.findall(r'\(def "(Quoted-[^"]+)\.code"\)', line)
    require(len(refs) == len(names), 'quoted layer count')
    for ref, name in zip(refs, names):
        require(re.fullmatch(re.escape(name) + r"(?:\.piece'[0-9]+)?", ref), 'quoted layer order')
    require(line == statement(refs, depth, main, crate), 'unexpected IsVerified statement')
    return dict(zip(names, refs))


def quotation(text, module, keys, key):
    def rhs(name):
        prefix = f'"{module}.{name}" = '
        result, = [s[len(prefix):] for s in text.splitlines() if s.startswith(prefix)]
        return result
    pair = '(Sg (0 (data "Prim.Native.Nat.ℕ")) (1 (record "RattleLanguage.Syntax.{}")))'
    fields = []
    for name, ty in [('types', 'TypeDefinition'), ('impls', 'Impl'), ('functions', 'Function'),
                     ('statics', 'Static'), ('thread_locals', 'ThreadLocal')]:
        entries = []
        if name == 'functions':
            entries = [f'(rec (0 {nat(k)}) (1 (def "{module}.function-{i}")))'
                       for i, k in enumerate(keys)]
        typ = '(record "RattleLanguage.Syntax.Static")' if name == 'statics' else pair.format(ty)
        fields.append(f'({name} {terms(typ, entries)})')
    require(rhs('code') == '(rec ' + ' '.join(fields) + ')', 'unexpected quoted code ' + module)
    return rhs('function-' + str(keys.index(key)))


def parse(text):
    # Only literal, closed constructor trees. No variable, binder, arbitrary
    # definition reference, implicit argument or escape is accepted.
    tokens = iter(re.findall(r'\(|\)|\[[^\]]*\]|[^()\s\[]+', text))

    def node(start, depth):
        require(depth < 96 and start != ')', 'malformed quotation')
        if start != '(':
            return start
        children = []
        for tok in tokens:
            if tok == ')':
                return children
            children.append(node(tok, depth + 1))
        raise ValueError('unfinished quotation')

    result = node(next(tokens), 0)
    require(next(tokens, None) is None, 'trailing quotation data')
    return result


CONSTRUCTORS = {
    'Ty': 'int non_null usize unit raw_pointer bool', 'IntTy': 'u8 u32',
    'Body': 'seq skip', 'Statement': 'call assign return cond', 'Operand': 'constant copy',
    'FunctionRef': 'function', 'BinaryOp': 'add sub gt lt bit_or bit_and bit_xor', 'Mode': 'strict',
    'Rvalue': 'binary operand',
}


def literal(t):
    require(isinstance(t, list) and len(t) >= 2, 'expected constructor')
    op = t[0]
    if op == 'rec':
        fields = [x[0] for x in t[1:]]
        require(fields in (['generics', 'parameters', 'result', 'variables', 'body'],
                           ['parameter_count', 'terms']), 'unexpected record')
        return 'record { ' + ''.join(f'{k} = {literal(v)}; ' for k, v in t[1:]) + '}'
    if op == 'lit':
        require(len(t) == 3 and t[1] == 'nat', 'expected natural')
        value = int.from_bytes(bytes.fromhex(t[2][1:-1]), 'little')
        require(nat(value) == '(lit nat ' + t[2] + ')' and value < 2**64, 'invalid natural')
        return str(value)
    if op == 'con':
        m = re.fullmatch(r'"RattleLanguage\.Syntax\.(\w+)"\."RattleLanguage\.Syntax\.(\w+)"', t[1])
        require(m and m[2] in CONSTRUCTORS.get(m[1], '').split(), 'unsupported constructor')
        args = [literal(arg) for arg in t[2:]]
        if m[2] == 'seq':
            a, b = args
            return f'({a} ⨾ {b})'
        prefix = 'Ty.' if m[1] == 'Ty' else 'Statement.' if m[2] == 'cond' else ''
        name = prefix + m[2]
        return '(' + ' '.join([name, *args]) + ')'
    values = []
    while isinstance(t[0][0], list):
        ((cons, element), head), t = t
        require(cons == ['def', '"RattleGenerated.Terms.cons"', '0'], 'unexpected list cell')
        values.append((element, literal(head)))
    nil, end = t
    require(nil == ['def', '"RattleGenerated.Terms.nil"', '0'] and end in
            [['data', f'"RattleLanguage.Syntax.{ty}"'] for ty in ['Term', 'Operand', 'Ty', 'GenericArg']]
            and all(element == end for element, _ in values), 'unexpected list type')
    return '[ ' + ', '.join(x for _, x in values) + ' ]' if values else '[]'


HEADER = """from RattleLanguage.Syntax use Function, Ty, u8, u32, copy, constant, skip, assign,
    binary, add, sub, strict, return, call, function, ◌⨾◌
from std.List use [], ◌∷◌
from std.Path use ◌≡◌, refl, ap, ◌∙◌
"""


PAIR_HEADER = "from RattleLanguage.Syntax use Statement, operand, lt, gt, bit_and, bit_or, bit_xor\n"


def selected(verdict, checker, units=None, *, tags=None):
    data = verdict.read_bytes()
    depth, key, items = read_program(data)
    units = load(verdict.parent) if units is None else units
    infos, bindings = {}, {}
    names, keys = group_keys(data, units)
    cache = verdict.with_name(verdict.name + '.cache')
    kind, label, top = items[key]
    crate = label.decode().split('::')[0]
    require(kind == 'function' and label == (crate + '::main').encode()
            and key == item_id(label), 'unexpected entry')
    text = printed(cache, 'Program', checker, infos=infos)
    main = int.from_bytes(key, 'little')
    refs = match_verdict(text, names, int.from_bytes(depth, 'little'), main, crate)
    require(len(top) in (58, 69, 79), 'only one or two direct u8 calls supported')
    at = 32 if len(top) == 79 else 30
    target = top[at:at+8]
    kind, leaf, body = items[target]
    require(kind == 'function' and target == item_id(leaf) and
            len(body) in ((48, 49, 72) if len(top) == 69 else (56,)),
            'expected direct u8 leaf')
    infos.update(read_modules([cache / (module + '.oantt') for module in refs.values()], checker))
    for stem, module in refs.items():
        if main not in keys[stem] and int.from_bytes(target, 'little') not in keys[stem]:
            printed(cache, module, checker, expand=False, infos=infos)
    out = {}
    for name, ident in [('entry', key), ('leaf', target)]:
        stem = 'Quoted-' + items[ident][1].decode().split('::')[0]
        module = refs[stem]
        k = int.from_bytes(ident, 'little')
        term = quotation(printed(cache, module, checker, infos=infos), module, keys[stem], k)
        bindings[name] = module, keys[stem].index(k), items[ident][1]
        out[name] = (k, literal(parse(term)), items[ident][2])
    pairs = evidence(cache, checker, infos, units, bindings)
    if tags is not None:
        tags.update(pairs)
    return out


def declarations(out):
    return ''.join(f'\nabbrev pub quoted-{name} : Function\nquoted-{name} = {term}\n'
                   for name, (_, term, _) in out.items())


def supports(report):
    top = report.get('entry')
    if not top:
        return False
    child = next((s for s in report['functions'] if s['name'] == top['callee']), None)
    if not child or child['bits'] != 8:
        return False
    arithmetic = type(child['minus']) is bool
    if 'second' not in top:
        return arithmetic and child['literal'] is not None
    return (not top.get('twice') and child['literal'] is None and
            (arithmetic or type(child.get('select')) is bool or
             (type(child.get('logical')) is int and child['logical'] in range(3))))


def render(verdict, report, checker, *, units=None):
    require(supports(report), 'expected supported direct u8 calls')
    tags = {}
    out = selected(verdict, checker, units, tags=tags)
    top = report['entry']
    i, child = next((n, s) for n, s in enumerate(report['functions']) if s['name'] == top['callee'])
    require(type(top['result']) is int and 0 <= top['result'] < 256, 'invalid status')
    header = HEADER + (PAIR_HEADER if 'second' in top else '')
    _, table = (HERE / 'Tables.antt').read_text().split('\n\n', 1)
    proof = header + f"""from Prim.Native.String use String
from Prim.Native.Nat use ℕ
from RattleDenotation.Platform use SystemCall
from RattleGuarantees.Crates use CrateCode, link
from RattleGuarantees.Verified use with_statics, IsVerified, Loader, StartsWith, loaded
from RattleGuarantees.Guarantee use IsCorrect, Claim
from RattleLanguage.Limits use CompilationConfig
from RattleLanguage.Syntax use Static
from RattleLanguage.Target use Target, x86_64
from std.List use List
from std.Option use Option, none
from std.Path use sym
from Rattle.mir.specs.VLinkOrder use agrees
from Rattle.mir.specs.VPlatform use valid, limits
from Rattle.mir.specs.VLib use groups, verified-index, entry-evidence
from Rattle.mir.specs.VLoad use program, model
from Rattle.mir.specs.VBundle use same, function-units
from Rattle.mir.specs.VLookup use resolved
from Rattle.mir.specs.VTyped use selected-program, parsed-entry, parsed-{i}, only-result, known-result, can-return
from Rattle.mir.specs.VExitClaim use CanReturn, ensures, verified-exit
from Rattle.mir.specs.VUniqueResults use Unique
from Rattle.mir.specs.Probe use decoded
from RattleDenotation.Program use Program
from RattleLanguage.Value use int
from RattleIntegers.Integer use pos
from std.Option use some
""" + table + witness(tags) + declarations(out)
    for name, row, parser, evidence in [('entry', top, 'entry', '1'), ('leaf', child, i, '0.1')]:
        key = out[name][0]
        require(type(row['pos']) is int and row['pos'] >= 0 and
                key == int.from_bytes(item_id(row['name'].encode()), 'little'), 'wrong selected key')
        proof += f"""
pub installed-{name} : selected-program.functions {key} ≡ some quoted-{name}
installed-{name} =
    ap (λ (p : Program). p.functions {key}) (same decoded) ∙
    resolved decoded program groups {key} {row['pos']} quoted-{name}
        verified-index entry-evidence.{evidence} refl parsed-{parser}.1
"""
    return proof + f"""
pub quoted-outcome :
    (selected-program.functions {out['entry'][0]} ≡ some quoted-entry) ×
    (selected-program.functions {out['leaf'][0]} ≡ some quoted-leaf) ×
    Unique selected-program {out['entry'][0]} (int u8 (pos {top['result']}))
quoted-outcome = (installed-entry, installed-leaf, only-result)

abbrev pub upstream : (String → Option SystemCall) → List Static → Program
upstream calls extra =
    with_statics extra (link x86_64 limits calls (function-units decoded groups))

pub upstream-lookup : (calls : String → Option SystemCall) (extra : List Static) →
    (read-tags ≡ shown-tags) ×
    ((upstream calls extra).functions {out['entry'][0]} ≡ some quoted-entry) ×
    ((upstream calls extra).functions {out['leaf'][0]} ≡ some quoted-leaf)
upstream-lookup calls extra =
    let cs = function-units decoded groups in
    let tables = relink-functions model limits cs selected-program
        (agrees model valid limits cs) calls extra in
    (same-bodies,
     ap (λ (f : ℕ → Option Function). f {out['entry'][0]}) tables ∙ installed-entry,
     ap (λ (f : ℕ → Option Function). f {out['leaf'][0]}) tables ∙ installed-leaf)

-- The same two functions have a unique silent return in this program
-- even after choosing the system call table and adding loader statics.
pub upstream-result : (calls : String → Option SystemCall) (extra : List Static) →
    Unique (upstream calls extra) {out['entry'][0]} (int u8 (pos {top['result']}))
upstream-result calls extra =
    let pair = upstream-lookup calls extra in
    known-result (upstream calls extra) pair.1 pair.2

pub upstream-path : (calls : String → Option SystemCall) (extra : List Static) →
    CanReturn (upstream calls extra) {out['entry'][0]} {top['result']}
upstream-path calls extra =
    let pair = upstream-lookup calls extra in
    can-return (upstream calls extra) pair.1 pair.2

-- Apply a claim only at the same program and entry. The two quoted
-- function lookups suffice even when other crate contents differ.
abbrev pub Installed : Program → Type 0
Installed p = (p.functions {out['entry'][0]} ≡ some quoted-entry) ×
    (p.functions {out['leaf'][0]} ≡ some quoted-leaf)

pub consume-claim {{κ μ}} : (p : Program) (claim : Claim {{κ, μ}}) →
    IsCorrect p {out['entry'][0]} claim → Installed p →
    ∥ claim.ensures {top['result']} [] ∥₁
consume-claim p claim ok both =
    ensures p {out['entry'][0]} claim ok {top['result']} (can-return p both.0 both.1)

pub consume-verified {{κ μ}} : (target : Target) (config : CompilationConfig)
    (calls : String → Option SystemCall) {{Input : Type 0}} (loader : Loader Input)
    (units : List CrateCode) (claim : Input → Claim {{κ, μ}}) →
    IsVerified target config calls loader units {out['entry'][0]} claim →
    (i : Input) →
    let base = link target config calls units in
    StartsWith loader base {out['entry'][0]} i →
    Installed (loaded loader base {out['entry'][0]} i) →
    ∥ (claim i).ensures {top['result']} [] ∥₁
consume-verified target config calls loader units claim ver i starts both =
    let p = loaded loader (link target config calls units) {out['entry'][0]} i in
    verified-exit target config calls loader units {out['entry'][0]} claim ver i starts
        {top['result']} (can-return p both.0 both.1)
"""
