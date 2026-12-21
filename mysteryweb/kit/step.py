#!/usr/bin/env python3
"""step.py <1-8> "one short sentence": what the person sees on the page while the film is made."""
import json, os, sys, time
if len(sys.argv) < 3 or not sys.argv[1].isdigit():
    sys.exit(__doc__)
p = os.environ["MYSTERY_STATE"]
json.dump({"step": int(sys.argv[1]), "text": sys.argv[2][:240], "n": time.time()}, open(p + ".tmp", "w"))
os.replace(p + ".tmp", p)
