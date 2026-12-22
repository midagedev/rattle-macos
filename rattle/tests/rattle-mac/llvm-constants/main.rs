// SPDX-License-Identifier: Apache-2.0

//! Constants whose fields are all `u8`, or that have none: MIR writes them as bytes, with no tag.
//! And the bits of a signaling NaN, which a conversion would make quiet.

use std::hint::black_box;

#[derive(Clone, Copy, PartialEq, Debug)]
enum Side {
    Left,
    Right,
    Up,
}

#[derive(Clone, Copy, PartialEq, Debug)]
enum Mixed {
    Empty,
    Byte(u8),
    Two(u8, u8),
    Word(u32),
    Last,
}

#[repr(i16)]
#[derive(Clone, Copy)]
enum Coded {
    Low = -300,
    High = 1000,
}

#[derive(Clone, Copy, PartialEq, Debug)]
struct Bytes {
    a: u8,
    b: u8,
    c: u8,
}

static SIDES: [Side; 4] = [Side::Up, Side::Right, Side::Left, Side::Up];
static SAME: [Side; 5] = [Side::Right; 5];
static MIXED: [Mixed; 5] = [Mixed::Last, Mixed::Byte(7), Mixed::Two(8, 9), Mixed::Word(70000), Mixed::Empty];
static CODED: [Coded; 2] = [Coded::High, Coded::Low];
static BYTES: (Bytes, u32, (u8, u8), [u8; 3]) = (Bytes { a: 1, b: 2, c: 3 }, 4, (5, 6), [7, 8, 9]);
static NICHES: [Option<Side>; 3] = [None, Some(Side::Up), Some(Side::Left)];
static NESTED: [Option<Option<bool>>; 3] = [None, Some(None), Some(Some(true))];
static RESULTS: [Result<u8, u8>; 3] = [Err(9), Ok(8), Err(0)];
static SLICES: &[&[Option<u8>]] = &[&[Some(1), None], &[], &[Some(0), Some(255)]];
static POINTERS: [Option<&u8>; 2] = [None, Some(&77)];

trait Has {
    const SIDE: Side;
    const MIXED: Mixed;
}

impl Has for u8 {
    const SIDE: Side = Side::Up;
    const MIXED: Mixed = Mixed::Byte(200);
}

impl Has for u16 {
    const SIDE: Side = Side::Right;
    const MIXED: Mixed = Mixed::Last;
}

fn of<T: Has>() -> (Side, Mixed) {
    (T::SIDE, T::MIXED)
}

const SIGNALING: f32 = f32::from_bits(0x7fa00001);
const NEGATIVE: f32 = f32::from_bits(0xffa00001);

fn main() {
    println!("{:?} {:?}", SIDES, SAME[black_box(4)]);
    println!("{:?}", MIXED);
    println!("{} {}", CODED[black_box(0)] as i32, CODED[black_box(1)] as i32);
    println!("{:?}", BYTES);
    println!("{:?} {:?} {:?}", NICHES, NESTED, RESULTS);
    println!("{:?} {:?}", SLICES, POINTERS);
    println!("{:?} {:?}", of::<u8>(), of::<u16>());
    println!("{}", black_box(&Side::Left) != &Side::Right);
    println!("{:x} {:x}", black_box(SIGNALING).to_bits(), black_box(NEGATIVE).to_bits());
}
