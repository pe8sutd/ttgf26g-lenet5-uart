#!/usr/bin/env python3
"""Quantisation-aware training of the LeNet-5-style network in the chip.

The arithmetic follows the simplified ANN method of pe8sutd/ttgf-xor-nn
(T. H. Teo, SSRN 5384544):
  * weights and biases are Q3.2 / Q5.2 fixed point (steps of 0.25)
  * binary inputs make the first-layer multipliers plain multiplexers
  * the activation is the piecewise-linear sigmoid 0.5 + s/8, clamped to [0, 1],
    here quantised to 2 bits: a = clamp(floor(2 + s/2), 0, 3) / 4

  14x14x1b --C1: 4x4 conv stride 2 (conv + subsampling merged), G*N1 maps> 6x6 x 2b
           --C3: 3x3 conv, G groups of N1 -> N2 maps (LeNet-5 partial)--> 4x4 x 2b
           --S4: 2x2 sum pooling + OUT fully connected------------------> 10 scores
"""
import argparse, gzip, json, math, os, time
import numpy as np, torch, torch.nn as nn, torch.nn.functional as F

PIX_T = 0.35

def load(d, p):
    x = np.frombuffer(gzip.open(f"{d}/{p}-images-idx3-ubyte.gz").read(), np.uint8, offset=16).reshape(-1, 1, 28, 28)
    y = np.frombuffer(gzip.open(f"{d}/{p}-labels-idx1-ubyte.gz").read(), np.uint8, offset=8)
    return torch.from_numpy(x.copy()).float() / 255, torch.from_numpy(y.copy()).long()

def to_bits(x): return (F.avg_pool2d(x, 2) > PIX_T).float()

def augment(x, k):
    n = x.shape[0]; u = lambda r: (torch.rand(n) - .5) * 2 * r * k
    a, sx, sy, sh = u(math.radians(10)), 1 + u(.1), 1 + u(.1), u(.12)
    c, s = torch.cos(a), torch.sin(a)
    th = torch.stack([torch.stack([c * sx, -s * sy + sh, u(1.4 / 14)], 1), torch.stack([s * sx, c * sy, u(1.4 / 14)], 1)], 1)
    x = F.grid_sample(x, F.affine_grid(th, x.shape, align_corners=False), align_corners=False)
    return (x * (1 + u(.3)).view(-1, 1, 1, 1)).clamp(0, 1)

class Q(torch.autograd.Function):          # round to steps of 0.25 within [lo, hi]
    @staticmethod
    def forward(c, w, lo, hi): return (torch.round(w * 4) / 4).clamp(lo, hi)
    @staticmethod
    def backward(c, g): return g, None, None

class HardSig2(torch.autograd.Function):   # clamp(floor(2 + s/2), 0, 3) / 4
    @staticmethod
    def forward(c, s): c.save_for_backward(s); return torch.floor(2 + s / 2).clamp(0, 3) / 4
    @staticmethod
    def backward(c, g): s, = c.saved_tensors; return g * ((s > -5) & (s < 5)).float() / 8

WQ = (-8., 7.75)      # Q3.2
BQ = (-32., 31.75)    # Q5.2

class Net(nn.Module):
    def __init__(s, g, n1, n2, q=2):   # g groups of n1 C1 maps and n2 C3 maps; S4 q x q cells
        super().__init__(); s.g = g; s.qn = q; n1, n2 = g * n1, g * n2
        s.w1 = nn.Parameter(torch.randn(n1, 1, 4, 4) * 1.5); s.b1 = nn.Parameter(torch.zeros(n1))
        s.w3 = nn.Parameter(torch.randn(n2, n1 // g, 3, 3) * 1.5); s.b3 = nn.Parameter(torch.zeros(n2))
        s.wo = nn.Parameter(torch.randn(10, n2, q, q) * 1.0); s.bo = nn.Parameter(torch.zeros(10))
    def q(s):
        return [Q.apply(w, *r) for w, r in ((s.w1, WQ), (s.b1, BQ), (s.w3, WQ), (s.b3, BQ), (s.wo, WQ), (s.bo, BQ))]
    def forward(s, x):
        w1, b1, w3, b3, wo, bo = s.q()
        a1 = HardSig2.apply(F.conv2d(x, w1, b1, stride=2))
        a3 = HardSig2.apply(F.conv2d(a1, w3, b3, groups=s.g))
        k = 4 // s.qn
        return F.conv2d(F.avg_pool2d(a3, k) * k * k, wo).flatten(1) + bo
    def clamp_(s):
        with torch.no_grad():
            for w in (s.w1, s.w3, s.wo): w.clamp_(*WQ)
            for b in (s.b1, s.b3, s.bo): b.clamp_(*BQ)

def evaluate(m, xb, y):
    m.eval()
    with torch.no_grad(): return (torch.cat([m(b) for b in xb.split(2000)]).argmax(1) == y).float().mean().item()

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", default="mnist"); p.add_argument("--out", default="weights.json")
    p.add_argument("--g", type=int, default=4); p.add_argument("--n1", type=int, default=1); p.add_argument("--n2", type=int, default=2); p.add_argument("--q", type=int, default=2); p.add_argument("--l1", type=float, default=0.)
    p.add_argument("--epochs", type=int, default=30); p.add_argument("--seed", type=int, default=1)
    p.add_argument("--lr", type=float, default=2e-2); p.add_argument("--aug", type=float, default=.5)
    a = p.parse_args(); torch.manual_seed(a.seed); torch.set_num_threads(1)
    X, Y = load(a.data, "train"); Xt, Yt = load(a.data, "t10k"); Xt = to_bits(Xt)
    Xv, Yv, X, Y = to_bits(X[55000:]), Y[55000:], X[:55000], Y[:55000]
    m = Net(a.g, a.n1, a.n2, a.q); opt = torch.optim.Adam(m.parameters(), lr=a.lr); B = 128
    n = len(X) // B; tot = a.epochs * n; st = 0; t0 = time.time(); best = (0, None)
    for ep in range(a.epochs):
        m.train()
        for idx in torch.randperm(len(X))[:n * B].view(-1, B):
            for g in opt.param_groups: g["lr"] = a.lr * .5 * (1 + math.cos(math.pi * st / tot)) + 1e-4
            x = to_bits(augment(X[idx], a.aug) if a.aug else X[idx])
            loss = F.cross_entropy(m(x) * .25, Y[idx])
            if a.l1: loss = loss + a.l1 * sum(w.abs().mean() for w in (m.w1, m.w3, m.wo))
            opt.zero_grad(); loss.backward(); opt.step(); m.clamp_(); st += 1
        v = evaluate(m, Xv, Yv)
        if v >= best[0]: best = (v, {k: t.detach().clone() for k, t in m.state_dict().items()})
        print(f"ep {ep} val {v:.4f} {time.time()-t0:.0f}s", flush=True)
    m.load_state_dict(best[1]); val = evaluate(m, Xv, Yv); te = evaluate(m, Xt, Yt)
    I = lambda t: (t * 4).round().int().tolist()       # integers in steps of 0.25
    w1, b1, w3, b3, wo, bo = m.q()
    print(f"g={a.g} n1={a.n1} n2={a.n2} q={a.q} l1={a.l1} seed={a.seed} val={val:.4f} test={te:.4f}", flush=True)
    json.dump(dict(G=a.g, N1=a.n1, N2=a.n2, Q=a.q, pix_t=PIX_T, val=val, test=te,
                   w1=I(w1[:, 0]), b1=I(b1), w3=I(w3), b3=I(b3), wo=I(wo), bo=I(bo)), open(a.out, "w"))

if __name__ == "__main__": main()
