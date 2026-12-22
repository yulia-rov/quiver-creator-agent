"""All rules live here. Change numbers here, not in code."""

# --- Daily volume ---
_env = __import__("os").environ
PER_BOX1 = int(_env.get("PER_BOX1") or 70) # first emails per day from yulia@beachheadapps.com
PER_BOX2 = int(_env.get("PER_BOX2") or 70) # first emails per day from the second (personal Gmail) mailbox
_t = int(_env.get("TARGET") or 0) # manual test runs pass a small target; 60 = old default, treated as "not set"
DAILY_SEND_LIMIT = _t if _t and _t != 60 else PER_BOX1 + PER_BOX2 # first-email cap per day, both mailboxes
SEND_WINDOW_MIN = 90
AUTO_REPLY = __import__('os').environ.get('AUTO_REPLY') == '1'   # 1 = agent itself sends thank-you declines and agency declines; prices/yes/unclear always go to Yulia as drafts # spread sends 15:00-16:30 Warsaw (9-10:30 am New York), both mailboxes in parallel
BOUNCE_STOP_RATE = 0.05        # stop sending if >3% bounced
FOLLOWUP_AFTER_DAYS = 1        # one follow-up only (Nadia rule), 24h after the first email (Yulia, 22 Dec)
FOLLOWUP_MAX_PER_RUN = 60      # safety cap: the backlog is worked off over a few days, oldest first

# --- Strict creator rules (do not relax) ---
FOLLOWERS_MIN = 1_500
FOLLOWERS_MAX = 60_000
MEDIAN_MIN = 2_000             # median views of the last 5 unpinned videos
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
    # added 21 Dec: narrower tags, US audience (no UK/AU-only tags)
    "postpartumjourney", "postpartumfitness", "postpartumweightloss", "fourthtrimester",
    "pregnancyjourney", "prenatalworkout", "birthstory", "momsoftiktok", "sahmlife",
    "girlmom", "boymom",
    "pelvichealth", "pelvicfloorphysio", "pelvicfloortherapy", "pelvicfloorstrength",
    "deepcorework", "hypopressive", "womenshealthphysio",
    "menopausejourney", "menopausesymptoms", "perimenopausesymptoms", "menopausefitness",
    "over50women", "over50fitness", "strengthover40",
    "pilatesathome", "lowimpactworkout", "gentleworkout", "hipmobility", "stretchroutine",
    "walkingworkout",
    # added 21 Dec: intimacy / libido segment (adult filter stays on)
    "sexualwellness", "womenssexualhealth", "sexualconfidence", "femalepleasure",
    "libidoboost", "postpartumintimacy", "intimacyafterbaby", "sexeducation",
]

# --- Payback numbers (Nadia) ---
USD_PER_1000_US_VIEWS = 5     # Yulia decision 21 Dec 2026
MIN_US_SHARE = 0.30

# --- Sender ---
SENDER_NAME = "Yulia"
SENDER_EMAIL = "yulia@beachheadapps.com"
SIGNATURE = "Yulia\nQuiver - pelvic floor exercises app"
TIMEZONE = "Europe/Warsaw"   # send 8:00, report 9:00

# --- Extra filters (Yulia, 17 Dec) ---
MIN_CREATOR_AGE = 28          # judged from bio/captions; unclear -> allowed, flagged
MAX_DAYS_SINCE_POST = 30
ADULT_WORDS = ["onlyfans", "only fans", "fansly", "18+", "spicy", "linktr.ee/spicy", "nsfw", "of link",
               "sex toys", "kink", "escort", "adult content"]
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

APP_LINK = "https://apps.apple.com/us/app/quiver-pelvic-floor-exercises/id6756310613"

# more topical video queries (authors of videos that get views now)
VIDEO_QUERIES += [
    "postpartum anxiety", "postpartum hair loss", "postpartum outfit", "postpartum must haves", "4 months postpartum",
    "6 months postpartum", "1 year postpartum", "postpartum mental health", "fourth trimester", "postpartum recovery tips",
    "pregnancy after 30", "third trimester", "pregnancy workout", "birth story", "vbac",
    "pelvic floor therapy", "pelvic floor physical therapy", "prolapse", "leaking when running", "core after baby",
    "mummy tummy", "ab separation", "c section pouch", "c section scar", "tummy time mom",
    "mom of 3", "mom of 4", "boy mom", "girl mom", "twin mom",
    "toddler and baby routine", "stay at home mom routine", "night routine mom", "mom cleaning routine", "mom grocery haul",
    "mom vlog", "day in my life mom", "realistic mom life", "mom humor", "motherhood is hard",
    "millennial mom", "mom over 35", "mom over 40", "new mom over 30", "older mom",
    "perimenopause belly", "perimenopause anxiety", "perimenopause sleep", "menopause weight gain", "menopause belly",
    "hrt menopause", "hormone balance women", "pcos weight loss", "thyroid women", "cortisol belly",
    "women strength training", "glute workout at home", "pilates reformer", "somatic workout", "lazy girl workout",
    "low impact workout", "12 3 30 workout", "walking for weight loss", "hot girl walk", "cozy cardio",
    "intimacy tips marriage", "married life humor", "husband and wife", "relationship after baby", "date night ideas",
    "self care routine women", "that girl routine", "wellness routine", "healthy habits women", "5 minute workout",
    "morning stretch", "yoga for beginners", "breathing exercises", "posture fix", "back pain relief",
    "working mom morning", "corporate mom", "nurse mom", "teacher mom", "single mom life",
    "mom weight loss journey", "fitness mom", "busy mom workout", "mom bod", "body after kids",
    "gentle parenting", "homeschool mom", "farm mom", "military wife", "christian mom",
    "40 and fabulous", "aging gracefully", "over 45 women", "50 year old woman", "midlife crisis women",
]
VIDEO_QUERIES = list(dict.fromkeys(VIDEO_QUERIES))

