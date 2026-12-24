"""reoffset.py SRC.bin DST.bin OFFSET: the same model with another rank_offset."""
import struct, sys
src, dst, off = sys.argv[1], sys.argv[2], float(sys.argv[3])
d = bytearray(open(src, "rb").read())
n = struct.unpack_from("<H", d, 10)[0]
for i in range(n):
    tag, at, size = struct.unpack_from("<4sII", d, 16 + 12 * i)
    if tag == b"PARM":
        assert size == 12
        print("was", struct.unpack_from("<f", d, at + 8)[0])
        struct.pack_into("<f", d, at + 8, off)
open(dst, "wb").write(d)
