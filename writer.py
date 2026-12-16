"""Builds the first email. The template is fixed (Yulia approved it);
the model only writes the first name and ONE compliment sentence about a real video."""
import os, json, anthropic

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")
client = anthropic.Anthropic()

SUBJECT = "Collab {handle} x Quiver"

BODY = """Hi {first},

{compliment}

We're behind Quiver, a mobile app that works as a pocket pelvic floor coach: a personal 5-minute daily practice for a stronger core, better intimacy, and recovery after birth or through menopause.

We'd love to do a short paid series with you - 3 videos in your own style. It doesn't need to be a big production, just you being you.

What would your rate be? And if the timing or budget doesn't work, a quick "no" is totally fine ❤️

Yulia
Quiver - pelvic floor exercises app"""

PROMPT = """You write one sentence for a cold email to a TikTok creator.
Creator display name: {name}
Handle: @{handle}
Bio: {bio}
Recent video captions (newest first):
{captions}

Return JSON: {{"first": "<first name, or '{handle}' if no clear first name>",
"compliment": "<ONE warm, specific sentence (max 25 words) about one concrete video or theme above. No flattery cliches, no emojis, no hashtags. Never mention health conditions, fertility, IVF, pregnancy loss, weight, or anything private.>"}}"""


AGE_PROMPT = """From this TikTok creator's bio and captions, judge two things.
Bio: {bio}
Captions: {caps}
Return JSON {{"age": "under28" | "28plus" | "unclear", "adult_content": true|false}}.
under28 signals: student/school/college, ages 18-27 stated, 'gen z', 'young mom 2x'. 28plus: kids in school, 'over 30/40', perimenopause, menopause, decades of career."""


def age_check(p, vids):
    caps = " | ".join(v["desc"][:150] for v in vids[:8])
    m = client.messages.create(model=MODEL, max_tokens=60, messages=[{"role": "user",
        "content": AGE_PROMPT.format(bio=p["bio"][:300], caps=caps)}])
    t = m.content[0].text
    return json.loads(t[t.find("{"): t.rfind("}") + 1])


def first_email(p, vids):
    caps = "\n".join(f"- {v['desc'][:200]}" for v in vids[:5])
    msg = client.messages.create(
        model=MODEL, max_tokens=300,
        messages=[{"role": "user", "content": PROMPT.format(
            name=p["name"], handle=p["handle"], bio=p["bio"][:300], captions=caps)}])
    text = msg.content[0].text
    data = json.loads(text[text.find("{"): text.rfind("}") + 1])
    return (SUBJECT.format(handle="@" + p["handle"]),
            BODY.format(first=data["first"].strip(), compliment=data["compliment"].strip()))


NADIA = """You are Yulia from Quiver (tiny family app company, two sisters). Draft a short reply email
to a TikTok creator who answered our collab email. Rules (never break):
- Our scale for creators their size: $25 upfront before filming + $25 per full 25,000 organic views on day 14, up to $500 per video.
- Value check: expected views = median/3; value = expected views * US share * $6/1000 (assume US share 0.5 until we see a screenshot).
  ratio = value / their per-video price. ratio>=1: say yes (once ask a small discount). 0.6-1: one counter at our max.
  0.33-0.6: our max for fewer videos. <0.33: warm decline citing our stage, not their price, door open.
- Before paying, ask for TikTok Analytics screenshots of the audience by country AND by age. We need US >= 30% and few viewers under 25.
- Never mention usage rights, Spark/paid ads, draft approval, CPI, PayPal fees, IVF or health details.
- If they ask a question, answer it simply. If they are an agency/manager or send a UGC rate card: polite decline.
- English, warm, under 120 words, sign "Yulia".
Creator: @{handle}, median views {median}, followers {followers}.
Their reply: {reply}
Return only the email body."""


def reply_draft(handle, median, followers, reply):
    msg = client.messages.create(model=MODEL, max_tokens=500, messages=[{"role": "user",
          "content": NADIA.format(handle=handle, median=median, followers=followers, reply=reply)}])
    return msg.content[0].text.strip()
