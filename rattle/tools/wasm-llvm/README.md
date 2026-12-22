# Rattle to WebAssembly, through LLVM

`build.sh` turns a crate's MIR into a WebAssembly module: a program, or a library whose functions JavaScript calls.
`../variant-b-llvm/mir2ll.py` lowers the MIR, and LLVM and Binaryen do the rest. No proof covers the result.

    build.sh out.wasm --library core.rtm os.rtm access.rtm heap.rtm global.rtm alloc.rtm std.rtm mine.rtm

It needs LLVM with its wasm64 compiler-rt, and Binaryen. `build.sh` says which versions and which variables it reads.

## A library

A crate without a `main` that exports functions, and that names its allocator:

    #[global_allocator]
    static HEAP: std::alloc::Heap = std::alloc::Heap;

    #[unsafe(no_mangle)]
    pub extern "C" fn twice(n: u32) -> u32 { n * 2 }

    import { load } from './module.mjs';
    const { exports, memory } = await load(fetch('out.wasm'));
    exports.twice(21); // 42

`module.mjs` says how values cross. A panic is a `RattleError` with the message, and ends that instance: load another.
There are no threads, so the page needs no cross-origin isolation.

Without `module.mjs`: the module imports `rattle.panic(address, length)`, which gets the message and must throw, and
nothing else unless the crate asks for more. `PANIC_MODULE` names another module than `rattle`.

## Pointers

Rattle's pointers have 64 bits and stay so. Binaryen makes the memory an ordinary 32-bit one at the end, so the engine
needs no memory64.

## Refused

The build fails for these, unless `--traps` asks for a trap in their place:

- threads and coroutines
- a recursion that nests its type without end (more than 512 levels)
- in an exported or imported signature: structs, slices and 128-bit integers

`mul_add` works in a program and throws in a library. A system call that `module.mjs` doesn't know answers ENOSYS.

## Tests

`tests/mir.sh OUT` needs `rattle`, and keeps what upstream's interpreter says of each program. `node tests/check.mjs OUT`
needs LLVM and Binaryen, and rattle-wasm's host to run the programs (`RATTLE_WASM_HOST`). It compares output and
outcome, then calls a library.
