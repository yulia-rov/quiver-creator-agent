"""Builds the first email. The template is fixed (Yulia approved it);
the model only writes the first name and ONE compliment sentence about a real video."""
import os, json, anthropic


def _txt(m):
    return next(b.text for b in m.content if getattr(b, "type", "") == "text")


MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")
client = anthropic.Anthropic()

SUBJECT = "Collab {handle} x Quiver"

BODY = """Hi {first},

{compliment} We're behind Quiver, a mobile app that works as a pocket pelvic floor coach: a personal 5-minute daily practice for a stronger core, better intimacy, and recovery after birth or through menopause.

We're a tiny family company (my sister and I), and we'd love to do a paid collab. What would your rate be for one short video? We're planning a small series (3 videos over a month), so if you have a package price, that's welcome too.

It doesn't need to be a big production: your honest reaction is enough, and we can record the app demo for you.

Asking upfront because we're small: if we can't afford you, we'd rather not waste your time \u2764\ufe0f

Yulia
Quiver - pelvic floor exercises app"""

PROMPT = """You write one sentence for a cold email to a TikTok creator.
Creator display name: {name}
Handle: @{handle}
Bio: {bio}
Recent video captions (newest first):
{captions}

Return JSON: {{"first": "<first name, or 'there' if no clear first name>",
"compliment": "<ONE sentence in the form 'I loved your \"<video topic>\" video, <one concrete detail>!' (max 25 words) about one concrete video above. No flattery cliches, no emojis, no hashtags. Never mention health conditions, fertility, IVF, pregnancy loss, weight, or anything private.>"}}"""


AGE_PROMPT = """From this TikTok creator's name, bio and captions, judge three things.
Name: {name}
Bio: {bio}
Captions: {caps}
Return JSON {{"age": "under28" | "28plus" | "unclear", "adult_content": true|false, "creator": "woman" | "couple" | "man" | "child" | "unclear"}}.
"child" = account presented as the baby/child itself (e.g. title "Baby Mihla", written in the kid's voice). Family accounts run by a mom (kids, triplets, family life) = "woman".
creator = who is on camera / runs the account: "woman" (mom, wife, she/her, female name), "couple" (husband and wife account), "man" (dad, husband-only, he/him, male name).
under28 signals: student/school/college/dorm/prom, ages 18-27 stated, 'gen z', 'young mom', 'teen mom', 21st/25th birthday, dating/single-girl life with no kids or career, roommates, first apartment, sorority. If it reads like a young single woman in her early 20s, answer under28. 28plus: kids in school, 'over 30/40', perimenopause, menopause, decades of career."""


def age_check(p, vids):
    try:
        return _age_check(p, vids)
    except Exception as e:
        print("  age_check failed:", type(e).__name__, str(e)[:100], flush=True)
        return {"age": "unclear", "adult_content": False, "creator": "unclear"}


def _age_check(p, vids):
    caps = " | ".join(v["desc"][:150] for v in vids[:8])
    m = client.messages.create(model=MODEL, max_tokens=2000, messages=[{"role": "user",
        "content": AGE_PROMPT.format(name=p.get("name", ""), bio=p["bio"][:300], caps=caps)}])
    t = _txt(m)
    return json.loads(t[t.find("{"): t.rfind("}") + 1])


def first_email(p, vids):
    caps = "\n".join(f"- {v['desc'][:200]}" for v in vids[:5])
    msg = client.messages.create(
        model=MODEL, max_tokens=2000,
        messages=[{"role": "user", "content": PROMPT.format(
            name=p["name"], handle=p["handle"], bio=p["bio"][:300], captions=caps)}])
    text = _txt(msg)
    data = json.loads(text[text.find("{"): text.rfind("}") + 1])
    compliment = check_compliment(data["compliment"].strip(), caps)
    return (SUBJECT.format(handle="@" + p["handle"]),
            BODY.format(first=(data.get("first") or "").strip() or "there", compliment=compliment))


