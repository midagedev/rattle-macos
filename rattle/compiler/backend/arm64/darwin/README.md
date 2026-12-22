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

The proofs use the `Arm64` model, `arm64_theory` and `arm64_loading` of roscopeco/rattle at da0d20e22, which are
not in this repository. Put this folder beside them in `rattle/compiler/backend/arm64/`, add

```python
C['arm64_darwin']=['compiler/backend/arm64/darwin/src/lib.rt',*C['arm64_loading'][1:-3],'arm64_loading','base','mir','std']
```

to its `prove.py`, and run the steps `iface`, `contracts` and `theorem` for `arm64_darwin`.

`tests/wrong.py` makes wrong changes, each of which has to be refused at its own step, and lets `grind` look for a
contradiction in the premises. `tests/compare.py` compares `parse` with `otool` and `dyld_info`.

## Origins

`MachO.antt`, `Dyld.antt` and `System.antt` are based on `refinement/darwin` of eugenebokhan/rattle at ddc716f99.
The structure of `IsDarwin` and `is_darwin` is that of upstream's `IsLinux`. Each file says so.
