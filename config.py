"""All rules live here. Change numbers here, not in code."""

# --- Daily volume ---
DAILY_SEND_LIMIT = int(__import__("os").environ.get("TARGET") or 60)   # first-email cap per day
SEND_WINDOW_MIN = 120          # spread sends over ~2 hours (8:00-10:00 Berlin)
BOUNCE_STOP_RATE = 0.03        # stop sending if >3% bounced
FOLLOWUP_AFTER_DAYS = 4        # one follow-up only (Nadia rule)

# --- Strict creator rules (do not relax) ---
FOLLOWERS_MIN = 1_500
FOLLOWERS_MAX = 60_000
MEDIAN_MIN = 2_000             # median views of 5 unpinned videos older than 7 days
VIEWS_PER_FOLLOWER_MIN = 0.7
MEDIAN_VIDEOS = 5
MIN_VIDEO_AGE_DAYS = 7

AGENCY_WORDS = ["agency", "mgmt", "management", "talent", "agencia", "agentur",
                "represented by", "booking@", "manager"]
UGC_WORDS = ["ugc", "rate card", "ratecard", "content creator for brands"]
BAD_EMAIL_DOMAINS = ["mgmt", "talent", "agency", "media.com", "collective"]

# --- What to search ---
HASHTAGS = [
    # moms / postpartum
    "postpartum", "postpartumbody", "postpartumrecovery", "momlife", "momof2", "momof3",
    "ftm", "newmom", "csectionrecovery", "diastasisrecti", "momover40",
    # pelvic floor / leaking
    "pelvicfloor", "pelvicfloorexercises", "kegel", "bladderleaks", "peewhenisneeze",
    "incontinence", "coreandfloor",
    # 40+ / perimenopause / menopause
    "perimenopause", "menopause", "over40women", "womenover40", "fitover40",
    "strengthtrainingover40", "midlifewomen", "hormonehealth",
    # intimacy / libido / confidence
    "lowlibido", "libido", "femalelibido", "womenslibido", "sexdrive", "intimacy",
    "womenshealth", "selfconfidence",
    # mobility / sedentary / longevity
    "mobility", "stretching", "deskjob", "sedentarylifestyle", "longevity", "pilates",
    "wallpilates", "homeworkout",
]

# --- Payback numbers (Nadia) ---
USD_PER_1000_US_VIEWS = 6
MIN_US_SHARE = 0.30

# --- Sender ---
SENDER_NAME = "Yulia"
SENDER_EMAIL = "yulia@beachheadapps.com"
SIGNATURE = "Yulia\nQuiver - pelvic floor exercises app"
TIMEZONE = "Europe/Warsaw"   # send 8:00, report 9:00

# --- Extra filters (Yulia, 17 Dec) ---
MIN_CREATOR_AGE = 28          # judged from bio/captions; unclear -> allowed, flagged
MAX_DAYS_SINCE_POST = 30
ADULT_WORDS = ["onlyfans", "only fans", "fansly", "18+", "spicy", "linktr.ee/spicy", "nsfw", "of link"]
PAUSE_DATES = []   # Yulia 17 Dec: send through holidays

# --- Account search (cheapest source: followers + bio come in the search result) ---
USER_QUERIES = [
    "postpartum journey", "mom life", "mama", "toddler mom", "new mom", "pregnancy",
    "fit mom", "mom workout", "mom over 30", "40 and fabulous", "over 50", "menopause weight",
    "hot flashes", "pelvic floor physio", "diastasis recti", "core restore", "c section",
    "mom blogger", "busy mom", "homeschool mom", "military wife", "nurse mom", "teacher mom",
    "wellness mom", "healthy mom", "yoga mom", "running mom", "lifting mom", "midlife women",
    "postpartum mom", "mom of 2", "mom of 3", "boy mom", "girl mom", "sahm", "working mom",
    "pelvic floor", "postpartum fitness", "mom fitness", "mom over 40", "perimenopause",
    "menopause", "women over 40", "midlife", "hormone health", "pilates mom", "wall pilates",
    "mobility", "women's health", "intimacy coach", "self love mom", "lifestyle mom",
]

# --- Video search (main source: authors whose videos get views now) ---
VIDEO_QUERIES = [
    "postpartum recovery", "postpartum body", "postpartum workout", "postpartum belly", "csection recovery",
    "diastasis recti", "pelvic floor exercises", "pelvic floor after birth", "kegel exercises", "peeing when sneezing",
    "bladder leaks", "mom of 2 day in my life", "mom of 3 routine", "sahm day in the life", "working mom routine",
    "mom morning routine", "toddler mom life", "new mom tips", "first time mom", "mom body after baby",
    "perimenopause symptoms", "perimenopause weight", "menopause symptoms", "hot flashes", "hormones over 40",
    "women over 40 workout", "strength training over 40", "fit over 40 women", "midlife woman", "over 50 fitness women",
    "low libido women", "libido after baby", "intimacy after baby", "sex after birth", "marriage after kids",
    "wall pilates", "pilates at home", "core workout for moms", "mobility routine women", "stretching routine",
    "desk job back pain", "posture exercises", "self care for moms", "mom burnout", "mom confidence",
    "weight loss after baby", "mom fitness journey", "home workout mom", "walking pad mom", "mom glow up",
]

APP_LINK = "https://apps.apple.com/pl/app/quiver-pelvic-floor-exercises/id6756310613"
