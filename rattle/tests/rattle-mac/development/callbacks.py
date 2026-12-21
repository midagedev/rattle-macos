# SPDX-License-Identifier: Apache-2.0
"""Check that C-only entry points survive edits to their dependencies."""
import os
import signal
import argparse
import tempfile

from check import BIN, LIB, ROOT, compare_session, edit, interrupt, run

APP = """
unsafe extern "C" {
    safe fn invoke(n: u8) -> u8;
}

#[unsafe(no_mangle)]
pub extern "C" fn from_c(n: u8) -> u8 { mylib::next(n) }

fn main() -> u8 { invoke(41) }
"""
C = """
#include <stdint.h>
extern uint8_t from_c(uint8_t);
uint8_t invoke(uint8_t n) { return from_c(n); }
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true")
    flags = ["--baseline"] if parser.parse_args().baseline else []
    os.nice(10)
    signal.signal(signal.SIGTERM, interrupt)
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        edit("invoke.c", C)
        for src in ("invoke.c", *(ROOT/f"compiler/backend/runtime/darwin/{name}.c"
                                  for name in ("shim", "threads"))):
            run("cc", "-arch", "arm64", "-c", src)
        cmd = [BIN, "build", "--unproved", *flags, "--target", "aarch64-macos",
               "--threads", "1", "--crate-name", "app", "mylib=lib.rt", "app=app.rt,mylib"]
        for mode in ("--incremental", "--watch"):
            edit("lib.rt", LIB)
            edit("app.rt", APP)
            compare_session(mode, cmd, [
                (None, None, 42),
                ("lib.rt", LIB.replace("n + 1", "n + 0"), 41),
                ("lib.rt", LIB.replace("n + 1", "n + missing"), None),
                ("lib.rt", LIB, 42),
            ], extra=("invoke.o",))


if __name__ == "__main__":
    main()
