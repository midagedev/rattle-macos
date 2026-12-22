// SPDX-License-Identifier: Apache-2.0

use std::hint::black_box;

unsafe extern "C" {
    safe fn narrow(a: i8, b: u8, c: i16, d: u16, e: bool) -> i64;
    safe fn many(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64, g: i64, h: i64, i: i8, j: i16, k: i32) -> i64;
    safe fn mix(a: f32, b: f64, c: i32) -> f64;
    safe fn call_back(f: extern "C" fn(i64) -> i8, x: i64) -> i64;
    safe fn tenth(x: i64) -> i8;
    safe fn getpid() -> i32;
    safe fn digits(count: i32, variadic: (), a: i64, b: f64) -> i64;
    safe fn get_digits() -> extern "C" fn(i32, (), i64, f64) -> i64;
    safe fn boxed(a: i64, b: i64, c: i64, d: i64, e: i64, f: i64, g: i64, h: i64, i: Byte, j: i8) -> i64;
}

#[repr(C)]
struct Byte {
    value: i8,
}

extern "C" fn low_byte(x: i64) -> i8 {
    x as i8
}

#[unsafe(no_mangle)]
extern "C" fn exported_byte(x: i64) -> i8 {
    (x >> 8) as i8
}

static IN_STATIC: extern "C" fn(i64) -> i8 = low_byte;

fn main() {
    // Each of these has bits above the ones that it keeps, which have to be gone when C reads its register.
    let (a, b) = (black_box(0x1FD_i64) as i8, black_box(0x3C8_i64) as u8);
    let (c, d) = (black_box(0x1FED4_i64) as i16, black_box(0x1EA60_i64) as u16);
    println!("narrow {}", narrow(a, b, c, d, black_box(true)));
    println!("many {}", many(1, 2, 3, 4, 5, 6, 7, 8, black_box(-9), black_box(-10), black_box(-11)));
    println!("mix {}", mix(1.5, 4.0, -2) as i64);
    println!("call_back {}", call_back(low_byte, 0x1FE));
    println!("exported {}", call_back(exported_byte, 0x1FD03));
    println!("imported {}", call_back(tenth, -70));
    println!("static {} {}", call_back(IN_STATIC, 0x1FC), IN_STATIC(0x1FB));
    println!("libSystem {}", getpid() > 0);
    println!("variadic {} {}", digits(2, (), 3, 4.0), get_digits()(2, (), 5, 6.0));
    println!("boxed {}", boxed(1, 2, 3, 4, 5, 6, 7, 8, Byte { value: black_box(-9) }, black_box(-10)));
}
