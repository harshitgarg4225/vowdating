"""Small SVG drawing helpers shared by both scenes."""
import math


def n(x):
    s = f"{x:.1f}"
    return s[:-2] if s.endswith(".0") else s


def pt(p):
    return f"{n(p[0])},{n(p[1])}"


def smooth(pts):
    """Catmull-Rom spline through pts as a cubic Bezier path string."""
    d = "M " + pt(pts[0])
    m = len(pts)
    for i in range(m - 1):
        p0 = pts[i - 1] if i > 0 else pts[i]
        p1, p2 = pts[i], pts[i + 1]
        p3 = pts[i + 2] if i + 2 < m else p2
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += f" C {pt(c1)} {pt(c2)} {pt(p2)}"
    return d


def poly(pts, fill, extra=""):
    return f'<polygon points="{" ".join(pt(p) for p in pts)}" fill="{fill}" {extra}/>'


def path(d, fill, extra=""):
    return f'<path d="{d}" fill="{fill}" {extra}/>'


def line(d, stroke, w, extra=""):
    return (f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{n(w)}" '
            f'stroke-linecap="round" stroke-linejoin="round" {extra}/>')


def limb(pts, w, color, extra=""):
    return line("M " + " L ".join(pt(p) for p in pts), color, w, extra)


def ell(cx, cy, rx, ry, fill, extra=""):
    return f'<ellipse cx="{n(cx)}" cy="{n(cy)}" rx="{n(rx)}" ry="{n(ry)}" fill="{fill}" {extra}/>'


def rect(x, y, w, h, fill, rx=0, extra=""):
    return f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" rx="{n(rx)}" fill="{fill}" {extra}/>'


def group(items, transform="", extra=""):
    t = f' transform="{transform}"' if transform else ""
    return f"<g{t} {extra}>" + "".join(items) + "</g>"


def interp(pts, x):
    """Linear interpolation of y along a polyline of (x, y) points sorted by x."""
    for a, b in zip(pts, pts[1:]):
        if a[0] <= x <= b[0]:
            t = (x - a[0]) / (b[0] - a[0])
            return a[1] + t * (b[1] - a[1])
    return pts[0][1] if x < pts[0][0] else pts[-1][1]


def pine(x, y, h, fill):
    """A three-tier pine with its base centre at (x, y)."""
    w = h * 0.46
    tiers = [(1.0, 0.56, 0.52), (0.80, 0.30, 0.78), (0.54, 0.06, 1.0)]
    d = ""
    for top, base, wf in tiers:
        d += (f"M {n(x)},{n(y - h * top)} L {n(x + w * wf / 2)},{n(y - h * base)} "
              f"L {n(x - w * wf / 2)},{n(y - h * base)} Z ")
    d += f"M {n(x - w * 0.06)},{n(y - h * 0.08)} h {n(w * 0.12)} v {n(h * 0.08)} h {n(-w * 0.12)} Z"
    return path(d, fill)


def shoe(x, y, w=64, h=24, fill="#fff", sole="#D9D2C8"):
    """Side-view shoe: heel at x, toe toward +x, sole resting on y."""
    d = (f"M {n(x)},{n(y)} L {n(x)},{n(y - h * 0.8)} Q {n(x + 2)},{n(y - h)} {n(x + w * 0.22)},{n(y - h)} "
         f"L {n(x + w * 0.46)},{n(y - h)} Q {n(x + w * 0.74)},{n(y - h * 0.5)} {n(x + w * 0.96)},{n(y - h * 0.36)} "
         f"Q {n(x + w + 4)},{n(y - h * 0.1)} {n(x + w - 2)},{n(y)} Z")
    return path(d, fill) + rect(x - 1, y - 5, w + 2, 5.5, sole, 2.5)


# ---------------------------------------------------------------- heads

FACE_PROFILE = ("M 0,-48 C 20,-48 35,-38 37,-16 Q 36,-10 38,-6 L 48,6 Q 49,11 41,12 L 41,16 "
                "Q 44,19 41,22 Q 43,26 40,29 Q 41,40 29,45 C 15,49 -4,44 -14,34 "
                "C -34,28 -42,6 -40,-12 C -38,-36 -20,-48 0,-48 Z")

HAIR_LONG = ("M 33,-36 C 30,-55 8,-63 -14,-59 C -40,-54 -54,-26 -52,2 C -51,40 -70,72 -64,122 "
             "L -12,128 C -22,92 -6,62 -9,34 C -10,22 -15,12 -12,2 C -5,-6 1,-20 3,-34 "
             "C 13,-30 24,-31 33,-36 Z")

