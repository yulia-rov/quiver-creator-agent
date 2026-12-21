"""Pre-send lint for Quiver TikTok packages.
Usage: python3 lint_texts.py texts.json [used_hooks.txt]
texts.json = {"accounts": {"claire": {"hook": "...", "slides": ["..."], "caption": "...", "pinned": "..."}, ...}}
used_hooks.txt = one previously used hook per line (optional). Exit code 1 if violations found."""
import json, re, sys
BAD = [r"\bcure[sd]?\b", r"#\s?1\b", r"\bfree\b", r"\bivf\b", r"fertil", r"results? in", r"\bheals?\b", r"\btreat(s|ment|ing)?\b",
       r"\bguarantee", r"\bhrt\b", r"hormone replacement", r"vaccin", r"inflammation", r"\bdiagnos", r"\bprescri", r"promo code", r"discount"]
d = json.load(open(sys.argv[1]))["accounts"]
used = [l.strip().lower() for l in open(sys.argv[2])] if len(sys.argv) > 2 else []
issues, seen = [], {}
def norm(t): return re.sub(r"\W+", " ", t.lower()).strip()
for acc, p in d.items():
    texts = [("hook", p.get("hook", ""))] + [(f"slide {i+1}", t) for i, t in enumerate(p.get("slides", []))] + [("caption", p.get("caption", "")), ("pinned", p.get("pinned", ""))]
    for where, t in texts:
        for pat in BAD:
            if re.search(pat, t, re.I): issues.append(f"{acc}/{where}: forbidden pattern {pat!r} in: {t[:70]}")
        if where.startswith("slide") and len(t) > 140: issues.append(f"{acc}/{where}: {len(t)} chars, too long for the safe zone")
    if len(p.get("caption", "")) > 2200: issues.append(f"{acc}/caption: over 2200 chars")
    h = norm(p.get("hook", ""))
    if any(h == norm(u) for u in used): issues.append(f"{acc}/hook: already used before")
    if h in seen: issues.append(f"{acc}/hook: same hook as account {seen[h]}")
    seen[h] = acc
    if "quiver" not in (p.get("caption", "") + p.get("pinned", "")).lower(): issues.append(f"{acc}: app name missing in caption/pinned comment")
print("\n".join(issues) if issues else "LINT OK")
sys.exit(1 if issues else 0)
