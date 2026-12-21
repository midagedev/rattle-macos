// SPDX-License-Identifier: Apache-2.0
//! Offline layout oracle. All PCs are instruction indices in the original text.
use std::collections::BTreeMap;
use std::io::{self, Read};
use std::thread;

#[derive(Clone, Copy, Debug)]
struct Edge {
    at: i64,
    to: i64,
    word: u32,
}

fn fits(d: i64, bits: u32) -> bool {
    let half = 1_i64 << (bits - 1);
    (-half..half).contains(&d)
}

fn target(pc: i64, word: u32) -> i64 {
    if word & 0xff000010 == 0x54000000 {
        pc + (((word << 8) as i32 >> 13) as i64)
    } else {
        assert_eq!(word & 0x7c000000, 0x14000000);
        pc + (((word << 6) as i32 >> 6) as i64)
    }
}

#[derive(Debug, PartialEq)]
struct Plan {
    words: Vec<(u32, Option<u32>)>,
    rounds: usize,
    evaluated: usize,
}

// A change at boundary p shifts original positions >= p. Keep only
// boundaries that actually move, never a pairwise distance matrix.
struct Layout(Vec<(i64, i64)>);
impl Layout {
    fn new(changes: &BTreeMap<i64, i64>) -> Self {
        let mut sum = 0;
        Self(
            changes
                .iter()
                .map(|(&p, &delta)| {
                    sum += delta;
                    (p, sum)
                })
                .collect(),
        )
    }

    fn pc(&self, p: i64) -> i64 {
        let i = self.0.partition_point(|&(start, _)| start <= p);
        p + if i == 0 { 0 } else { self.0[i - 1].1 }
    }
}

fn solve(
    edges: &[Edge],
    mut changes: BTreeMap<i64, i64>,
    workers: usize,
    full: bool,
) -> Result<Plan, &'static str> {
    let mut plan = Plan {
        words: edges.iter().map(|e| (e.word, None)).collect(),
        rounds: 0,
        evaluated: 0,
    };
    let mut previous: Vec<_> = edges.iter().map(|e| e.to - e.at).collect();
    loop {
        let layout = Layout::new(&changes);
        let mut dirty = Vec::new();
        for (i, e) in edges.iter().enumerate() {
            let d = layout.pc(e.to) - layout.pc(e.at);
            if full || previous[i] != d {
                dirty.push((i, d));
                previous[i] = d;
            }
        }
        plan.rounds += 1;
        plan.evaluated += dirty.len();
        let chunk = dirty.len().div_ceil(workers).max(1);
        let batches = thread::scope(|scope| {
            let words = &plan.words;
            let jobs: Vec<_> = dirty
                .chunks(chunk)
                .map(|batch| {
                    scope.spawn(move || {
                        let mut proposals = Vec::new();
                        for &(i, d) in batch {
                            let w = edges[i].word;
                            let conditional = w & 0xff000010 == 0x54000000;
                            let old_long = words[i].1.is_some();
                            if conditional && !old_long && fits(d, 19) {
                                proposals.push((
                                    i,
                                    (0x54000000 | ((d as u32 & 0x7ffff) << 5) | (w & 15), None),
                                ));
                            } else if conditional {
                                if w & 15 >= 14 {
                                    return Err("cannot invert AL/NV");
                                }
                                // Skip the next word for the inverse condition.
                                // A forward promotion moves its own target too.
                                let jump = d - 1 + i64::from(!old_long && d > 0);
                                if !fits(jump, 26) {
                                    return Err("needs veneer");
                                }
                                proposals.push((
                                    i,
                                    (
                                        0x54000040 | ((w & 15) ^ 1),
                                        Some(0x14000000 | (jump as u32 & 0x3ffffff)),
                                    ),
                                ));
                            } else {
                                if !fits(d, 26) {
                                    return Err("needs veneer");
                                }
                                proposals
                                    .push((i, ((w & 0xfc000000) | (d as u32 & 0x3ffffff), None)));
                            }
                        }
                        Ok(proposals)
                    })
                })
                .collect();
            jobs.into_iter()
                .map(|h| h.join().unwrap())
                .collect::<Result<Vec<_>, _>>()
        })?;
        let mut promoted = false;
        for (i, replacement) in batches.into_iter().flatten() {
            if replacement.1.is_some() && plan.words[i].1.is_none() {
                *changes.entry(edges[i].at + 1).or_default() += 1;
                promoted = true;
            }
            plan.words[i] = replacement;
        }
        if !promoted {
            // Independent signed-field decoding, even for reused instructions.
            for (e, &(a, b)) in edges.iter().zip(&plan.words) {
                let site = layout.pc(e.at);
                let dest = layout.pc(e.to);
                if let Some(jump) = b {
                    assert_eq!(a & 15, (e.word & 15) ^ 1);
                    assert_eq!(target(site, a), site + 2);
                    assert_eq!(jump >> 26, 5);
                    assert_eq!(target(site + 1, jump), dest);
                } else {
                    let mask = if e.word >> 24 == 0x54 {
                        0xff00001f
                    } else {
                        0xfc000000
                    };
                    assert_eq!(a & mask, e.word & mask);
                    assert_eq!(target(site, a), dest);
                }
            }
            return Ok(plan);
        }
        assert!(plan.rounds <= edges.len());
    }
}

