# macOS for the arm64 proofs

A model of macOS as far as a linked program needs it: the executable file, what `dyld` leaves in memory, and
libSystem. It stands where upstream has the model of Linux.

| File | Contents | Trusted |
|---|---|---|
| `specs/MachO.antt` | `parse`: segments, entry point and pointers, read from the file's bytes | yes |
| `specs/Dyld.antt` | `IsLoaded file process`: the process at the entry point | yes |
| `specs/System.antt` | `IsDarwin`: when a service is due, and what a call changes | yes |
| `lemmas/System.antt` | `is_darwin`: a kernel that is as `IsDarwin` says | proved |
| `lemmas/Example.antt` | Small code beside a libSystem, where every premise of `IsDarwin` holds | proved |
| `specs/Writing.antt` | `IsWritten plan body file`: the bytes of an executable, for a plan of its parts | no |
| `lemmas/Parsing.antt` | `parses`: `parse` finds the plan in those bytes | proved |
| `lemmas/Linked.antt` | `linked_image`: what the linker laid out is an `Image` once such a file is loaded | proved |
| `lemmas/Complete.antt` | Any plain program has such a file, a process that loads it, and an image | proved |
| `lemmas/Start.antt` | `start_runs`: start code in arm64 words that writes the settings, run on the processor's model | proved |
| `lemmas/Starts.antt` | `starts_program`: where the linker puts it, that code leaves memory that is `Started` | proved |
| `lemmas/Witness.antt` | `a_whole_program`: one program, from its file to its functions, with no premise left | proved |

"No" means that nothing false can follow from a mistake there: `parses` is what ties it to `MachO.antt`.

## What the theorems leave open

- `Writing.antt` describes the bytes. No Rattle code writes them yet; `tests/run.py` does so in Python.
- The start code is for a program whose constants hold no pointers. It has no loop that fills them in.
- It stops at a `brk` where `main` would be called. So nothing is proved yet about calling `main`, or about calling
  libSystem from start code: the linker has no symbol for the table of libSystem's addresses. `tests/run.py` does
  call by way of the table.
- A plan holds one table of 1 to 2048 imports, names below 1 KiB, a file below 4 GiB and no alignment past
  16 KiB. `Complete.antt` also wants no thread locals.
- The signature's bytes are free in `IsWritten`, so nothing is proved about them.
- `arm64_loading`'s `linked_implements` takes `HasProgram`, which is about a process of x86's Linux. On macOS
  `linked_image` stands in its place, and `image_implements` does the rest.

## What is assumed

The processor's model, foreign C code and AnTT are trusted elsewhere. Of macOS this folder assumes the
following.

**The file** (`MachO.antt`)

1. A file that `parse` takes is read by the kernel and `dyld` as `parse` reads it. `tests/compare.py` compares
   it with Apple's tools on a few programs.
2. The commands that `parse` skips (symbols, exports, function starts, versions, the signature) change neither
   memory nor the entry point.
3. Nothing of the program runs before its entry point. `parse` refuses initializers, thread locals and
   interposing sections.
4. The signature isn't modelled. An unsigned file, or one with a wrong signature, doesn't start, and then
   nothing is claimed.

**The process at the entry point** (`Dyld.antt`)

5. All segments move by one slide, a multiple of 16 KiB. They stay below 2^47 less a page.
6. Each segment has its bytes of the file, then zeros. `dyld` then writes each listed pointer once: the address
   of a libSystem function, or an address in the image. It changes nothing else in the segments.
7. The rights are those the file asks for, and a segment with `SG_READ_ONLY` is read-only once `dyld` is done.
8. libSystem's functions lie outside the image, at multiples of 4. Nobody interposes them.
9. The main thread's stack is apart from the image, may be written, and is as large as the file asks. SP is in
   it, at a multiple of 16.
10. The entry point gets `argc`, `argv` and `envp` in X0 to X2. Both lists end in a null pointer, `envp` starts
    where `argv` ends, and the strings end in a zero.

**libSystem** (`System.antt`)

11. Nine functions do what their row in `service_for` says: `_exit`, `mmap`, `munmap`, `read`, `write`,
    `sched_yield`, `os_sync_wait_on_address`, `os_sync_wake_by_address_any` and `_all`.
12. A call returns to X30, and keeps SP, X19 to X29 and the low halves of V8 to V15.
13. It may write below SP, in `errno`, and in libSystem's own memory. The kernel's interface can't say this, so
    it's a rule for programs: SP must have 64 KiB below it that the program doesn't use, in no stack of MIR's.
14. A failed call gives -1. Its number is in `errno`, which isn't modelled.
15. A word of zeros ends the process as a panic does, and `BRK #1` as an overflow does.
16. `os_sync_wait_on_address` needs macOS 14.4.

Not described: `pthread_create` and the other thread functions, timeouts, signals, `errno`, and calls other than
those nine.

## Checking

The proofs use `Arm64`, `arm64_theory`, `arm64_loading` and `arm64_witness` of roscopeco/rattle at da0d20e22, which are
not in this repository. Put this folder beside them in `rattle/compiler/backend/arm64/`, add

```python
C['arm64_darwin']=['compiler/backend/arm64/darwin/src/lib.rt',*C['arm64_loading'][1:-3],'arm64_loading','arm64_witness','base','mir','std']
```

to its `prove.py`, and run the steps `iface`, `contracts` and `theorem` for `arm64_darwin`. `Slots.antt` and
`Witness.antt` also need these changes in `arm64_witness`, which prove nothing new:

- `unfoldable` on `copy_lines`, `fill_lines`, `compare_lines` and `remainder_lines` in `Routines.antt`
- `pub` on `is_own_slot` in `Layout.antt`
- `pub` on `declarations`, `sample_program`, `source`, `needs_of`, `choices`, `holds`, `fits` and `region` in
  `Program.antt`

`tests/wrong.py` makes wrong changes, each of which has to be refused at its own step, and lets `grind` look for a
contradiction in the premises. `tests/wrong_program.py` does the first for `Slots.antt` and `Witness.antt`.
`tests/compare.py` compares `parse` with `otool` and `dyld_info`. `tests/run.py` writes files as `Writing.antt`
says, and runs them. One has the start code of `Start.antt`, and exits with a number made from what it stored.

## Origins

`MachO.antt`, `Dyld.antt` and `System.antt` are based on `refinement/darwin` of eugenebokhan/rattle at ddc716f99.
The structure of `IsDarwin` and `is_darwin` is that of upstream's `IsLinux`.
`Image.antt`, `Writing.antt` and the signature in `run.py` follow roscopeco/rattle at da0d20e22, and the program of
`Witness.antt` is that of its `arm64_witness`. Each file says so.
