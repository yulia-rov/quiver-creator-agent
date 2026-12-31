"""Strict creator rules. Returns (ok, reason)."""
import config as C


def _has(text, words):
    t = (text or "").lower()
    return any(w in t for w in words)


def precheck(p):
    """Cheap checks on profile only (before spending calls on videos)."""
    if not (C.FOLLOWERS_MIN <= p["followers"] <= C.FOLLOWERS_MAX):
        return False, f"followers {p['followers']}"
    if not p.get("email"):
        return False, "no email"
    if _has(p["bio"], C.AGENCY_WORDS) or _has(p["email"], C.BAD_EMAIL_DOMAINS):
        return False, "agency/mgmt"
    em = (p["email"] or "").lower()
    if any(em.startswith(x) for x in C.ROLE_MAIL_PREFIXES):
        return False, "company/support mailbox"
    if _has(p["bio"], C.BRAND_BIO_WORDS):
        return False, "brand account"
    if _has(p["bio"], C.UGC_WORDS):
        return False, "ugc"
    if _has(p["bio"], C.ADULT_WORDS):
        return False, "adult"
    if p.get("region") and p["region"].upper() not in ("US", ""):
        return False, f"region {p['region']}"
    return True, ""


def full_check(p, med, vids):
    if med is None:
        return False, "not enough videos"
    if med < C.MEDIAN_MIN:
        return False, f"median {int(med)}"
    if med / max(p["followers"], 1) < C.VIEWS_PER_FOLLOWER_MIN:
        return False, f"views/followers {med / p['followers']:.2f}"
    if not vids or min(v["age_days"] for v in vids if not v["pinned"]) > C.MAX_DAYS_SINCE_POST:
        return False, "inactive"
    if _has(" ".join(v["desc"] for v in vids[:10]), C.ADULT_WORDS):
        return False, "adult"
    text = " ".join(v["desc"] for v in vids[:5])
    ascii_share = sum(ch.isascii() for ch in text) / max(len(text), 1)
    if text and ascii_share < 0.85:
        return False, "not English captions"
    return True, ""


PAID_WORDS = ["#ad", "#sponsored", "#partner", "paid partnership", "#gifted", "ad |", "#collab"]


def paid_partnerships(vids):
    """How many of the last 10 captions look like brand deals (signals higher prices)."""
    return sum(1 for v in vids[:10] if any(w in (v["desc"] or "").lower() for w in PAID_WORDS))
