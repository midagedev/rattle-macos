// SPDX-License-Identifier: Apache-2.0
include!(concat!(env!("OUT_DIR"), "/rattle_bindings.rs"));

fn main() {
    // Safety: both exports accept all u64 values and retain no references.
    unsafe {
        assert_eq!(top::top_twice(u64::MAX), 1);
        assert_eq!(top::top_twice(40), 42);
        assert_eq!(base::base_increment(41), 42);
    }
}
