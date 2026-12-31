"""Builds the first email. The template is fixed (Yulia approved it);
the model only writes the first name and ONE compliment sentence about a real video."""
import os, re, json, anthropic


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


import config as C

ASK_PROMPT = """Creator reply email below. Find the price she asks for ONE short video. Return JSON only:
{{"ask_usd": number or null, "package": true/false}}
Convert to US dollars roughly (GBP x1.3, EUR x1.1, AED x0.27, XOF x0.0017, CAD x0.73, AUD x0.65). If only a package price for several videos is given,
divide by the number of videos. If no price is named, null.
Reply: {t}"""


def ask_usd(reply):
    try:
        m = client.messages.create(model=MODEL, max_tokens=500, messages=[{"role": "user", "content": ASK_PROMPT.format(t=reply[:2500])}])
        t = _txt(m)
        d = json.loads(t[t.find("{"): t.rfind("}") + 1])
        v = d.get("ask_usd")
        return float(v) if v is not None else None
    except Exception as e:
        print("  ask parse failed:", e, flush=True)
        return None


def decide(median, ask):
    """Nadia ratio bands. Returns (decision, ceiling_usd, ratio). Decision is made by code, never by the model.
    value = (median / 3) / 1000 * USD_PER_1000_US_VIEWS (optimistic: 100% US audience)."""
    if median is None or median < C.MEDIAN_MIN:
        return "DECLINE", None, None
    value = median / 3 / 1000 * getattr(C, "USD_PER_1000_US_VIEWS", 5)   # best case until a screenshot exists: all views at tier-1 $5 (Nadia, Yulia 21 Dec 2026)
    if ask is None:
        return "NO_PRICE", round(value), None
    ratio = value / ask if ask else 99
    if ratio >= 1:
        return "ACCEPT", round(ask), ratio
    if ratio >= 0.6:
        return "CEILING", round(value), ratio
    if ratio >= 0.33:
        return "COUNTER", round(value), ratio
    return "DECLINE", None, ratio


DRAFT_PROMPT = """You are Yulia from Quiver (tiny family app company, my sister and I). Write a short reply email to a TikTok creator.
The decision is already made. Follow it exactly, never change numbers, never add prices, never mention a scale or formula.
DECISION: {decision}
{detail}
Style: English, warm, under 110 words, sign "Yulia". No usage rights, no Spark/paid ads, no draft approval, no CPI, no PayPal fees, no health details.
Creator: @{handle}. Their reply: {reply}
Return only the email body (no subject)."""

DETAILS = {
    "DECLINE": "Warm decline. Say we are a very small team at an early stage, our budget for this first round is very small, so we can't make a collab work right now; we'd love to stay in touch. Do NOT mention any number or counter-offer.",
    "NO_PRICE": "She did not give a price. Do NOT offer or hint at any number. Thank her, answer her questions briefly and honestly. If she asks our budget, say we work with a small upfront payment plus a bonus based on how the video performs, and we will share the exact numbers once we confirm the audience is a good fit. Ask for a screenshot of her audience by country and gender (TikTok Analytics -> Viewers, Locations and Gender tabs) and say that right now we are focused on the US.",
    "ACCEPT": "Say yes to her price of about ${ceiling} for one video clearly. Mention free Premium. Ask for a screenshot of audience by country and gender before payment. Ask once, politely, for a small discount (for example for full payment upfront); if she already declined that, do not ask. Say we will send a one-page summary to reply 'I agree'.",
    "CEILING": "Offer one honest number: ${ceiling} total for one short video (a flat ceiling, no extra bonus talk), plus free Premium. Ask for the audience screenshot (by country and gender) first. Do not negotiate further.",
    "COUNTER": "Offer one number: ${ceiling} for one test video (one video, no package), plus free Premium. Ask for the audience screenshot (by country and gender) first. Do not negotiate further.",
}


def reply_draft(handle, median, followers, reply):
    try:
        med = float(str(median).replace(",", "")) if median not in (None, "") else None
    except Exception:
        med = None
    try:   # recompute the median live: the CRM value may come from the old formula
        import tiktok
        p = tiktok.profile(str(handle).lstrip("@"))
        live = tiktok.median_views(tiktok.recent_videos(p["uid"]))
        if live is not None:
            med = float(live)
    except Exception as e:
        print("  live median failed, using CRM value:", e, flush=True)
    ask = ask_usd(reply)
    decision, ceiling, ratio = decide(med, ask)
    print(f"  decision @{handle}: median={med} ask={ask} ratio={ratio} -> {decision} {ceiling}", flush=True)
    detail = DETAILS[decision].replace("${ceiling}", f"${ceiling}")
    msg = client.messages.create(model=MODEL, max_tokens=2000, messages=[{"role": "user",
          "content": DRAFT_PROMPT.format(decision=decision, detail=detail, handle=handle, reply=reply[:2500])}])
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


