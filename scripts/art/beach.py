"""The home page picture: two people talking over coffee at a beach table, she in a coral lehenga, he in a white sherwani.
1400 x 1400, drawn in the product's own colours (deep sea, turquoise, coral, the page's off-white) plus skin tones.
Run scripts/art/make.py to write it to app/static/img/now-day.jpg."""
import math
import random
from lib import *

W = H = 1400
INK, LIME, LIME_D, MINT, MINT_D, SAND, GRAY = "#142F34", "#E8997B", "#D2795A", "#B5D3D6", "#70A1A6", "#F0EFE9", "#7B8F92"   # LIME is now coral, MINT the sea
N1, N2, N3, N4 = INK, "#1F434A", "#4E6B70", "#FFFFFF"        # darks (N4: wave lines, now white)
B1, B2, B3 = LIME_D, LIME, "#F8DDD0"                          # her lehenga and his stole: coral
C1, C2, C3, C4 = "#FFFFFF", "#F7F6F2", "#DEDCD3", "#C4C1B6"   # whites and sand shades
G1, G2, G3 = "#F8DDD0", INK, "#1F434A"                        # trims and frames: ink
HZ = 800       # horizon
SHORE = 1040   # where the water meets the sand

SKIRT = ("M 460,1050 C 500,1024 596,1020 650,1032 C 676,1040 684,1120 690,1247 L 398,1247 "
         "C 404,1160 424,1088 460,1050 Z")