# --- added 22 Dec (Yulia): new categories ---
HASHTAGS += [
    "postpartumcoach", "prenatalpilates", "birthprep", "strollerworkout", "runningmom", "crossfitmom",
    "pelvichealthpt", "barreworkout", "somaticworkout", "cyclesyncing", "pcosjourney", "ttcjourney",
    "painfulsex", "vaginismus", "vaginaldryness", "sexaftermenopause", "intimacycoach", "sextherapist",
]
HASHTAGS = list(dict.fromkeys(HASHTAGS))

USER_QUERIES += [
    "postpartum coach", "pilates girl", "gym girl", "fit mama", "wellness girl", "lifestyle blogger mom",
    "vlogger mom", "daily vlog mom", "aesthetic mom", "mom influencer", "motherhood", "mama of 2",
    "boymama", "girlmama", "young mom", "millennial mama", "home mom", "mom fashion",
    "mom fitness coach", "women's fitness", "pelvic floor physio", "pelvic health physical therapist",
    "doula", "postpartum doula", "lactation consultant", "sex therapist", "sex educator",
    "intimacy coach", "women's health", "ob gyn",
]
USER_QUERIES = list(dict.fromkeys(USER_QUERIES))

VIDEO_QUERIES += [
    # postpartum
    "postpartum weight loss", "postpartum workout at home", "postpartum belly pooch", "postpartum routine",
    "postpartum night routine", "postpartum hormones", "postpartum depression", "postpartum body acceptance",
    "postpartum wardrobe", "postpartum life update", "3 months postpartum", "8 months postpartum",
    "9 months postpartum", "2 years postpartum",
    # pregnancy / birth
    "pregnancy update", "pregnancy symptoms", "second trimester", "pregnancy fitness", "labor and delivery",
    "hospital bag", "induction story", "epidural story", "second baby", "pregnant with second",
    "prenatal pilates", "pregnancy yoga", "birth prep", "birth doula", "pelvic floor in pregnancy",
    # moms / daily life
    "mom of one", "mom of two under 3", "newborn routine", "baby wearing", "sleep training", "toddler tantrums",
    "mom hacks", "mom lunch ideas", "mom skincare", "mom outfit", "mom shopping haul", "target haul mom",
    "amazon mom finds", "baby led weaning", "meal prep mom",
    # fitness for moms
    "stroller workout", "mom gym routine", "10 minute workout mom", "abs after baby", "home pilates mom",
    "glute workout mom", "low impact cardio mom", "beginner workout women", "gym for beginners women",
    "lifting for women", "protein for women", "walking pad",
    # running / crossfit
    "running mom", "couch to 5k women", "crossfit mom", "hyrox women", "leaking when jumping",
    "trampoline leak", "leaking when running", "marathon mom",
    # coaches / physio
    "women's fitness coach", "pelvic floor physio", "doula", "postpartum doula", "lactation consultant",
    "pelvic health physical therapist",
    # gentle fitness
    "barre", "somatic yoga", "gentle yoga", "stretch and strengthen", "28 day challenge", "reformer pilates women",
    # lifestyle
    "day in my life", "week in my life", "get ready with me mom", "mom of 2 vlog", "sunday reset",
    "morning routine", "night routine", "productive day", "clean with me", "cozy day", "apartment tour",
    "capsule wardrobe", "skincare over 30", "coffee and cozy",
    # women's health
    "women's health tips", "gut health women", "cycle syncing", "period problems", "pcos",
    "birth control side effects", "iron deficiency women", "hormone testing", "fertility journey", "ttc journey",
    # pain / body
    "back pain women", "hip pain", "sciatica", "tailbone pain", "constipation", "bloating",
    # body image / confidence
    "body image after baby", "stretch marks", "loose skin", "mom tummy", "confidence after kids",
    "self love journey", "glow up after baby", "wedding weight", "couple fitness", "wife life",
    # intimacy / pain during sex / libido
    "painful sex", "pain during sex", "vaginismus", "vaginal dryness", "low libido women",
    "how to get your libido back", "sex after baby", "sex after menopause", "pleasure gap",
    "intimacy in marriage", "mismatched libido", "women's pleasure", "couples wellness",
    # life transitions
    "divorce journey", "empty nest", "just turned 40", "newlywed", "trying to conceive",
]
VIDEO_QUERIES = list(dict.fromkeys(VIDEO_QUERIES))