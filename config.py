"""All rules live here. Change numbers here, not in code."""

# --- Daily volume ---
_env = __import__("os").environ
PER_BOX1 = int(_env.get("PER_BOX1") or 70) # first emails per day from yulia@beachheadapps.com
PER_BOX2 = int(_env.get("PER_BOX2") or 70) # first emails per day from the second (personal Gmail) mailbox
_t = int(_env.get("TARGET") or 0) # manual test runs pass a small target; 60 = old default, treated as "not set"
DAILY_SEND_LIMIT = _t if _t and _t != 60 else PER_BOX1 + PER_BOX2 # first-email cap per day, both mailboxes
SEND_WINDOW_MIN = 12
AUTO_REPLY = __import__('os').environ.get('AUTO_REPLY') == '1'   # 1 = agent itself sends thank-you declines and agency declines; prices/yes/unclear always go to Yulia as drafts # spread sends 15:00-16:30 Warsaw (9-10:30 am New York), both mailboxes in parallel
BOUNCE_STOP_RATE = 0.05        # stop sending if >3% bounced
SEND_PAUSE = (2, 6)           # seconds between first emails (Yulia, 25 Dec)
FOLLOWUP_MIN_HOURS = 40        # one reminder only, >=40h after the first email, sent daily at 14:00 Warsaw = ~47h after a 15:00 first email (Yulia, 28 Dec)
FOLLOWUP_PAUSE = (10, 25)      # seconds between reminders
FOLLOWUP_MAX_PER_RUN = 250     # safety cap, oldest first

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
# company / support mailboxes and brand-account bios: never a creator (2026-12-31: a Ladder coach's bio email was support@joinladder.com)
ROLE_MAIL_PREFIXES = ["support@", "help@", "helpdesk@", "customer", "care@", "service@", "info@", "contact@", "press@", "pr@", "sales@",
                      "team@", "admin@", "office@", "orders@", "billing@", "partnerships@", "marketing@", "hr@", "jobs@", "careers@", "enquir", "inquir"]