HAIR_SHORT = ("M 34,-37 C 33,-56 10,-65 -12,-61 C -37,-57 -50,-36 -47,-10 C -46,3 -43,13 -38,19 "
              "L -27,15 C -27,8 -25,2 -20,-3 L -19,-17 C -9,-19 0,-27 4,-38 C 14,-33 25,-33 34,-37 Z")

VEIL = ("M 51,3 C 53,-30 45,-59 6,-63 C -34,-67 -55,-38 -53,-4 C -51,30 -63,70 -76,122 "
        "L -34,130 C -27,92 -21,60 -12,37 L 14,17 Z")


def head_profile(cx, cy, s=1.0, tilt=0, skin="#C98B62", skin_d="#B0744E", hair="#2A1A17",
                 style="short", glasses=False, eye="happy", mouth="smile", veil=None,
                 veil_trim="#D9B66F", earring=None, mirror=False, tikka=None):
    """Profile head facing +x (or -x when mirror=True), about 96 units tall at s=1."""
    g = []
    A = g.append
    ink = "#3A2420"
    if style == "long":
        # hair mass behind the face
        A(path(HAIR_LONG, hair))
    A(path(FACE_PROFILE, skin))
    A(ell(21, 13, 8, 6.5, "#E26A6A", 'opacity=".26"'))
    if style == "short":
        A(path(HAIR_SHORT, hair))
        A(ell(-12, 2, 6, 9, skin_d))
    elif style == "long":
        A(path("M 33,-36 C 30,-55 8,-63 -14,-59 C -40,-54 -54,-26 -52,2 C -51,22 -40,30 -30,36 "
               "C -22,28 -15,14 -12,2 C -5,-6 1,-20 3,-34 C 13,-30 24,-31 33,-36 Z", hair))
        A(line("M 0,-53 C -20,-52 -38,-38 -42,-12", "#5A3B32", 2.5, 'opacity=".55"'))
    if eye == "happy":
        A(line("M 19,-7 q 5,-5.5 10,0", ink, 2.6))
    elif eye == "open":
        A(ell(25, -7, 2.7, 3.5, ink))
    elif eye == "down":
        A(line("M 19,-6 q 5,4 10,0.5", ink, 2.4))
    if eye:
        A(line("M 16,-19 q 8,-5 17,-1", hair, 2.8))
    if mouth == "smile":
        A(line("M 40,21 q -3,8 -13,4", "#7A2E2E", 2.6))
    elif mouth == "talk":
        A(path("M 41,20 q -2,11 -14,5 q 8,-1 14,-5 Z", "#7A2E2E"))
    elif mouth == "flat":
        A(line("M 40,22 q -5,2 -10,0", "#7A2E2E", 2.4))
    if glasses:
        A(rect(13, -17, 23, 18, "#FFFFFF", 6, f'fill-opacity=".22" stroke="#231A1A" stroke-width="2.6"'))
        A(line("M 13,-9 L -9,-6", "#231A1A", 2.6))
    if earring:
        A(f'<circle cx="-8" cy="27" r="5.2" fill="none" stroke="{earring}" stroke-width="2.6"/>')
    if tikka:
        A(line("M 0,-60 C 14,-58 27,-48 33,-37", tikka, 2.8))
        A(ell(35.5, -32, 4.8, 4.8, tikka))
        A(ell(38, -25.5, 2.5, 2.5, tikka))
    if veil:
        A(path(VEIL, veil, 'opacity=".97"'))
        A(line("M 51,3 C 53,-30 45,-59 6,-63", veil_trim, 3.2, 'opacity=".9"'))
        A(line("M 51,3 L 14,17 L -12,37", veil_trim, 4))
    sx = -s if mirror else s
    return f'<g transform="translate({n(cx)},{n(cy)}) rotate({n(tilt)}) scale({n(sx)},{n(s)})">' + "".join(g) + "</g>"


