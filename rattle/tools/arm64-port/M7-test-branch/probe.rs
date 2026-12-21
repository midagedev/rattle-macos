// SPDX-License-Identifier: Apache-2.0
// Appended to the native encoder root in a temporary directory.
fn main() {
    let mut comparisons = 0u64;
    for bits in [14, 19] {
        let limit = 1i64 << (bits + 1);
        let encode = if bits == 14 { imm::branch14 } else { imm::branch19 };
        for d in [-limit-4, -limit-1, limit, limit+4, i64::MIN, i64::MAX] {
            assert_eq!(encode(d), None);
        }
        for d in -limit..limit {
            let field = encode(d);
            if d % 4 != 0 { assert_eq!(field, None); continue; }
            let scaled = (d >> 2) as u32 & ((1 << bits) - 1);
            assert_eq!(field, Some(scaled));
            for nz in [false, true] {
                for rt in 0..32 {
                    if bits == 19 {
                        for size in [Size::W, Size::X] {
                            let word = branch::compare_branch(size, nz, rt, field.unwrap());
                            let opcode = if size == Size::X { 0xb4 } else { 0x34 };
                            assert_eq!(word, ((opcode + nz as u32) << 24) + 32 * scaled + rt);
                            comparisons += 1;
                        }
                    } else {
                        for bit in 0..64 {
                            let word = branch::test_branch(nz, rt, bit, field.unwrap());
                            let opcode = 0x36 + nz as u32 + (bit / 32) * 128;
                            assert_eq!(word, (opcode << 24) + (bit % 32) * 524288 + 32 * scaled + rt);
                            comparisons += 1;
                        }
                    }
                }
            }
        }
    }
    assert_eq!(comparisons, 134217728);
    println!("{comparisons} register/bit branch combinations passed");
}