CHECK = """You review one compliment sentence for a cold collab email to a US TikTok creator (women 28+, moms, wellness).
It must: be plain clear American English a 35-year-old understands; name a real topic from the captions below;
have NO slang, memes, abbreviations or internet jargon (e.g. "mog", "slay", "ate", "pov", "fr"); no comments on
body, weight, looks, health, pregnancy loss, fertility or kids' details; no hashtags; max 30 words;
format: I loved your "<short topic>" video, <one specific warm detail>!
Captions:
{caps}
Compliment: {c}
If it already meets every rule, return {{"ok": true}}. Otherwise return {{"ok": false, "fixed": "<rewritten compliment>"}}.
JSON only."""


def check_compliment(c, caps):
    try:
        m = client.messages.create(model=MODEL, max_tokens=2000, messages=[{"role": "user",
                                   "content": CHECK.format(caps=caps, c=c)}])
        t = _txt(m)
        d = json.loads(t[t.find("{"): t.rfind("}") + 1])
        if not d.get("ok") and d.get("fixed"):
            print(f"  compliment fixed: {c!r} -> {d['fixed']!r}", flush=True)
            return d["fixed"].strip()
    except Exception as e:
        print("  compliment check failed:", e, flush=True)
    return c


NADIA = """You are Yulia from Quiver (tiny family app company, my sister and I). Draft a short reply email
to a TikTok creator who answered our collab email. Rules (Nadia Zueva's method, never break):
- BASE price = creator median views (last 30 days, no pinned) x $2 per 1000 views; up to $5 per 1000 only for strong US audience.
  US creators rarely accept $25; $50 base is acceptable only if median >= 10,000.
- BONUS on top: +$25 per full 25,000 organic views counted on day 14, cap $500 total per video.
- Their ask vs our ceiling (ceiling = base above): ask <= ceiling: say yes (once ask a small discount for a series or full prepayment).
  ask up to 1.7x ceiling: offer our ceiling. ask up to 3x: our ceiling for fewer videos / lower base + bonus.
  ask > 3x ceiling: one-sentence warm decline citing our stage (not their price), door open.
- Max two negotiation rounds. Before any payment ask for TikTok Analytics screenshots: audience by country AND by age.
- If they are a manager/agency or send a rate card/media kit: polite decline.
- Never mention usage rights, Spark/paid ads, draft approval, CPI, PayPal fees, IVF or health details.
- English, warm, under 120 words, sign "Yulia".
Creator: @{handle}, median views {median}, followers {followers}.
Their reply: {reply}
Return only the email body."""


def reply_draft(handle, median, followers, reply):
    msg = client.messages.create(model=MODEL, max_tokens=2000, messages=[{"role": "user",
          "content": NADIA.format(handle=handle, median=median, followers=followers, reply=reply)}])
    return _txt(msg).strip()


QUERIES = """Quiver is an iOS pelvic floor app for US women 28+: postpartum recovery, perimenopause/menopause, core strength,
bladder leaks, intimacy, moms, women's fitness and wellness after 30/40/50.
We search TikTok videos to find small English-speaking women creators whose audience fits.
Already used search phrases: {used}
Give 40 NEW short TikTok search phrases (2-5 words, how real creators caption videos) that are different from the used ones
and still reach this audience (life stages, routines, mom life, women's health, fitness, relationships, wellness niches).
JSON array of strings only."""


def more_queries(used):
    try:
        m = client.messages.create(model=MODEL, max_tokens=3000, messages=[{"role": "user",
                                   "content": QUERIES.format(used=", ".join(used[-400:]))}])
        t = _txt(m)
        return [q.strip().lower() for q in json.loads(t[t.find("["): t.rfind("]") + 1]) if isinstance(q, str) and q.strip()]
    except Exception as e:
        print("  more_queries failed:", e, flush=True)
        return []
