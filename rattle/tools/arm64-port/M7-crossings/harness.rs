// SPDX-License-Identifier: Apache-2.0
// Small stand-ins for IDs, declarations and precomputed dependency edges.
// The marked algorithms below are supplied by check.py from this checkout.
use std::collections::{HashMap, HashSet};
type ItemId = usize;
#[derive(Clone, Copy)]
enum Visible { All }
mod object {
    pub fn foreign_id(s: &str) -> usize { s.parse().unwrap() }
}
mod foreign {
    #[derive(Clone, Copy)]
    pub enum Role { Import, ShimImport, Entry, ThreadEnd }
    pub fn adapter_name(s: &str) -> String { (2000 + s.parse::<usize>().unwrap()).to_string() }
}
use foreign::Role;
#[derive(Clone)]
struct Crossing { id: usize, role: Role, symbol: Option<String>, name: String }
impl Crossing {
    fn constant_of(id: usize) -> usize { 1000 + id }
    fn function(&self) -> usize { self.id }
    fn name(&self) -> &String { &self.name }
    fn symbol(&self) -> Option<&String> { self.symbol.as_ref() }
    fn role(&self) -> Role { self.role }
}
struct Node { id: usize, edges: Vec<usize> }
impl Node {
    fn add_mentioned(&self, _: Visible, q: &mut Vec<usize>) { q.extend(&self.edges); }
    fn add_reachable(&self, q: &mut Vec<usize>) { q.extend(&self.edges); }
}
struct Bodies {
    functions: Vec<Node>, declarations: Vec<Node>, foreign: Vec<String>
}
impl Bodies {
    fn refresh_mac_summaries(&mut self) {}
    // All declarations in these fixtures are statics.
    fn mac_reached(crates: &[Bodies], mut roots: Vec<usize>) -> HashSet<usize> {
        for c in crates { roots.extend(c.declarations.iter().map(|d| d.id)); }
        reached_in(crates, roots, Visible::All)
    }
    // REMOVE
}
// REACH
fn roots_for(crates: &mut Vec<Bodies>, main: usize, crossings: Vec<Crossing>) -> Vec<usize> {
    let mut roots = vec![main];
    for crossing in &crossings {
        // ENTRY
    }
    // ROOTS

fn trial(case: usize, reverse: bool) {
    let mut crossings = vec![];
    for (id, role, symbol) in [
        (1, Role::Import, Some(51)), (2, Role::ShimImport, Some(51)),
        (3, Role::Import, Some(53)), (4, Role::ThreadEnd, None),
        (5, Role::Entry, Some(55)), (6, Role::Import, Some(56)),
    ] {
        if id == 5 && case & 1 == 0 { continue; }
        crossings.push(Crossing {id, role, symbol: symbol.map(|v| v.to_string()), name:id.to_string()});
    }
    if reverse { crossings.reverse(); }
    let mut declarations: Vec<_> = crossings.iter().map(|c| Node {
        id: Crossing::constant_of(c.id), edges: vec![]
    }).collect();
    if case & 2 != 0 { declarations.push(Node { id: 100, edges: vec![6] }); }
    let functions = vec![
        Node {id:0, edges:if case & 4 != 0 {vec![1]} else {vec![]}},
        Node {id:4, edges:vec![7]},
        Node {id:7, edges:if case & 8 != 0 {vec![8, 2]} else {vec![8]}},
        Node {id:8, edges:vec![7]},
        Node {id:5, edges:if case & 16 != 0 {vec![3]} else {vec![]}},
    ];
    let all = [51,53,56,2001,2002,2003,2006,999];
    let names = || all.iter().map(usize::to_string).collect();
    let mut crates = vec![Bodies {functions, declarations, foreign:names()},
                          Bodies {functions:vec![], declarations:vec![], foreign:names()}];
    let roots = roots_for(&mut crates, 0, crossings.clone());
    let hosted = case & 7 != 0;
    let live = |id| match id {
        1 => case & 4 != 0, 2 => hosted && case & 8 != 0,
        3 => case & 17 == 17, 4 => hosted, 5 => case & 1 != 0, 6 => case & 2 != 0,
        _ => unreachable!(),
    };
    for c in crossings {
        assert_eq!(roots.contains(&c.id), live(c.id));
        assert_eq!(roots.contains(&(1000 + c.id)), live(c.id));
        assert_eq!(crates[0].declarations.iter().any(|d| d.id == 1000 + c.id), !hosted || live(c.id));
    }
    for c in &crates {
        for id in all {
            let needed = match id {
                51 => live(1) || live(2), 53 => live(3), 56 => live(6),
                999 => true, _ => live(id - 2000),
            };
            assert_eq!(c.foreign.contains(&id.to_string()), !hosted || needed);
        }
    }
}

fn main() {
    for case in 0..32 { for reverse in [false,true] { trial(case,reverse); } }
}