fn compare(edges: &[Edge], changes: BTreeMap<i64, i64>) -> Plan {
    let serial = solve(edges, changes.clone(), 1, true).unwrap();
    let parallel = solve(edges, changes, 4, false).unwrap();
    assert_eq!(serial.words, parallel.words);
    assert_eq!(serial.rounds, parallel.rounds);
    parallel
}

fn main() {
    let mut buf = String::new();
    io::stdin().read_to_string(&mut buf).unwrap();
    let mut changes = BTreeMap::new();
    let mut edges = Vec::new();
    let mut expected = Vec::new();
    for line in buf.lines() {
        let row: Vec<i64> = line
            .split_whitespace()
            .map(|x| x.parse().unwrap())
            .collect();
        match row[..] {
            [at, word, new_delta] => {
                expected.push(new_delta);
                let word = u32::try_from(word).unwrap();
                edges.push(Edge {
                    at,
                    to: target(at, word),
                    word,
                });
            }
            [after] => {
                assert!(changes.insert(after, -2).is_none());
            }
            _ => panic!("invalid row"),
        }
    }
    let edits = changes.len();
    let plan = compare(&edges, changes);
    for ((a, b), d) in plan.words.iter().zip(expected) {
        assert_eq!(b.map_or_else(|| target(0, *a), |w| target(1, w)), d);
    }
    println!(
        "{edits} folds, {} edges, {} re-encoded, {} reused, {} rounds",
        edges.len(),
        plan.evaluated,
        edges.len() * plan.rounds - plan.evaluated,
        plan.rounds
    );
}

#[test]
fn cascade() {
    // B grows first, which pushes A just beyond the positive limit.
    let edges = [
        Edge {
            at: 0,
            to: 262143,
            word: 0x547fffe0,
        },
        Edge {
            at: 10,
            to: 262153,
            word: 0x547fffe1,
        },
        Edge {
            at: 262144,
            to: 0,
            word: 0x5480000d,
        },
    ];
    let plan = compare(&edges, BTreeMap::from([(262150, 1)]));
    assert_eq!(plan.rounds, 3);
    assert!(plan.words.iter().all(|w| w.1.is_some()));
}

#[test]
fn boundaries() {
    for bits in [19, 26] {
        let half = 1 << (bits - 1);
        assert!(fits(-half, bits) && fits(half - 1, bits));
        assert!(!fits(-half - 1, bits) && !fits(half, bits));
    }
    let edge = Edge {
        at: 0,
        to: 33554431,
        word: 0x95ffffff,
    };
    assert_eq!(
        solve(&[edge], BTreeMap::from([(1, 1)]), 4, false),
        Err("needs veneer")
    );
    let always = Edge {
        at: 0,
        to: 262143,
        word: 0x547fffee,
    };
    assert_eq!(
        solve(&[always], BTreeMap::from([(1, 1)]), 4, false),
        Err("cannot invert AL/NV")
    );
    assert_eq!(compare(&[edge], BTreeMap::from([(0, 4)])).evaluated, 0);
}

#[test]
fn exhaustive_small_layouts() {
    // Enumerate every choice of short/long forms without using Layout or solve.
    // A feasible competitor must contain every promotion the solver chose.
    for seed in 0..32_i64 {
        let edges: Vec<_> = (0..6_i64)
            .map(|i| {
                let slack = (seed * (i + 1) + i * i) % 7;
                let (at, to) = if i % 2 == 0 {
                    (i * 5, i * 5 + 262143 - slack)
                } else {
                    (262144 + i * 5, i * 5 + slack)
                };
                Edge {
                    at,
                    to,
                    word: 0x54000000 | (((to - at) as u32 & 0x7ffff) << 5) | i as u32,
                }
            })
            .collect();
        let changes = BTreeMap::from([(12, seed % 3), (1000, seed % 5), (262150, seed % 2)]);
        let plan = compare(&edges, changes.clone());
        let mut chosen = 0usize;
        for (i, w) in plan.words.iter().enumerate() {
            if w.1.is_some() {
                chosen |= 1 << i;
            }
        }
        let mut found = false;
        for mask in 0usize..64 {
            let pc = |p: i64| {
                p + changes.range(..=p).map(|(_, d)| *d).sum::<i64>()
                    + edges
                        .iter()
                        .enumerate()
                        .filter(|(i, e)| e.at < p && mask & (1 << i) != 0)
                        .count() as i64
            };
            if edges.iter().enumerate().all(|(i, e)| {
                let d = pc(e.to) - pc(e.at);
                if mask & (1 << i) != 0 {
                    (-33554432..33554432).contains(&(d - 1))
                } else {
                    (-262144..262144).contains(&d)
                }
            }) {
                assert_eq!(chosen & mask, chosen);
                found |= chosen == mask;
            }
        }
        assert!(found);
    }
}