def head_front(cx, cy, s=1.0, skin="#C09070", skin_d="#A77C5E", hair="#8F8A86", kind="woman",
               glasses=False, cover=None, cover_trim="#C9A86A", bindi=None, moustache=False, look=0):
    """Front-facing head, about 85 units tall at s=1. look shifts features sideways."""
    g = []
    A = g.append
    ink = "#3A2A26"
    if cover:
        A(path("M -47,26 C -56,-40 -26,-63 0,-61 C 26,-63 56,-40 47,26 Z", cover))
    A(ell(-33, 3, 5.5, 8.5, skin_d))
    A(ell(33, 3, 5.5, 8.5, skin_d))
    A(path("M -33,-6 C -33,-34 -18,-44 0,-44 C 18,-44 33,-34 33,-6 C 33,18 20,40 0,41 "
           "C -20,40 -33,18 -33,-6 Z", skin))
    if kind == "woman":
        A(path("M -35,-1 C -40,-36 -20,-50 0,-48 C 20,-50 40,-36 35,-1 C 30,-20 16,-32 0,-33 "
               "C -16,-32 -30,-20 -35,-1 Z", hair))
        A(line("M 0,-48 L 0,-34", "#C9C4BE", 2))
    else:
        A(path("M -34,-8 C -39,-38 -18,-50 0,-49 C 18,-50 39,-38 34,-8 C 30,-22 22,-29 8,-31 "
               "C -8,-33 -26,-26 -34,-8 Z", hair))
    if cover:
        A(path("M -47,26 C -56,-40 -26,-63 0,-61 C 26,-63 56,-40 47,26 L 38,26 C 43,-30 22,-49 0,-48 "
               "C -22,-49 -43,-30 -38,26 Z", cover))
        A(line("M -38,26 C -43,-30 -22,-49 0,-48 C 22,-49 43,-30 38,26", cover_trim, 3))
    lx = look
    A(line(f"M {n(-18 + lx)},-2 q 5,-4.5 10,0", ink, 2.5))
    A(line(f"M {n(8 + lx)},-2 q 5,-4.5 10,0", ink, 2.5))
    A(line(f"M {n(1 + lx)},3 q 3,8 -2,10", skin_d, 2.4))
    if glasses:
        A(rect(-25 + lx, -12, 21, 16, "#fff", 5, 'fill-opacity=".2" stroke="#2A2222" stroke-width="2.4"'))
        A(rect(4 + lx, -12, 21, 16, "#fff", 5, 'fill-opacity=".2" stroke="#2A2222" stroke-width="2.4"'))
        A(line(f"M {n(-4 + lx)},-5 h 8", "#2A2222", 2.4))
    if moustache:
        A(path(f"M {n(-13 + lx)},18 q 13,-9 26,0 q -13,5 -26,0 Z", hair))
        A(line(f"M {n(-6 + lx)},26 q 6,4 12,0", "#7A3A34", 2.3))
    else:
        A(line(f"M {n(-8 + lx)},22 q 8,6 16,0", "#7A3A34", 2.5))
    if bindi:
        A(ell(lx * 0.5, -15, 3.2, 3.2, bindi))
    return f'<g transform="translate({n(cx)},{n(cy)}) scale({n(s)})">' + "".join(g) + "</g>"


def cup(x, y, fill="#FFFDF8", shade="#E3DACB", coffee="#6B4226", handle=1, saucer=True, s=1.0):
    """Cup standing on the surface y, centred on x. handle=+1 right, -1 left, 0 none."""
    g = []
    if saucer:
        g.append(ell(x, y - 3 * s, 31 * s, 5 * s, shade))
        g.append(ell(x, y - 4.5 * s, 31 * s, 4.2 * s, fill))
    if handle:
        g.append(f'<path d="M {n(x + handle * 15 * s)},{n(y - 27 * s)} q {n(handle * 17 * s)},{n(2 * s)} '
                 f'{n(handle * 1 * s)},{n(15 * s)}" fill="none" stroke="{fill}" stroke-width="{n(5 * s)}" stroke-linecap="round"/>')
    g.append(path(f"M {n(x - 17 * s)},{n(y - 33 * s)} L {n(x + 17 * s)},{n(y - 33 * s)} "
                  f"C {n(x + 17 * s)},{n(y - 12 * s)} {n(x + 10 * s)},{n(y - 5 * s)} {n(x)},{n(y - 5 * s)} "
                  f"C {n(x - 10 * s)},{n(y - 5 * s)} {n(x - 17 * s)},{n(y - 12 * s)} {n(x - 17 * s)},{n(y - 33 * s)} Z", fill))
    g.append(path(f"M {n(x + 4 * s)},{n(y - 33 * s)} L {n(x + 17 * s)},{n(y - 33 * s)} "
                  f"C {n(x + 17 * s)},{n(y - 12 * s)} {n(x + 10 * s)},{n(y - 5 * s)} {n(x)},{n(y - 5 * s)} "
                  f"C {n(x + 8 * s)},{n(y - 10 * s)} {n(x + 6 * s)},{n(y - 22 * s)} {n(x + 4 * s)},{n(y - 33 * s)} Z",
                  shade, 'opacity=".55"'))
    g.append(ell(x, y - 33 * s, 17 * s, 3.6 * s, coffee))
    return "".join(g)