BRAND_BIO_WORDS = ["official account", "official page", "customer support", "customer service", "our app", "download the app", "download our app",
                   "app store", "shop now", "use code", "join our team", "company account", "brand ambassador program"]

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
    "postpartum depression mom", "postpartum anxiety", "postpartum hair loss", "postpartum weight loss", "postpartum fitness", "postpartum belly wrap", "postpartum friendly workout", "postpartum stretch marks",
    "postpartum sex", "postpartum journey", "4th trimester", "breastfeeding mom routine", "pumping mom", "exclusive pumping", "breastfeeding journey", "newborn mom life",
    "mom of newborn", "mom of twins", "mom of 4", "boy mom", "girl mom", "stay at home mom routine", "sahm life", "mom life realistic",
    "mom life unfiltered", "toddler mom routine", "mom of toddlers", "motherhood journey", "motherhood tips", "mom hacks", "mom of 3 vlog", "day in the life of a mom",
    "day in my life stay at home mom", "busy mom routine", "mom evening routine", "mom reset routine", "mom self care routine", "mom wellness", "mom health journey", "mom workout routine",
    "mom gym routine", "mom of 2 fitness", "mom weight loss journey", "mom transformation", "mom bod", "mom pooch", "mom tummy", "belly after c section",
    "c section scar", "c section mom", "vbac", "birth story", "birth vlog", "pregnancy workout", "pregnancy fitness", "pregnancy tips",
    "pregnancy exercise", "third trimester", "first trimester", "pregnancy journey", "pregnant mom", "pregnancy symptoms", "prenatal pilates", "prenatal yoga",
    "prenatal workout", "labor prep", "pelvic pain pregnancy", "pelvic floor therapy", "pelvic floor physical therapy", "pelvic floor tips", "pelvic floor weak", "weak pelvic floor",
    "tight pelvic floor", "pelvic floor release", "pelvic health", "women's health", "women's health tips", "womens wellness", "women health education", "gynecologist tips",
    "ob gyn tips", "urinary incontinence", "stress incontinence", "leaking when jumping", "leaking when laughing", "bladder health", "bladder control", "kegel trainer",
    "kegel for women", "kegel benefits", "core and pelvic floor", "deep core workout", "core rehab", "diastasis recti workout", "diastasis recti exercises", "ab separation",
    "mummy tummy", "hip mobility women", "glute workout women", "low impact workout", "low impact cardio", "gentle workout", "beginner workout women", "beginner pilates",
    "pilates for beginners", "reformer pilates", "pilates workout", "pilates girl", "pilates routine", "pilates core", "pilates over 40", "pilates over 50",
    "yoga for women", "yoga flow", "yoga routine", "yoga for beginners", "yin yoga", "restorative yoga", "breathwork", "breathing exercises",
    "nervous system regulation", "somatic exercises", "somatic healing", "stress relief women", "anxiety relief tips", "self care sunday", "self care routine", "wellness routine",
    "morning routine women", "night routine women", "5am routine", "healthy habits women", "healthy lifestyle", "clean girl routine", "that girl routine", "glow up routine",
    "wellness vlog", "health journey", "weight loss journey women", "weight loss over 40", "weight loss over 50", "fat loss women", "menopause weight loss", "menopause belly",
    "menopause workout", "menopause tips", "menopause journey", "menopause brain fog", "menopause sleep", "menopause hormones", "perimenopause journey", "perimenopause tips",
    "perimenopause anxiety", "perimenopause workout", "perimenopause weight gain", "perimenopause sleep", "hormone balance", "hormone health women", "cycle syncing", "cycle syncing workout",
    "period tips", "period cramps", "pcos journey", "pcos tips", "endometriosis", "endo warrior", "fertility journey", "ttc journey",
    "trying to conceive", "ivf journey", "infertility journey", "egg freezing", "womens hormones", "thyroid women", "gut health women", "strength training women",
    "lifting for women", "women lifting", "heavy lifting women", "gym girl", "gym routine women", "women over 40 fitness", "women over 50 fitness", "women over 60 fitness",
    "fitness over 50", "fit after 40", "aging gracefully", "midlife women", "midlife health", "midlife fitness", "midlife reset", "empty nester",
    "grandma fitness", "senior fitness women", "walking workout", "walking for weight loss", "12 3 30 workout", "hot girl walk", "walking routine", "home workout women",
    "home workout no equipment", "apartment workout", "quiet workout", "short workout", "10 minute workout", "15 minute workout", "resistance band workout", "dumbbell workout women",
    "kettlebell women", "barre workout", "barre at home", "dance workout", "zumba", "hiit women", "cardio women", "running women",
    "running for beginners", "couch to 5k", "marathon training women", "hiking women", "cycling women", "swimming women", "sciatica", "back pain relief",
    "lower back pain", "hip pain", "hip flexor stretch", "tight hips", "posture tips", "neck pain relief", "desk stretches", "mobility flow",
    "flexibility routine", "splits progress", "stretch routine", "foam rolling", "recovery routine", "sleep tips", "sleep routine", "sleep hygiene",
    "magnesium", "supplements women", "vitamins women", "protein women", "high protein meals", "healthy meal prep", "meal prep mom", "easy dinners mom",
    "healthy recipes mom", "anti inflammatory diet", "intermittent fasting women", "fasting women", "gut reset", "sex education", "sex tips women", "female pleasure",
    "intimacy tips", "libido boost", "vaginal health", "vaginal dryness", "pelvic pain", "painful sex", "dyspareunia", "vaginismus",
    "pelvic organ prolapse", "prolapse", "hysterectomy recovery", "hysterectomy", "endometriosis surgery", "surgery recovery women", "bladder prolapse", "pessary",
    "urogynecologist", "womens health physio", "physical therapist women", "doula", "midwife", "lactation consultant", "baby sleep", "sleep training",
    "toddler tantrums", "gentle parenting", "mom guilt", "mom anxiety", "mom rage", "mom mental health", "mom friends", "mom community",
    "mom podcast", "working mom life", "work from home mom", "mompreneur", "boss mom", "mom business", "small business mom", "nurse mom",
    "teacher mom", "military wife", "military spouse", "wife life", "marriage tips", "newlywed", "couple goals", "date night",
    "relationship advice women", "dating over 40", "single mom", "single mom life", "divorce recovery", "co parenting", "blended family", "stepmom",
    "adoption journey", "foster mom", "homeschool mom", "homeschool routine", "cleaning motivation", "clean with me", "reset with me", "declutter",
    "organizing", "home reset", "slow living", "cottagecore mom", "faith mom", "christian mom", "christian woman", "bible study women",
    "prayer routine", "gratitude", "journaling", "manifestation", "vision board", "goal setting women", "productivity women", "habit tracker",
    "planner", "new year goals", "2027 goals", "winter arc", "new year new me", "fitness motivation women", "gym motivation", "accountability",
    "progress pics", "transformation tuesday", "before and after", "body positivity", "body neutrality", "plus size fitness", "plus size mom", "curvy fitness",
    "midsize", "petite fitness", "tall girl", "skin care routine", "skincare over 40", "anti aging", "hair care", "makeup over 40",
    "mom style", "outfit mom", "amazon finds mom", "amazon must haves", "tiktok shop mom", "tiktok made me buy it", "favorites", "what i eat in a day",
    "what i eat in a day mom", "grocery haul", "target haul", "costco haul", "vlogmas", "vlogmas mom", "christmas mom", "holiday prep",
    "gift ideas mom", "stocking stuffers",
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


