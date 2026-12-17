"""Package our own seven ROM regions in MAME's larger neodrift socket layout."""
import sys
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

MIB = 1 << 20

def pack(program: Path, graphics: Path, audio: Path, dest: Path):
    # MAME maps the second half of P1 at $000000, with the first bank at $200000.
    data = program.read_bytes()
    if len(data) > MIB:
        raise ValueError("The game must fit in the 1 MiB fixed program window")
    raw = bytes([255]) * MIB + data.ljust(MIB, b'\xff')
    p = bytearray(len(raw))
    p[::2], p[1::2] = raw[1::2], raw[::2]
    parts = {
        'p1': (p, 2 * MIB),
        's1': ((graphics / 's1.bin').read_bytes(), MIB // 8),
        'm1': ((audio / 'm1.bin').read_bytes(), MIB // 8),
        'v1': ((audio / 'gen/v1.bin').read_bytes(), 2 * MIB),
        'v2': ((audio / 'gen/v2.bin').read_bytes(), 2 * MIB),
        'c1': ((graphics / 'c1.bin').read_bytes(), 4 * MIB),
        'c2': ((graphics / 'c2.bin').read_bytes(), 4 * MIB),
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(dest.with_suffix('.tmp'), 'w') as archive:
        for part, (payload, capacity) in parts.items():
            if len(payload) > capacity:
                raise ValueError(f'{part} exceeds capacity')
            info = ZipInfo(f'213-{part}.{part}')
            info.external_attr = 0o100644 << 16
            archive.writestr(info, payload.ljust(capacity, b'\0'), ZIP_DEFLATED, 9)
    dest.with_suffix('.tmp').replace(dest)

if __name__ == '__main__':
    pack(*(Path(p) for p in sys.argv[1:]))
