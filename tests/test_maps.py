import struct

import pytest

from s301.maps import load


def text(s):
    return bytes([len(s)]) + s.encode()


def test_load(tmp_path):
    words = ["Map", "levels", "level", "name", "x", "y", "width", "height", "solids", "innerText", "entities", "player"]
    n = lambda w: struct.pack("<h", words.index(w))
    num = lambda w, v: n(w) + b"\x03" + struct.pack("<i", v)
    rle = b"\x03\x01\n\x02" + b"1"  # boş satır, sonra iki duvar
    solids = n("solids") + b"\x01" + n("innerText") + b"\x07" + struct.pack("<h", 4) + rle[1:] + struct.pack("<h", 0)
    player = n("player") + b"\x02" + num("x", 8) + num("y", 16) + struct.pack("<h", 0)
    entities = n("entities") + b"\x00" + struct.pack("<h", 1) + player
    level = (n("level") + b"\x05" + n("name") + b"\x06" + text("lvl_1") + num("x", -8) + num("y", 24) + num("width", 24)
             + num("height", 16) + struct.pack("<h", 2) + solids + entities)
    data = (text("CELESTE MAP") + text("p") + struct.pack("<h", len(words)) + b"".join(map(text, words))
            + n("Map") + b"\x00" + struct.pack("<h", 1) + n("levels") + b"\x00" + struct.pack("<h", 1) + level)
    file = tmp_path / "a.bin"
    file.write_bytes(data)
    room = load(file)["1"]
    assert (room.x, room.y, room.w, room.h) == (-8, 24, 24, 16)
    assert room.solids.tolist() == [[False] * 3, [True, True, False]]
    assert room.entities == [{"x": 8, "y": 16, "tur": "player"}]
    file.write_bytes(text("BASKA"))
    with pytest.raises(ValueError):
        load(file)