def bangles(p0, p1, color, t0=.62, k=2, gap=.1, half=11, w=3.4):
    """Short bands across a forearm running p0 -> p1, starting at fraction t0."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    ln = math.hypot(dx, dy)
    ux, uy = dx / ln, dy / ln
    px, py = -uy, ux
    d = ""
    for i in range(k):
        t = t0 + i * gap
        cx, cy = p0[0] + dx * t, p0[1] + dy * t
        d += f"M {n(cx - px * half)},{n(cy - py * half)} L {n(cx + px * half)},{n(cy + py * half)} "
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{n(w)}" stroke-linecap="butt"/>'


def foot(x, y, fill, w=58, h=19):
    """Bare foot: heel at x, toes toward +x, resting on y."""
    d = (f"M {n(x)},{n(y)} L {n(x)},{n(y - h * .62)} Q {n(x + 3)},{n(y - h)} {n(x + w * .26)},{n(y - h)} "
         f"L {n(x + w * .46)},{n(y - h * .92)} Q {n(x + w * .78)},{n(y - h * .58)} {n(x + w * .96)},{n(y - h * .44)} "
         f"Q {n(x + w + 3)},{n(y - h * .12)} {n(x + w - 3)},{n(y)} Z")
    return path(d, fill)


def frond(cx, cy, ang, length, droop, fill):
    a = math.radians(ang)
    ex, ey = cx + length * math.cos(a), cy + length * math.sin(a) + droop
    mx, my = cx + length * .55 * math.cos(a), cy + length * .55 * math.sin(a) - droop * .30
    out, pts = [], []
    steps = 16
    for i in range(steps + 1):
        t = i / steps
        x = (1 - t) ** 2 * cx + 2 * t * (1 - t) * mx + t * t * ex
        y = (1 - t) ** 2 * cy + 2 * t * (1 - t) * my + t * t * ey
        tx = 2 * (1 - t) * (mx - cx) + 2 * t * (ex - mx)
        ty = 2 * (1 - t) * (my - cy) + 2 * t * (ey - my)
        ln = math.hypot(tx, ty) or 1
        tx, ty = tx / ln, ty / ln
        pts.append((x, y))
        if i == 0:
            continue
        L = length * 0.26 * (math.sin(math.pi * min(1.0, 0.12 + t * 0.9)) ** 0.7) + 5
        nx, ny = -ty, tx
        for sgn in (1, -1):
            lx = x + (nx * sgn * 0.62 + tx * 0.38) * L
            ly = y + (ny * sgn * 0.62 + ty * 0.38) * L + L * 0.30
            out.append(poly([(x - tx * 6, y - ty * 6), (x + tx * 6, y + ty * 6), (lx, ly)], fill))
    out.append(line("M " + " L ".join(pt(p) for p in pts), fill, 5))
    return "".join(out)


def palm(bx, by, cx, cy, bend, fill, s=1.0, fronds=None):
    """Palm silhouette: trunk from base (bx, by) to crown (cx, cy)."""
    mxp, myp = (bx + cx) / 2 + bend, (by + cy) / 2
    left, right = [], []
    steps = 14
    for i in range(steps + 1):
        t = i / steps
        x = (1 - t) ** 2 * bx + 2 * t * (1 - t) * mxp + t * t * cx
        y = (1 - t) ** 2 * by + 2 * t * (1 - t) * myp + t * t * cy
        tx = 2 * (1 - t) * (mxp - bx) + 2 * t * (cx - mxp)
        ty = 2 * (1 - t) * (myp - by) + 2 * t * (cy - myp)
        ln = math.hypot(tx, ty) or 1
        nx, ny = -ty / ln, tx / ln
        w = (19 - 8 * t) * s
        left.append((x + nx * w, y + ny * w))
        right.append((x - nx * w, y - ny * w))
    g = [poly(left + right[::-1], fill)]
    fr = fronds or [(-172, 230, 150), (-150, 250, 90), (-122, 240, 40), (-96, 210, 10), (-70, 230, 30),
                    (-42, 250, 80), (-16, 240, 140), (12, 200, 170), (192, 190, 170)]
    for ang, ln_, dr in fr:
        g.append(frond(cx, cy, ang, ln_ * s, dr * s, fill))
    g.append(ell(cx - 8 * s, cy + 12 * s, 11 * s, 11 * s, fill))
    g.append(ell(cx + 10 * s, cy + 14 * s, 11 * s, 11 * s, fill))
    return "".join(g)