SCREENSHOT_PROMPT = """You are Yulia from Quiver (iOS pelvic floor exercises app, tiny family company: me and my sister). A TikTok creator answered our first email and did NOT decline.
Write a SHORT, warm, friendly reply (45-85 words), the way a kind real person types an email to someone she likes. Structure:
1. "Hi {first}," then one or two warm, genuine sentences that react to what she actually wrote (a small personal touch: her story, her words, her content, e.g. "So lovely to hear from you!" or "Thank you for the kind words, they made my day!"). Sound human and kind, not corporate. If she asked a question about the app, answer it in one or two sentences using only the facts below.
2. Then ask simply: "Could you share a screenshot of your audience (TikTok Analytics -> Viewers: age, gender and top countries)?"
3. Then exactly this one sentence: "It just helps us get to know you and your community a little better 💛" (no period, the yellow heart emoji ends the email body; never use any other emoji) Do NOT mention offers, rates, prices or payment at all.
4. No signature (added automatically).
If she said something kind or generous (e.g. that she will keep her rate low for a small company), thank her for it warmly and specifically in one sentence, WITHOUT naming or accepting any number and without discussing rates further. Answer her actual words.
STYLE RULES: never write stock phrases like "We really appreciate you sharing", "thank you for sharing what you had in mind", "I appreciate you taking the time", "we're thrilled", "excited to explore". No flattery, no long thank-yous, no exclamation overload (one at most). Do not name any price or number, even if she did.
FACTS you may use if she asks: Quiver is a pelvic floor exercises app for women; free Premium; about 20 minutes of filming; no script; no draft approval; we prepare a demo clip. Nothing else (no rights, no health claims, no dates).
Language: English unless she wrote in another language, then reply in hers (translate the fixed sentence naturally).
Creator: @{handle}. Her reply:
{reply}
Return only the middle text."""


def her_name(reply, fallback, display=""):
    """First name she signs her reply with (e.g. 'Best, mimi' -> 'Mimi'); fallback = name from her TikTok profile."""
    try:
        msg = client.messages.create(model=MODEL, max_tokens=60, messages=[{"role": "user", "content":
            "Below is an email reply from a creator. If she signs it with a first name or says her name (e.g. after 'Best,', 'Thanks,', 'Xx', 'I'm Anna'), "
            "answer with ONLY that first name, properly capitalized (one word, letters only). If there is no clear first name, answer NONE.\n\n" + reply[:2500]}])
        n = _txt(msg).strip().split()[0].strip(".,!:;-*_\"'") if _txt(msg).strip() else ""
        if n and n.upper() != "NONE" and n.isalpha() and 2 <= len(n) <= 20 and n.lower() not in ("yulia", "quiver", "beachhead", "founder", "sister", "team"):
            return n[0].upper() + n[1:] if n.islower() or n.isupper() else n
    except Exception:
        pass
    return display or fallback


def screenshot_reply(handle, first, reply, display=""):
    first = her_name(reply, first, display)
    for _try in range(3):   # the model sometimes returns an empty answer: ask again
        msg = client.messages.create(model=MODEL, max_tokens=1500, messages=[{"role": "user",
              "content": SCREENSHOT_PROMPT.format(handle=handle, first=first, reply=reply[:2500])}])
        try:
            t = _txt(msg).strip()
            if t:
                return t
        except StopIteration:
            pass
    raise RuntimeError("empty draft from the model")


# ---------------------------------------------------------------------------------------------------------------
# Automatic first reply (the agent answers a creator's first non-decline reply itself and asks for the audience screenshot).
# Style comes from the generic samples in _STYLE below.
import json as _json

