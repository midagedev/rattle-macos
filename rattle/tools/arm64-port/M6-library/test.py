# SPDX-License-Identifier: Apache-2.0
from replay import load_index
from scan import fingerprint, fragments


def reject(data):
    try:
        load_index(data, "compiler", lambda _: b"x")
    except ValueError:
        return
    raise AssertionError(data)


def run():
    def expr(x, y):
        return [(36, 6, b"", 3), (0, 0, x, 0), (0, 77, b"*", 0), (0, 0, y, 0)]
    xx, yy, xy = expr(b"x", b"x"), expr(b"y", b"y"), expr(b"x", b"y")
    assert list(fragments(xx, 4)) == [(0, 4, 4)]
    assert fingerprint(xx, True) == fingerprint(yy, True) != fingerprint(xy, True)
    assert fingerprint(xx, False) != fingerprint(yy, False)
    rows = [{"key": key, "fingerprint": "78"} for key in ("a", "b")]
    data = {"schema": 1, "compiler": "compiler", "target": "aarch64-macos", "templates": rows}
    assert load_index(data, "compiler", lambda _: b"x") == {"78": {b"a", b"b"}}
    reject(dict(data, schema=2))
    reject(dict(data, compiler="stale"))
    reject(dict(data, target="x86_64-linux"))
    reject(dict(data, templates=rows + rows))
    reject(dict(data, templates=[dict(rows[0], fingerprint="79")]))
    print("AST slots, collision and stale-index checks passed")


if __name__ == "__main__":
    run()