# --- 28 Dec: queries that target bios with a contact email (account search returns the bio, so no extra request) ---
_NICHES = ["postpartum", "pelvic floor", "menopause", "perimenopause", "mom of 2", "mom of 3", "new mom",
           "pilates", "women over 40", "fit mom", "wellness", "diastasis recti", "c section mom", "midlife women"]
_EMAIL_WORDS = ["collab", "business inquiries", "email me", "for collabs", "partnerships", "inquiries"]
EMAIL_USER_QUERIES = [f"{n} {w}" for n in _NICHES for w in _EMAIL_WORDS]
USER_QUERIES = list(dict.fromkeys(EMAIL_USER_QUERIES + USER_QUERIES))   # email queries first
USER_QUERY_PAGES = 4        # pages per account query (20 accounts per page)
API_RESERVE = 20_000        # stop searching when the RapidAPI plan has fewer requests left than this


# --- 28 Dec (Yulia): priority = professionals / niche experts; go DEEP into results, not only top accounts ---
PRIORITY_USER_QUERIES = [
    "nurse", "registered nurse", "nurse mom", "labor and delivery nurse", "postpartum nurse", "nurse practitioner",
    "pelvic floor expert", "pelvic floor PT", "pelvic floor physical therapist", "pelvic floor physio", "pelvic health",
    "core expert", "core coach", "postpartum trainer", "postpartum coach", "postpartum fitness", "postpartum",
    "women's physio", "womens physio", "women's health physio", "women's health", "womens health coach",
    "somatic yoga", "somatic movement", "strength training women", "strength coach women", "fitness coach", "women's fitness coach",
    "fitness", "movement coach", "pilates instructor", "movement coach pilates", "pilates coach",
    "pregnancy fitness", "prenatal fitness", "prenatal coach", "pregnancy workout",
    "sexual health", "sexual wellness", "sex educator", "intimacy", "intimacy coach", "leaks", "bladder leaks", "incontinence",
]
PRIORITY_PAGES = 200          # pages (20 accounts each) per priority query
USER_QUERIES = list(dict.fromkeys(PRIORITY_USER_QUERIES + USER_QUERIES))   # priority first

QUEUE_TARGET = 170          # keepfull: keep this many ready emails in the queue (140 + buffer for pre-send removals)
KEEPFULL_RUNS_PER_DAY = 4   # cron-job.org starts keepfull every 6 h
DECLINES_LIVE = True        # 14:00 run handles clear declines (Yulia approved 28 Dec)


# --- 29 Dec (Yulia, option B): new niches: wellness, moms, fitness 40+, menopause, birth workers. Searched right after the priority list ---
NEW_NICHE_HASHTAGS = [
    "wellnesscoach", "holisticwellness", "guthealthwomen", "selfcareroutine", "healthyhabits", "cleangirl",
    "momof4", "mamaofboys", "workingmom", "momoftoddlers", "homeschoolmom", "stayathomemom",
    "fit40", "40plusfitness", "agelessfitness", "gentlestrength", "walkingforweightloss", "over50wellness",
    "hotflashes", "menopausecoach", "hormonebalance", "hrt", "menopausemom", "perimenopausecoach",
    "doula", "midwife", "lactationconsultant", "birthcoach", "yogateacher", "barreinstructor",
]
HASHTAGS = list(dict.fromkeys(NEW_NICHE_HASHTAGS + HASHTAGS))

