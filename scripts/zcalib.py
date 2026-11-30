"""Check the BRender depth -> ZBMP convention on a real background dump (SECONDTAKE_DUMP_BKGD).
Prints statistics only (no pixels): for floor pixels (ray hits y=0), how many stored values match
each candidate convention within a tolerance."""
import math, struct, sys
raw = open(sys.argv[1], 'rb').read()
head, _, rest = raw.partition(b'\nzbmp ')
lines = head.decode().splitlines()
h, y, fov = float(lines[0].split()[1]), float(lines[0].split()[3]), int(lines[0].split()[5])
m = list(map(float, lines[1].split()[1:]))
R = [m[0:3], m[3:6], m[6:9]]; T = m[9:12]
cb, _, blob = rest.partition(b'\n')
bo, osk, xl, yt, w, hh = struct.unpack_from('<6h', blob, 0)
z = struct.unpack_from('<%dH' % (w * hh), blob, 12)
fovr = fov / 65536.0 * 2 * math.pi
scale = 1 / math.tan(fovr / 2); aspect = w / hh
print(f"hither={h} yon={y} fov={fov} ({math.degrees(fovr):.1f} deg) size={w}x{hh} cam=({T[0]:.2f},{T[1]:.2f},{T[2]:.2f})")
def v_of(d): return (y + h) / (y - h) - 2 * y * h / ((y - h) * d)
conv = {'offset 32768+v*32767': lambda d: 32768 + v_of(d) * 32767, 'signed v*32767': lambda d: (v_of(d) * 32767) % 65536,
        'linear (d-h)/(y-h)*65535': lambda d: (d - h) / (y - h) * 65535}
hits = {k: 0 for k in conv}; n = 0; samples = []
for py in range(0, hh, 2):
    for px in range(0, w, 2):
        xn = (px + 0.5 - w / 2) / (w / 2); yn = (hh / 2 - (py + 0.5)) / (hh / 2)
        dc = (xn * aspect / scale, yn / scale, -1.0)
        dw = [sum(dc[i] * R[i][j] for i in range(3)) for j in range(3)]
        if dw[1] >= -1e-6: continue
        t = -T[1] / dw[1]
        if t <= h or t >= y: continue
        s = z[py * w + px]
        if s == 0xFFFF: continue
        n += 1
        for k, f in conv.items():
            if abs(f(t) - s) <= 64: hits[k] += 1
        if len(samples) < 6 and py > hh * 0.8 and px % 100 == 0: samples.append((px, py, round(t, 2), s, round(conv['offset 32768+v*32767'](t))))
print(f"floor-ray pixels checked: {n}")
for k, v in hits.items(): print(f"  {k}: {v} within +-64 ({100*v/max(n,1):.1f}%)")
print("samples (px,py,depth,stored,pred_offset):", samples)
