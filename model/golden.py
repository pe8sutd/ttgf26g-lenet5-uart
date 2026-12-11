#!/usr/bin/env python3
"""Integer reference model of the chip (pure Python, no dependencies).

All numbers are integers in steps of 0.25 (weights, biases, C1 sums) or
1/16 (C3 sums, scores), exactly as in the RTL."""
import json, os


def hsig2(v, shift):
    """Piecewise-linear sigmoid 0.5 + s/8 in [0, 1], 2-bit: clamp((v >> shift) + 2, 0, 3)."""
    return max(0, min(3, (v >> shift) + 2))


class Golden:
    def __init__(s, path=None):
        here = os.path.dirname(os.path.abspath(__file__))
        s.w = json.load(open(path or os.path.join(here, "weights.json")))

    def scores(s, img):
        """img: 14 rows of 14 pixels, 1 = ink.  Returns the ten class scores (units 1/16)."""
        W, G, N1, N2 = s.w, s.w["G"], s.w["N1"], s.w["N2"]
        px = [[1 if int(v) else 0 for v in r] for r in img]
        out = [4 * b for b in W["bo"]]
        for g in range(G):
            a1 = []
            for m in range(N1):
                f = g * N1 + m; k = W["w1"][f]
                a1.append([[hsig2(W["b1"][f] + sum(k[i][j] for i in range(4) for j in range(4) if px[2*r+i][2*c+j]), 3)
                            for c in range(6)] for r in range(6)])
            for n in range(N2):
                f = g * N2 + n; k = W["w3"][f]
                for r in range(4):
                    for c in range(4):
                        z = 4 * W["b3"][f] + sum(a1[m][r+i][c+j] * k[m][i][j] for m in range(N1) for i in range(3) for j in range(3))
                        a3 = hsig2(z, 5)
                        for d in range(10):
                            out[d] += W["wo"][d][f][r // 2][c // 2] * a3
        return out

    def classify(s, img):
        o = s.scores(img)
        return o.index(max(o))


def frame(img, groups):
    """Bytes the host sends for one image: 10 x groups x (header + 28 pixel bytes)."""
    body = []
    for r in img:
        for half in (r[:7], r[7:]):
            body.append(sum((1 if int(v) else 0) << (i + 1) for i, v in enumerate(half)))
    return bytes(b for c in range(10) for g in range(groups) for b in [c << 3 | g << 1 | 1] + body)