NEW_NICHE_USER_QUERIES = [
    "wellness coach", "holistic wellness", "gut health women", "self care routine", "healthy habits mom", "clean girl",
    "mom of 4", "mama of boys", "working mom", "mom of toddlers", "homeschool mom", "stay at home mom wellness",
    "fit over 40", "40 plus fitness", "ageless fitness", "gentle strength", "walking for weight loss", "50+ wellness",
    "hot flashes", "menopause coach", "hormone balance women", "HRT", "menopause mom", "perimenopause coach",
    "doula", "midwife", "lactation consultant", "birth coach", "yoga teacher women", "barre instructor",
]
# after the priority list, before the older queries
USER_QUERIES = list(dict.fromkeys(PRIORITY_USER_QUERIES + NEW_NICHE_USER_QUERIES + USER_QUERIES))


# --- 29 Dec (Yulia, "A + B"): her priority tags + professionals; adjacent tags (A). Tags mined from creators who answered (B) come from the 'mined_tags' flag ---
YULIA_PRIORITY_HASHTAGS = [
    "pelvicfloor", "pelvicfloorpt", "pelvicfloortrainer", "pelvicfloorcoach", "pelvicflooreducation", "pelvicfloorphysio",
    "pelvicfloorexercises", "pelvichealth", "nursesoftiktok", "nurselife", "nursemom", "strengthtraining", "strengthtrainer",
    "womenstrengthtraining", "postpartumtrainer", "postpartumfitness", "somaticyoga", "somaticmovement",
    "womenssexualhealth", "sexualhealtheducation", "sexualwellness",
]
ADJACENT_HASHTAGS = [
    "diastasisrecti", "diastasisrectirecovery", "postpartumrecovery", "postpartumbody", "postpartumworkout", "csectionrecovery",
    "kegels", "kegelexercises", "bladderleaks", "stressincontinence", "prolapse", "hypopressives", "deepcorework", "corecoach",
    "breathworkwomen", "diaphragmaticbreathing", "hipmobilitywomen", "pilatesforwomen", "pilatesmom", "wallpilates",
    "lowimpactworkout", "menopausefitness", "perimenopausefitness", "womenshealthcoach", "womenshealtheducation", "vaginalhealth",
    "painfulintercourse", "sextherapy", "pelvicpain", "endometriosisawareness", "pregnancyworkout", "prenatalfitness",
    "doulalife", "midwifelife", "womenshealthphysio", "physicaltherapist", "dpt", "personaltrainerwomen",
]
HASHTAGS = list(dict.fromkeys(YULIA_PRIORITY_HASHTAGS + HASHTAGS + ADJACENT_HASHTAGS))
PRIORITY_USER_QUERIES = list(dict.fromkeys(PRIORITY_USER_QUERIES + [
    "pelvic floor", "pelvic floor trainer", "pelvic floor coach", "pelvic floor education", "pelvic floor educator",
    "women's sexual health", "womens sexual health", "strength training", "strength trainer", "physical therapist", "DPT",
]))
USER_QUERIES = list(dict.fromkeys(PRIORITY_USER_QUERIES + USER_QUERIES))

YULIA_FIRST_QUERIES = ["pelvic floor", "pelvic floor trainer", "pelvic floor coach", "pelvic floor education", "pelvic floor educator",
                       "pelvic floor PT", "pelvic floor physical therapist", "pelvic floor expert", "pelvic floor physio", "pelvic health",
                       "nurse", "strength training", "strength trainer", "postpartum trainer", "somatic yoga", "women's sexual health", "womens sexual health"]
QUERY_PARALLEL = 3          # account-search queries running side by side (plan has ~1.1M requests, a run used only ~3K of its ~14K share)

# --- 29 Dec (Yulia): generic lifestyle searches (skin care routine, organizing, haul...) are NOT about Quiver -> video search keeps only on-topic phrases ---
import re as _re_cfg
ON_TOPIC_RE = _re_cfg.compile(r"pelvi|postpartum|post partum|diastasis|kegel|bladder|incontinen|leak|prolapse|c section|csection|birth|pregnan|trimester|prenatal|labor|menopaus|hot flash|hormone|libido|intimacy|sex|core|pilates|somatic|women'?s health|womens health|women health|gynecolog|ob gyn|obgyn|nurse|mummy|ab separation|hip mobility|glute|low impact|strength|fourth trimester|4th trimester|newborn|breastfe|pumping|vbac|mom bod|mom pooch|mom tummy|tummy|physio|physical therapy|vaginal|vaginism|endometriosis|pcos|thyroid|cycle", _re_cfg.I)
_before = len(VIDEO_QUERIES)
VIDEO_QUERIES = [q for q in VIDEO_QUERIES if ON_TOPIC_RE.search(q)]
print(f"config: VIDEO_QUERIES {_before} -> {len(VIDEO_QUERIES)} on-topic") if __import__('os').environ.get('SHOW_CFG') else None

