#!/usr/bin/env python3
"""Copy model/weights.json, pad/tt_bridge.py, pad/tt_pmod_setup.py and test/digits.py into pad/index.html."""
import json, os, re, sys
here = os.path.dirname(os.path.abspath(__file__)); p = os.path.join(here, "..", "pad", "index.html")
sys.path.insert(0, os.path.join(here, "..", "test")); from digits import DIGITS
w = json.load(open(os.path.join(here, "weights.json"))); s = open(p).read()
put = lambda s, tag, js: re.sub(rf"(// {tag}-BEGIN\n).*?(// {tag}-END)", lambda m: m[1] + js + "\n" + m[2], s, flags=re.S)
s = put(s, "WEIGHTS", "const W = " + json.dumps(w, separators=(",", ":")) + ";")
s = put(s, "BRIDGE", "const BRIDGE = " + json.dumps(open(os.path.join(here, "..", "pad", "tt_bridge.py")).read()) + ";")
s = put(s, "PMOD", "const PMOD = " + json.dumps(open(os.path.join(here, "..", "pad", "tt_pmod_setup.py")).read()) + ";")
s = put(s, "DIGITS", "const DIGITS = " + json.dumps(DIGITS, separators=(",", ":")) + ";")
open(p, "w").write(s)
