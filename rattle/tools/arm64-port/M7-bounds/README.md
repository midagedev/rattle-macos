# M7.4 · Checked 64-bit array loads and stores

Run `ANTT=/absolute/path/to/antt python3 -B check.py` in this directory.
Six mutations change the stride, permit address wrap, accept the first
invalid index, replace the stored value with zero, reverse the load
comparison or halve the load width. Each must fail at
the named theorem.

The [byte model](../M7-memory/) supplies little-endian loads and stores.
For an eight-byte aligned base and an exclusive end at most 2^64, every
valid index yields an aligned address without wrap. A checked write of a
64-bit value reads back exactly and preserves every byte of every other
element. An out-of-range index, including zero for an empty array, leaves
memory unchanged in this model.

The read guard uses [CMP and LO](../M7-flags/) with 64-bit index and
length. Invalid reads yield none. For valid indices, a checked read
following a checked write returns the written value. The caller must
establish the allocation, permissions, guard and register values. The
proof assumes sequential, fault-free memory and leaves the relation to
emitted instructions and the failure continuation open.