# --- 29 Dec (Yulia, approved): off-topic tags removed, broad mom tags go LAST ---
_OFFTOPIC_TAGS = set(NEW_NICHE_HASHTAGS) | {"selfconfidence", "deskjob", "sedentarylifestyle", "longevity"}
_BROAD_MOM_TAGS = ["momlife", "momof2", "momof3", "momsoftiktok", "sahmlife", "girlmom", "boymom", "runningmom", "crossfitmom", "ftm", "newmom", "momover40"]
_core = [t for t in HASHTAGS if t not in _OFFTOPIC_TAGS and t not in _BROAD_MOM_TAGS]
HASHTAGS = list(dict.fromkeys(_core + [t for t in _BROAD_MOM_TAGS if t in HASHTAGS]))

# --- 30 Dec: Yulia widened the niche: nurses in general, yoga, pilates, women's (sexual) health, tips for women 30-60 ---
_Y2 = ["nurse", "nursetok", "registerednurse", "nursepractitioner", "nursesoftiktok",
       "yoga", "yogaforwomen", "yogaover40", "yogaflow", "pilates", "pilatesforwomen", "pilatesover40", "reformerpilates",
       "womenshealth", "womenshealthtips", "womenshealthmatters", "womenwellness",
       "womenover30", "women30plus", "womenover40", "womenover50", "womenover60", "over50women", "over60women",
       "lifehacksforwomen", "healthyaging", "agingwell", "over50lifestyle"]
for _t in _Y2:
    if _t not in HASHTAGS:
        HASHTAGS.append(_t)
    if _t not in YULIA_PRIORITY_HASHTAGS:
        YULIA_PRIORITY_HASHTAGS.append(_t)


# --- 1 Jan 2027: Yulia approved: (a) 4 new tag groups, (b) drop ~23 off-niche tags with zero yield. Her own tags stay. ---
_NEW_PF = ["pelvicfloorrelease", "pelvicfloorrehab", "pelvicfloorproblems", "pelvicfloormuscles", "pelvicfloorworkout",
           "pelvicfloorphysicaltherapy", "weakpelvicfloor", "tightpelvicfloor", "hypertonicpelvicfloor",
           "postpartumpelvicfloor", "pelvicfloorpregnancy"]
_NEW_SYMPTOMS = ["peeingwhenlaughing", "leakingwhenjumping", "bladderhealth", "intimatewellness", "painfulperiods", "pelvicpressure"]
_NEW_DEVICES = ["perifit", "elvie", "kegelapp", "kegeltrainer", "kegelweights", "yonieggs"]
_NEW_STAGES = ["pregnancyjourney", "trimester", "secondtimemom", "thirdtrimester", "birthrecovery", "momtok"]
NEW_TAGS_JAN = _NEW_PF + _NEW_SYMPTOMS + _NEW_DEVICES + _NEW_STAGES
DROP_TAGS_JAN = {"libido", "lowlibido", "femalelibido", "womenslibido", "sexdrive", "libidoboost", "femalepleasure", "intimacy",
                 "deskjob", "longevity", "selfconfidence", "sedentarylifestyle", "mobility", "homeworkout", "momof3", "momover40",
                 "postpartumweightloss", "over40women", "midlifewomen", "fitover40", "strengthtrainingover40", "wallpilates",
                 "postpartumjourney"}
_hers_now = set(YULIA_PRIORITY_HASHTAGS)
HASHTAGS = [t for t in HASHTAGS if t not in DROP_TAGS_JAN or t in _hers_now]
for _t in reversed(NEW_TAGS_JAN):
    if _t not in HASHTAGS:
        HASHTAGS.insert(0, _t)
    if _t not in YULIA_PRIORITY_HASHTAGS:
        YULIA_PRIORITY_HASHTAGS.insert(0, _t)
HASHTAGS = list(dict.fromkeys(HASHTAGS))

COMMENT_QUERIES = ["pelvic floor exercises", "pelvic floor weak", "kegel exercises women", "postpartum pelvic floor", "peeing when i sneeze",
                   "pelvic floor after birth", "pelvic floor physical therapy", "bladder leaks women", "prolapse exercises",
                   "pelvic floor menopause", "pregnancy pelvic floor", "core and pelvic floor", "hypertonic pelvic floor", "perifit", "elvie kegel"]
