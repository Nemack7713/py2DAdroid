import json, random

def sample_candidates(n=12, seed=42):
    rng = random.Random(seed)
    seen = set()
    while len(seen) < n:
        mains = tuple(sorted(rng.sample(range(1, 71), 5)))
        mega = rng.randrange(1, 26)
        seen.add((mains, mega))
    return list(seen)

def score(mains, mega):
    evens = sum(1 for x in mains if x % 2 == 0)
    odds = 5 - evens
    gaps = sum(b - a for a, b in zip(mains, mains[1:]))
    balance = 1.0 - abs(evens - odds) / 5.0
    mega_w = (26 - mega) / 25.0
    return round(100 * (0.55 * balance + 0.35 * (1.0 / (1 + gaps / 100.0)) + 0.10 * mega_w), 3)

def run_analysis(top_n=5):
    cands = sample_candidates(max(12, top_n))
    ranked = sorted(
        (score(m, g), list(m), int(g))
        for (m, g) in cands
    )
    ranked.reverse()
    survivors = ranked[:top_n]
    out = {
        "survivors": [
            {"mains": m, "mega": g, "score": s}
            for (s, m, g) in survivors
        ],
        "total": len(survivors)
    }
    return json.dumps(out)
