# RMPE: a program that its users can change

**Status: a design. Nothing of the format or the runner is built, and work on it starts after [M7](../tools/arm64-port/M7/README.md).**
Some parts that it needs exist already; [the table below](#what-exists-today) says which.

An `.rmpe` file holds a whole Rattle program: its source, the compiled forms between the source and machine code,
its proofs, and optionally machine code for some systems. A small runner starts it on a Mac, on Linux and later on Windows.
A user can point at something in the running program and ask for a change. An agent makes it, the change is proved,
and it goes in while the program runs. The user can then share *the change*, and others can combine it with changes of their own.

The file is an [MPEDB](https://github.com/punnerud/mpedb) database, so the same technology also stores the program's data.

## Goals

- **One package for several systems.** The runner makes the machine code that a package lacks.
- **Made for agents.** An agent finds the code behind an element, its contracts and who uses it, by queries and not by reading everything.
- **Changes are what people share.** A change is small, says what it touches, and can be combined with others.
- **Only what a change affects is done again,** from the source text down to machine code.
- **Undo.** Every change can be taken out again, and the data follows.

It isn't a sandbox by itself, and it isn't a way to hide source code.

## What is in a package

Everything is stored once, under the hash of its content. A version of the program is a list of hashes, so two versions share all that is equal.

| Table | Key | Holds |
|---|---|---|
| `source` | hash of the text | A source file, or one item of it |
| `item` | hash of its tokens | A function, type, contract or lemma: its crate and path, what it writes and what it reads |
| `mir` | item, compiler, target | The item's MIR |
| `code` | MIR, backend, target | Machine code with its relocations. May be empty: the runner fills it |
| `proof` | item, statement | The checked statement, its axioms, and the hash of what was checked |
| `map` | code | Where each piece of machine code comes from: MIR, item, file number and byte offset |
| `change` | hash of the change | See [below](#a-change) |
| `version` | hash of the version | The items of a version, the version before it, and the changes between them |
| `lens` | two versions | How the state moves from one to the other, and back |

The source is optional. Without it, a program can still be run and moved to another system, but its users can't change it.

### Two files when a program is distributed

macOS and Windows expect a signature on a program, and a signed file can't change. So a distributed program has two files:

- **`app.rmpe`**: the package. It's signed and never written to.
- **`app.rmpe-data`**: the program's data, the user's own changes, and the machine code made on this computer.

During development, one file can hold both. A package can also be put behind the runner in an ordinary executable, for people who only
want to double-click.

## Running it

1. The runner checks the signature and the hashes, and picks the version to run.
2. For each function that's called, it takes machine code for this system from the package or from the data file. If there is none,
   it compiles the function's MIR and keeps the result.
3. Code that was made for another compiler version is made again. It's never trusted because of its name.

A package should hold machine code for the common systems, so that the first start is fast. MIR is then the way to other systems and to changes.

**The proof is about MIR.** Rattle's verdict already checks MIR, and `rattle verdict --mir` writes what it checked. So a package can hold exactly what was
proved. What the machine then runs is covered only if the backend is proved too. That's what M7 is about, and the reason that it comes first.

**MIR depends on the target today,** as `cfg`, layouts and the size of `usize` do. The first version of the format therefore holds MIR for each target.
A form that fits all targets is an open question.

## A change

A change is a record of its own, not a new copy of the program:

| Field | What for |
|---|---|
| Base version | What it was made on |
| New, changed and removed items | The change itself, with source |
| Reads | The contracts, types and bodies that it relies on |
| Proof | That the new items keep their contracts, on that base |
| Lens | How the state moves, if a type of the state changed |
| Access | What it asks for that the program didn't have: files, network, foreign code |
| Reason | The user's wish in words, and what the change is meant to do |
| Author | A signature |

It never holds a user's data. The tool that exports a change must check that, because code and data can be in the same file.

### Combining changes

The check is the one in [PARALLEL-AGENTS.md](PARALLEL-AGENTS.md) and `merge_check.py`: it compares what each change writes with what the others write and read.

| Two changes | What happens |
|---|---|
| touch different items, and neither reads what the other promises | They are combined, with no question |
| one changes a body that the other calls | They are combined, and the user is told, as the behaviour can differ while every contract holds |
| one changes a contract or a type that the other reads | The other's proof is made again. If it fails, an agent or a person looks at it |
| change the same item in different ways | A collision. An agent proposes a combination, and a person decides |

The combined program is then built and proved before anyone uses it. The quick check decides what to try. It isn't a proof.

A new version of the program is one more change: the user's own changes are moved onto it by the same rules.

### Taking a change in

1. The user sees the reason, the author, what the change touches and what access it asks for.
2. The combined version runs beside the current one, on copies of the data, and the differences are shown.
3. The user accepts, and the new code goes in while the program runs. [HOTSWAP.md](HOTSWAP.md) describes the swap.
4. The user can undo it later. The [lens pair](../../hotswap/README.md) moves the data back, including what was written in between.

An action that can't be undone, such as a payment or a sent message, is never done by the version that is only being tried.

## Why MPEDB

- **Several processes at once.** The old version, the new one and the agent's tool can read the same file while one writes.
- **Code and data change together.** A new version and the moved data can be one transaction: both are there, or neither.
- **It survives a killed process,** and has a mode in which an acknowledged write is on the disk.
- **Hashes are the natural key,** and its reversible transforms (rRETL) have the same shape as moving state between versions.
- **It runs on Linux, macOS and Windows.**

MPEDB is written in Rust, is at version 0.1.x, and isn't proved. It has to stand in the list of what is trusted. [mpedb-rattle](https://github.com/punnerud/mpedb-rattle)
plans to prove some of its kernels.

## Security

- **A proof doesn't make a stranger's change harmless.** It shows that the code keeps its contracts, not that they are what you want.
  So new access is always shown and has to be allowed, and a change without any still has an author.
- **Weaker contracts count as access.** A change that removes a promise is shown as such, even if everything is proved.
- **The text in a package is data for an agent, not instructions.** Source comments, reasons and names come from strangers, and the agent that
  works on a package must not follow orders in them.
- **Machine code from others is only used if its signer is trusted.** Otherwise the runner makes it from MIR.
- **Proofs from others are checked, not believed.** Making them again is always possible. Checking a stored proof with a small proved kernel would be faster; that is being measured.
- **Rights are split.** The program itself can write data, but not code or versions. Only the runner writes those, after the user's answer.
- **macOS** needs a signature or a permission for machine code made on the computer. **iOS** doesn't allow it, so a package for iOS must have all its code in advance.

## What exists today

| Part | State |
|---|---|
| Verdict on MIR, and `--mir` | In the compiler |
| `merge_check.py`: can two changes be combined? | On `main` |
| Store of proofs and compiled crates by hash | In use in development, per crate and step |
| State that moves between versions and back, proved in AnTT | On `main`, as a [model with a small demo](../../hotswap/README.md) |
| From an element in a running program to its code, edit, compare, swap, undo | Works for an example program on macOS, not on `main` yet |
| Several agents that change one running program | Tried with the example; a shared trial version is being tested |
| Rebuilding single functions | Measured and planned, not built |
| macOS and Linux from one compiler | Planned, right after M7 |
| The format, the runner, export and import of changes | **Not built** |

## Stages

1. **After M7: both targets in one compiler.** Without that, a runner can only serve one system.
2. **A package that can be read.** `rattle` writes source, items, MIR, proofs and the map to an `.rmpe` file, and an ordinary build can be made from it, byte for byte equal to one from the source tree.
3. **A runner.** It starts a package, compiles what is missing, and keeps it in the data file.
4. **Changes.** Export, import, the check and the combination, first between two users of the same example.
5. **Live.** Changes are taken in and undone while the program runs, with its data in MPEDB.
6. **Windows,** and packages inside ordinary executables.

Each stage is useful by itself. Stage 2 has to show the size of a package and the time to a first start, compared with an ordinary program, before stage 3 begins.

## Open questions

- Can one form of MIR serve all targets, with a proof that it means the same on each?
- How much larger is a package with source, MIR and proofs than a program? Are the full proofs in it, or only their statements and hashes?
- How long may an old change live? After many versions its base is far away, and the reads that it recorded may be gone.
- How does a user find changes that others have made, and what shows that they are worth using?
- How are licences kept when changes from many authors are combined?
- MIR's format follows the compiler's version. Is an old package compiled by an old compiler, or rebuilt from its source?
- Which parts of MPEDB have to be proved before a program's proof can say something about its stored data?