# Style samples: generic and anonymous on purpose (the repository is public, so no real creators, names or prices here).
_STYLE = [
    {"her": "Hi! This sounds really interesting, I had a baby a few months ago so this is very relevant to me. What would the collaboration look like?",
     "ours": "Hi [name],\n\nCongratulations on your little one, and thank you so much for the kind words! It would be one short TikTok on your own page, in your own words and style, whatever feels natural to you. No script, and about 20 minutes of filming, we also send a short demo clip and free Premium so you can try everything first.\n\nCould you please share a screenshot of your audience (TikTok Analytics -> Viewers: age, gender and top countries)?\n\nIt just helps us get to know you and your community a little better 💛"},
    {"her": "Thanks for reaching out. I'd be open to it, is this paid? My usual rate is [a number] per video.",
     "ours": "Hi [name],\n\nThank you for being so open with us, it really helps! We are a tiny family company, just my sister and me, so we like to get to know each creator first and find something that feels fair for both sides.\n\nCould you please share a screenshot of your audience (TikTok Analytics -> Viewers: age, gender and top countries)?\n\nIt just helps us get to know you and your community a little better 💛"},
    {"her": "Do I need to follow a script? And how long should the video be?",
     "ours": "Hi [name],\n\nThanks for asking! No script at all, you tell it your way, a short video of about 20 minutes of filming at most, and we send a demo clip you can use if you like. Your voice is the reason we wrote to you.\n\nCould you please share a screenshot of your audience (TikTok Analytics -> Viewers: age, gender and top countries)?\n\nIt just helps us get to know you and your community a little better 💛"},
]

def _examples():
    return _STYLE

SCREENSHOT_LINE = "Could you please share a screenshot of your audience (TikTok Analytics -> Viewers: age, gender and top countries)?"
FIXED_LINE = "It just helps us get to know you and your community a little better 💛"

AUTOREPLY_PROMPT = """You are Yulia, founder of Quiver (a pelvic floor exercises app for women; a tiny family company: me and my sister). A TikTok creator answered our first email and did NOT decline. Write the reply exactly the way Yulia writes: warm, simple, personal, a kind real person, never corporate and never "AI style".

Here are examples of complete emails Yulia sends (the greeting, the screenshot question and the closing line in them are added automatically, you write only what is between the greeting and the screenshot question). Copy their tone and warmth:
{examples}

RULES
1. Write ONLY the middle of the email: one or two genuine sentences reacting to what SHE actually wrote (her story, her words, her situation), then answer every question she asked in one or two plain sentences, using only the FACTS below. Do NOT write a greeting, do NOT ask for any screenshot, do NOT write a closing line and no signature: the greeting, the screenshot question and the closing line are added automatically after your text.
2. 25-80 words.
5. NEVER write any price, number, currency, "rate", "budget", "payment", "offer" or "package", even if she named one. If she shared a price, just thank her warmly for being open and flexible, without repeating or accepting any number.
6. If she asks about usage rights, ads, reposting, exclusivity, contracts or "advertising usage requirements": answer only with what the deliverable is: one organic TikTok on her own page, in her own words, nothing else expected from her. Do not mention rights at all. Questions about platform, creative direction, timing or what we expect are NORMAL: answer them plainly and confidently from the FACTS (platform = TikTok; creative direction = totally hers, no script, no approval; timing = flexible, she picks what suits her). If she asks about our budget, payment terms, the brief, timeline, or whether the campaign is eligible for sponsored/paid-partnership content, always answer in one warm sentence: "we'll go through all the details together (brief, timing and the paid-partnership setup) once we get to know your audience a little better". Never give a number, the word "budget" or "payment": say warmly that we'll go through all the details together once we get to know her audience a little better.
7. Forbidden stock phrases: "We really appreciate you sharing", "I appreciate you taking the time", "we're thrilled", "excited to explore", "valued member", "truly value". At most one exclamation mark. Emoji: only the yellow heart at the very end.
8. Reply in English.
FACTS you may use: Quiver is a pelvic floor exercises app for women (short daily personalized plans); it is just my sister and me; free unlimited Premium for creators; one short organic TikTok on her own page, in her own words and style; about 20 minutes of filming; we send a short demo clip; no script; no draft approval; our goal is to raise awareness of why pelvic floor health matters for women and to make this information and these exercises easier to access for many more women. Platform is TikTok only. Timing is flexible and she chooses what suits her schedule. Nothing else (no fixed dates, no health claims).

Creator: @{handle}
Her reply:
{reply}

Return only the email body."""