def scene_beach():
    random.seed(21)
    o = []
    A = o.append
    A(f'''<defs>
<linearGradient id="b-sky" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2="{HZ}">
 <stop offset="0" stop-color="{MINT}"/><stop offset="1" stop-color="#DCEBEC"/></linearGradient>
<linearGradient id="b-sea" gradientUnits="userSpaceOnUse" x1="0" y1="{HZ}" x2="0" y2="{SHORE}">
 <stop offset="0" stop-color="{MINT_D}"/><stop offset="1" stop-color="#9CC1C5"/></linearGradient>
<linearGradient id="b-gold" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{INK}"/><stop offset="1" stop-color="{INK}"/></linearGradient>
<pattern id="b-brush" width="9" height="5" patternUnits="userSpaceOnUse"><rect width="9" height="5" fill="none"/></pattern>
<clipPath id="b-skirt"><path d="{SKIRT}"/></clipPath>
<filter id="b-b3" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="3"/></filter>
<filter id="b-b8" x="-30%" y="-80%" width="160%" height="260%"><feGaussianBlur stdDeviation="8"/></filter>
<filter id="b-b18" x="-30%" y="-80%" width="160%" height="260%"><feGaussianBlur stdDeviation="18"/></filter>
</defs>''')

    # ------------------------------------------------------------ sky
    A(rect(0, 0, W, HZ + 4, "url(#b-sky)"))
    A(ell(700, HZ - 40, 250, 250, LIME))
    for cx, cy, k in ((250, 250, 1.0), (1130, 170, .8), (980, 420, .55)):
        A(path(f"M {cx - 150 * k},{cy} a {46 * k},{46 * k} 0 0 1 {70 * k},{-40 * k} a {64 * k},{64 * k} 0 0 1 {122 * k},{-8 * k} "
               f"a {50 * k},{50 * k} 0 0 1 {78 * k},{48 * k} Z", "#FFFFFF", 'opacity=".92"'))
    for bx, by, bs in [(430, 560, 1.0), (476, 536, .8), (512, 572, .7)]:
        A(line(f"M {bx - 11 * bs},{by} q {5.5 * bs},{-7 * bs} {11 * bs},0 q {5.5 * bs},{-7 * bs} {11 * bs},0", N1, 3))
    A(path(f"M -10,{HZ + 2} L -10,752 C 70,734 150,744 230,780 L 262,{HZ + 2} Z", GRAY))

    # ------------------------------------------------------------ sea
    A(rect(0, HZ, W, SHORE - HZ + 30, "url(#b-sea)"))
    for _ in range(34):
        x, y = random.uniform(0, W), random.uniform(HZ + 18, SHORE - 20)
        ln = random.uniform(40, 110)
        A(line(f"M {n(x)},{n(y)} q {n(ln / 4)},-5 {n(ln / 2)},0 t {n(ln / 2)},0", "#FFFFFF", 4, 'opacity=".85"'))
    # sailboat
    A(poly([(1016, 756), (1016, 796), (1042, 796)], C1, 'opacity=".95"'))
    A(poly([(1012, 768), (1012, 796), (996, 796)], C2, 'opacity=".9"'))
    A(path(f"M 990,{HZ - 2} h 58 l -9,11 h -40 Z", N1))

    # ------------------------------------------------------------ sand and shoreline
    A(rect(0, SHORE, W, H - SHORE, SAND))
    top = [(x, SHORE - 9 + 7 * math.sin(x / 97 + 1)) for x in range(-20, 1441, 70)]
    bot = [(x, SHORE + 15 + 9 * math.sin(x / 61 + 2)) for x in range(1440, -21, -70)]
    A(path(smooth(top) + " " + smooth(bot).replace("M", "L", 1) + " Z", C1))
    A(line(smooth([(x, SHORE - 30 + 5 * math.sin(x / 83)) for x in range(-20, 1441, 70)]), C1, 3, 'opacity=".45"'))
    for _ in range(16):
        x, y = random.uniform(0, W), random.uniform(SHORE + 110, 1390)
        ln = random.uniform(60, 150)
        A(line(f"M {n(x)},{n(y)} q {n(ln / 4)},-5 {n(ln / 2)},0 t {n(ln / 2)},0", C4, 2.4, 'opacity=".55"'))
    # a shell and a starfish
    A(path("M 250,1368 q 14,-22 28,0 Z", C1) + line("M 257,1366 l 4,-11 M 264,1367 l 0,-13 M 271,1366 l -4,-11", C4, 1.6))
    star = []
    for k in range(10):
        a = math.radians(-90 + k * 36)
        r = 17 if k % 2 == 0 else 7
        star.append((1150 + r * math.cos(a), 1352 + r * .8 * math.sin(a)))
    A(poly(star, LIME_D))

    # ------------------------------------------------------------ palms and string lights
    A(palm(118, 1170, 250, 430, 70, N1, 1.0))
    A(palm(1312, 1150, 1168, 486, -60, N1, .9))

    def strand(p0, pc, p1, k):
        s = [line(f"M {pt(p0)} Q {pt(pc)} {pt(p1)}", INK, 3)]
        for i in range(k):
            t = (i + .6) / k
            bx = (1 - t) ** 2 * p0[0] + 2 * t * (1 - t) * pc[0] + t * t * p1[0]
            by = (1 - t) ** 2 * p0[1] + 2 * t * (1 - t) * pc[1] + t * t * p1[1]
            s.append(rect(bx - 2.5, by, 5, 7, G3, 1))
            s.append(ell(bx, by + 14, 8.5, 10, LIME, f'stroke="{INK}" stroke-width="2.4"'))
        return "".join(s)
    A(strand((250, 440), (700, 640), (1168, 494), 15))
    A(strand((250, 430), (760, 520), (1168, 486), 13))

    # cafe A-frame chalkboard
    A(ell(312, 1324, 62, 8, N1, 'opacity=".18"'))
    A(poly([(262, 1320), (280, 1112), (344, 1112), (362, 1320)], G3))
    A(poly([(277, 1300), (291, 1128), (333, 1128), (347, 1300)], N1))
    A(line("M 297,1186 h 30 v 9 q 0,14 -15,14 q -15,0 -15,-14 Z", C1, 2.6))
    A(line("M 327,1190 q 10,1 8,9 q -2,6 -9,5", C1, 2.4))
    A(line("M 306,1178 q -4,-6 0,-12 M 318,1178 q -4,-6 0,-12", C1, 2.2))
    A(line("M 294,1234 h 36 M 298,1250 h 28 M 293,1266 h 38", C1, 2.4, 'opacity=".7"'))
    A(line("M 296,1150 h 32", LIME, 4))

    # lantern
    A(ell(1090, 1322, 36, 6, N1, 'opacity=".18"'))
    A(rect(1070, 1256, 40, 58, LIME, 4))
    A(ell(1090, 1292, 5.5, 10, G2))
    A(rect(1070, 1256, 40, 58, "none", 4, f'stroke="{G3}" stroke-width="4"'))
    A(line("M 1090,1256 V 1314", G3, 2.4, 'opacity=".7"'))
    A(rect(1064, 1312, 52, 9, G3, 3))
    A(poly([(1062, 1257), (1118, 1257), (1104, 1238), (1076, 1238)], G3))
    A(line("M 1078,1238 q 12,-24 24,0", G3, 3.4))

    # ------------------------------------------------------------ furniture
    A(ell(700, 1254, 340, 17, N1, 'opacity=".17" filter="url(#b-b3)"'))

    def chair():
        g = [limb([(462, 1066), (446, 1247)], 9, G3), limb([(572, 1066), (584, 1247)], 9, G3),
             limb([(452, 1150), (578, 1150)], 6, G3),
             line("M 456,1058 C 446,1000 432,930 430,872", G3, 10),
             line("M 430,872 C 426,860 440,852 450,860", G3, 10),
             rect(444, 1050, 140, 16, G2, 8)]
        return "".join(g)
    A(chair())
    A(group([chair()], "translate(1400,0) scale(-1,1)"))
    # his mojaris, kicked off beside the chair
    for mx, my, col in ((930, 1241, B1), (902, 1247, B2)):
        A(ell(mx, my - 6, 26, 7.5, col))
        A(poly([(mx - 24, my - 6), (mx - 36, my - 16), (mx - 16, my - 12)], G2))
        A(ell(mx + 4, my - 8, 12, 3.6, N1, 'opacity=".55"'))

    # ------------------------------------------------------------ people
    skin_w, skin_wd = "#C98A62", "#AE7350"
    skin_m, skin_md = "#B67A52", "#9C6540"
    hair = "#0F262A"

    back, front = [], []
    # ---- woman (left, facing right): burgundy lehenga, cream and gold dupatta
    back.append(path("M 550,880 C 512,852 472,880 428,858 C 396,842 356,846 318,884 C 344,880 362,890 374,904 "
                     "C 352,908 338,920 330,938 C 372,922 402,940 438,946 C 478,952 508,934 542,956 Z", C1, 'opacity=".9"'))
    back.append(line("M 318,884 C 356,846 396,842 428,858 C 472,880 512,852 550,880", G2, 3.2))
    back.append(line("M 330,938 C 372,922 402,940 438,946 C 478,952 508,934 542,956", G2, 3.2))
    back.append(line("M 372,902 C 410,884 450,912 500,896 M 392,924 C 430,916 470,930 520,920", C3, 2.6))
    back.append(limb([(580, 898), (612, 932)], 26, B1))
    back.append(limb([(612, 932), (626, 948), (646, 946)], 19, skin_wd))
    back.append(ell(654, 944, 13, 10, skin_wd))
    back.append(path("M 466,1058 C 462,1000 496,930 534,890 C 548,874 574,866 590,880 C 608,896 610,930 602,962 "
                     "C 594,1000 592,1030 598,1062 C 560,1074 500,1072 466,1058 Z", B2))
    back.append(path("M 466,1058 C 462,1000 496,930 534,890 C 520,930 506,1000 512,1068 C 494,1066 478,1063 466,1058 Z",
                     B1, 'opacity=".6"'))
    back.append(path("M 544,886 C 556,872 578,866 592,880 C 608,896 610,930 603,962 C 596,1000 593,1030 598,1060 "
                     "L 570,1062 C 566,1010 578,960 574,930 C 570,908 558,894 544,886 Z", C1))
    back.append(line("M 544,886 C 558,894 570,908 574,930 C 578,960 566,1010 570,1062", G2, 4))
    # skirt
    back.append(path(SKIRT, B2))
    sk = [path("M 398,1247 C 404,1160 424,1088 460,1050 C 452,1110 452,1180 470,1247 Z", B1, 'opacity=".55"')]
    for a, b in (((500, 1046), (448, 1240)), ((540, 1036), (510, 1240)), ((585, 1030), (584, 1240)), ((625, 1030), (652, 1240))):
        sk.append(line(f"M {a[0]},{a[1]} L {b[0]},{b[1]}", B1, 2.6, 'opacity=".6"'))
    for row in range(5):
        y = 1072 + row * 33
        x = 404 + (row % 2) * 21
        while x < 700:
            sk.append(poly([(x, y - 6), (x + 5, y), (x, y + 6), (x - 5, y)], G2))
            x += 42
    sk.append(path("M 398,1250 L 692,1250 L 690,1210 C 600,1219 480,1219 400,1210 Z", "url(#b-gold)"))
    sk.append(path("M 398,1250 L 692,1250 L 690,1210 C 600,1219 480,1219 400,1210 Z", "url(#b-brush)"))
    sk.append(line("M 398,1204 C 480,1213 600,1213 692,1204", G1, 2.4))
    sk.append(line("M 398,1230 C 480,1236 600,1236 692,1230", B2, 2, 'opacity=".8"'))
    back.append(group(sk, extra='clip-path="url(#b-skirt)"'))
    back.append(line("M 470,1046 C 506,1028 596,1024 648,1035", B3, 4, 'opacity=".75"'))
    back.append(limb([(580, 880), (604, 842)], 27, skin_wd))
    back.append(line("M 580,872 q 12,15 30,6", G2, 4.2))
    # near arm (gesturing)
    front.append(limb([(568, 904), (606, 938)], 32, B1, 'opacity=".5"'))
    front.append(limb([(566, 900), (604, 934)], 30, B2))
    front.append(bangles((566, 900), (604, 934), G2, t0=.97, k=1, half=16, w=5))
    front.append(limb([(606, 936), (620, 948), (662, 888)], 21, skin_w))
    front.append(bangles((620, 948), (662, 888), G2, t0=.5, k=3, gap=.11, half=11.5, w=3.4))
    front.append(f'<g transform="translate(672,872) rotate(-38)">' + ell(0, 0, 17, 10.5, skin_w)
                 + limb([(-4, -8), (6, -17)], 7, skin_w) + "</g>")
    front.append(head_profile(604, 804, 1.0, -5, skin_w, skin_wd, hair, "long", eye="happy", mouth="talk",
                              earring=G2, tikka=G2))

    # ---- man (right, facing left): ivory sherwani, navy churidar, burgundy stole; drawn facing right, then mirrored
    mb, mf = [], []
    mb.append(limb([(628, 1058), (640, 1060), (578, 1214)], 32, "#6F878A"))
    mb.append(foot(560, 1248, skin_md))
    mb.append(limb([(505, 1048), (604, 1056)], 48, C3))
    mb.append(limb([(584, 896), (630, 944), (662, 934)], 27, C3))
    mb.append(limb([(632, 1052), (646, 1054), (612, 1214)], 36, GRAY))
    mb.append(line("M 598,1188 l 26,5 M 596,1199 l 26,5 M 595,1210 l 26,5", "#5C5C5C", 2, 'opacity=".8"'))
    mb.append(foot(594, 1248, skin_m))
    mb.append(limb([(505, 1040), (613, 1047)], 54, G2))
    mb.append(limb([(505, 1040), (607, 1046.6)], 54, C1))
    mb.append(poly([(584, 1070), (634, 1073), (628, 1120), (598, 1106)], C2))
    mb.append(line("M 598,1106 L 628,1120", G2, 4))
    mb.append(path("M 464,1058 C 460,1000 496,928 536,886 C 550,870 578,862 594,876 C 612,894 614,930 606,962 "
                   "C 598,1000 596,1030 602,1062 C 562,1074 500,1072 464,1058 Z", C1))
    mb.append(path("M 464,1058 C 460,1000 496,928 536,886 C 522,930 508,1000 514,1068 C 494,1066 476,1063 464,1058 Z",
                   C3, 'opacity=".75"'))
    for bx, by in ((603, 904), (607, 930), (606, 956), (602, 982), (599, 1008), (598, 1034)):
        mb.append(ell(bx, by, 4.2, 4.2, G2))
    # stole over the shoulder
    mb.append(line("M 560,876 C 536,920 512,980 500,1046", B2, 30))
    mb.append(line("M 546,872 C 522,918 498,978 486,1044", G2, 2.6, 'opacity=".9"'))
    mb.append(limb([(566, 878), (584, 930), (586, 1004)], 27, B2))
    mb.append(bangles((584, 930), (586, 1004), G2, t0=.86, k=2, gap=.08, half=13.5, w=3))
    mb.append(limb([(584, 878), (606, 840)], 29, skin_md))
    mb.append(path("M 574,882 C 584,868 602,866 613,874 L 611,887 C 601,879 586,881 577,893 Z", C1,
                   f'stroke="{G2}" stroke-width="2.6"'))
    mf.append(limb([(572, 902), (618, 952), (662, 944)], 32, C4, 'opacity=".7"'))
    mf.append(limb([(570, 898), (616, 948), (660, 940)], 30, C1))
    mf.append(bangles((616, 948), (660, 940), G2, t0=.74, k=1, half=15.5, w=6))
    mf.append(ell(668, 934, 15, 12, skin_m))
    mf.append(head_profile(606, 800, 1.03, 4, skin_m, skin_md, hair, "short", glasses=True, eye="happy", mouth="smile"))

    A("".join(back))
    A(group(mb, "translate(1400,0) scale(-1,1)"))

    # ---- table
    A(rect(691, 966, 18, 270, "url(#b-gold)", 4))
    A(ell(700, 1241, 74, 10, G3))
    A(rect(552, 954, 296, 15, C1, 7))
    A(rect(552, 954, 296, 4.5, G2, 2))
    A(ell(700, 952, 34, 5.5, C3))
    A(ell(700, 950.5, 34, 5, C1))
    A(path("M 684,949 L 716,949 L 712,930 L 690,934 Z", MINT))
    A(path("M 690,934 L 712,930 L 713,936 L 689,940 Z", INK))
    A(line("M 634,912 c 10,-12 -6,-22 6,-36 c 10,-12 0,-22 12,-34", C1, 5, 'opacity=".6" filter="url(#b-b3)"'))
    A(line("M 744,884 c -10,-12 6,-22 -6,-36 c -10,-12 0,-22 -12,-32", C1, 5, 'opacity=".6" filter="url(#b-b3)"'))
    A(cup(632, 955, fill=C1, shade=C3, coffee="#3A2A22", handle=-1))
    A(cup(733, 955, fill=C1, shade=C3, coffee="#3A2A22", handle=0, saucer=True))
    A("".join(front))
    A(group(mf, "translate(1400,0) scale(-1,1)"))

    # ------------------------------------------------------------ what they talk about
    def bubble(cx, cy, r, icon):
        return (ell(cx, cy + 4, r, r, N1, 'opacity=".3" filter="url(#b-b3)"')
                + ell(cx, cy, r, r, C1)
                + f'<g transform="translate({cx},{cy})">{icon}</g>')
    plane = path("M -14,1 L 15,-12 L 5,14 L -1,5 Z", INK) + line("M -1,5 L 15,-12", C1, 1.8)
    bulb = (ell(0, -4, 9.5, 9.5, LIME, f'stroke="{INK}" stroke-width="2.2"') + rect(-4.5, 5, 9, 6.5, N2, 2)
            + line("M 0,-20 V -17 M -14,-12 L -12,-10 M 14,-12 L 12,-10", G3, 2.2))
    home = path("M -14,-1 L 0,-14 L 14,-1 Z", N2) + rect(-10, -1, 20, 13, N2, 1.5) + rect(-3, 4, 6, 8, C1, 1)
    for (dx, dy, r) in ((622, 742, 4), (612, 728, 5.5), (778, 742, 4), (788, 728, 5.5)):
        A(ell(dx, dy, r, r, C1, 'opacity=".95"'))
    A(bubble(628, 688, 28, f'<g transform="scale(1.12)">{plane}</g>'))
    A(bubble(700, 656, 31, f'<g transform="scale(1.2)">{home}</g>'))
    A(bubble(772, 688, 28, f'<g transform="scale(1.12)">{bulb}</g>'))

    return "".join(o)


def svg_beach():
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'preserveAspectRatio="xMidYMid slice">' + scene_beach() + "</svg>")


if __name__ == "__main__":
    import sys
    open(sys.argv[1] if len(sys.argv) > 1 else "beach.svg", "w").write(svg_beach())