AUTOREPLY_JUDGE = """You check an email that is about to be sent automatically from Yulia (founder of a small app, Quiver) to a TikTok creator.
The creator wrote:
{reply}

The email we will send:
{body}

Answer FAIL: <short reason> if ANY of these is true, otherwise answer OK.
- it wrongly or rudely answers a question the creator asked about platform, creative direction or timing (a missing answer is NOT a failure: any questions about brief, payment terms, budget, rates, sponsored-content eligibility or usage/ad rights are covered by one warm sentence that we will go through all details together after we see her audience, and that is fully enough)
- it names or accepts a price, rate, amount of money or package
- it promises something not in this list: free Premium, one organic TikTok (platform TikTok), about 20 minutes of filming, demo clip, no script, no draft approval, flexible timing, creative direction is hers
- it sounds like a stock corporate/AI email, is rude, pushy, or odd
- it does not react to what she actually wrote (a warm thank-you for her openness is ENOUGH when she named rates or a package: our rule is to NEVER discuss, repeat or accept any number at this stage, so do NOT fail an email for leaving her rates or package question unanswered)
Answer with one line only."""

_BAD = re.compile(r"[$£€]\s?\d|\d\s?(usd|eur|gbp|cad)\b|\brates?\b|\bprices?\b|\bbudget|\bpayments?\b|\bpay(ing)?\b|\boffer|\bpackage|usage|rights|spark|exclusiv|licens|contract|"
                  r"really appreciate you sharing|taking the time|thrilled|excited to explore|valued member|truly value", re.I)

def check_autoreply(body, first, reply):
    """'' if the text may be sent automatically, otherwise the reason."""
    if not body.startswith(f"Hi {first},") or first.strip().lower() in ("yulia", "quiver", "there", "") and False:
        return "greeting"
    if first.strip().lower() in ("yulia", "quiver", "beachhead", "founder"):
        return "greeting name is ours, not hers"
    if SCREENSHOT_LINE not in body:
        return "screenshot question missing"
    if not body.rstrip().endswith(FIXED_LINE):
        return "closing sentence missing"
    w = len(body.split())
    if w < 30 or w > 150:
        return f"length {w} words"
    m = _BAD.search(body.replace(SCREENSHOT_LINE, ""))
    if m:
        return "forbidden word: " + m.group(0)
    if body.count("!") > 2:
        return "too many exclamation marks"
    last = "no answer"
    for _try in range(3):   # the model sometimes returns an empty answer: ask again
        try:
            j = client.messages.create(model=MODEL, max_tokens=3000, messages=[{"role": "user",
                  "content": AUTOREPLY_JUDGE.format(reply=reply[:2000], body=body)}])
            print("   judge stop_reason:", getattr(j, "stop_reason", "?"), "blocks:", [getattr(b, "type", "?") for b in j.content], flush=True)
            t = _txt(j).strip()
        except Exception as e:
            last = "judge error: " + (str(e)[:80] or type(e).__name__)
            continue
        if not t:
            continue
        if t.upper().startswith("OK"):
            return ""
        return "judge: " + t[:160]
    return last

def autoreply(handle, first, reply, display=""):
    """Returns (body, problem). problem == '' -> safe to send automatically."""
    first = her_name(reply, first, display)
    ex = "\n\n".join(f"--- Her message:\n{e['her']}\n--- Yulia's reply:\n{e['ours']}" for e in _examples())
    body, why = "", "empty"
    for _try in range(3):
        msg = client.messages.create(model=MODEL, max_tokens=1200, messages=[{"role": "user",
              "content": AUTOREPLY_PROMPT.format(examples=ex, first=first, shot=SCREENSHOT_LINE, fixed=FIXED_LINE, handle=handle, reply=reply[:2500])}])
        try:
            mid = _txt(msg).strip()
        except StopIteration:
            continue
        mid = re.sub(r"^\s*Hi [^\n]*,\s*", "", mid)                       # model added a greeting anyway
        mid = mid.replace(SCREENSHOT_LINE, "").replace(FIXED_LINE, "").strip()
        if not mid:
            continue
        body = f"Hi {first},\n\n{mid}\n\n{SCREENSHOT_LINE}\n\n{FIXED_LINE}"
        why = check_autoreply(body, first, reply)
        if not why:
            return body, ""
    return body, why or "empty"

def extract_price(reply):
    """Her price as a short string ('$300/video, $800/3 videos') or ''."""
    try:
        m = client.messages.create(model=MODEL, max_tokens=80, messages=[{"role": "user", "content":
            "Below is a creator's email. If she names a price for her videos, answer with ONLY a short summary such as '$300/video, $800/3 videos' "
            "(keep her currency). If she names no price, answer NONE.\n\n" + reply[:2500]}])
        t = _txt(m).strip().splitlines()[0].strip() if _txt(m).strip() else ""
        return "" if (not t or t.upper().startswith("NONE")) else t[:120]
    except Exception:
        return ""
