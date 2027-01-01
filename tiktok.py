"""TikTok data via Tokapi (RapidAPI). Endpoint paths are verified on the first test run;
if the provider changes, only this file changes."""
import os, re, time, statistics, requests
import config as C

HOST = os.environ.get("TOKAPI_HOST", "tokapi-mobile-version.p.rapidapi.com")
KEY = os.environ["RAPIDAPI_KEY"]
H = {"x-rapidapi-key": KEY, "x-rapidapi-host": HOST}
# Paths are overridable via env so we can fix them without code changes after the test.
P_HASHTAG = os.environ.get("TOKAPI_P_HASHTAG", "/v1/search/hashtag")        # ?keyword=
P_TAG_POSTS = os.environ.get("TOKAPI_P_TAG_POSTS", "/v1/hashtag/posts/{id}")
P_USER = os.environ.get("TOKAPI_P_USER", "/v1/user/{u}")            # u = uid (tested 17 Dec)
P_USERNAME = "/v1/user/username/{u}"                                   # handle -> uid only
P_USER_POSTS = os.environ.get("TOKAPI_P_USER_POSTS", "/v1/post/user/{id}/posts")
P_SEARCH_POSTS = os.environ.get("TOKAPI_P_SEARCH_POSTS", "/v1/search/post")  # ?keyword=

EMAIL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,}")  # must start with a letter/digit (no stray "-" from the bio)
CALLS = 0
DEADLINE = 0  # unix time; find stops after it
REMAINING = None  # requests left in the RapidAPI plan (from response headers)
import threading
_LOCK = threading.Lock()


def _get(path, **params):
    global CALLS, REMAINING
    if DEADLINE and time.time() > DEADLINE:
        raise RuntimeError("search deadline reached - sending what was found")
    if REMAINING is not None and REMAINING < getattr(C, "API_RESERVE", 0):
        raise RuntimeError(f"RapidAPI plan nearly used up ({REMAINING} requests left) - stopping search")
    for attempt in range(3):
        with _LOCK:
            CALLS += 1
        t0 = time.time()
        try:
            r = requests.get(f"https://{HOST}{path}", headers=H, params=params, timeout=20)
        except requests.RequestException as e:
            print(f"  API {path} error {e.__class__.__name__}", flush=True); continue
        try:
            _rem = r.headers.get("x-ratelimit-requests-remaining")
            if _rem is not None:
                REMAINING = int(_rem)
        except Exception:
            pass
        print(f"  API {path.split('/')[2]} {r.status_code} {time.time()-t0:.1f}s calls={CALLS}", flush=True)
        if r.status_code == 429:
            _t = r.text.lower()
            if "monthly" in _t and "per second" not in _t and "rate" not in _t:
                raise RuntimeError("Tokapi monthly quota exceeded - upgrade plan")
            time.sleep(3 * (attempt + 1)); continue
        if r.status_code in (401, 403):
            raise RuntimeError(f"Tokapi auth/plan error {r.status_code}: {r.text[:200]}")
        if r.status_code >= 500 and attempt < 2:
            time.sleep(2 * (attempt + 1)); continue
        r.raise_for_status()
        return r.json()
    return {}


def _authors_from_posts(data):
    out = {}
    for p in data.get("aweme_list") or data.get("data", {}).get("videos", []) or []:
        a = p.get("author") or {}
        u = a.get("unique_id") or a.get("uniqueId")
        if u:
            out[u.lower()] = a
    return out


def authors_for_hashtag(tag, pages=3):
    """Return {handle: author_stub} for recent posts in a hashtag."""
    found = {}
    h = _get(P_HASHTAG, keyword=tag, count=1)
    cid = None
    for c in h.get("challenge_list", []) or []:
        info = c.get("challenge_info") or c
        if (info.get("cha_name") or "").lower() == tag.lower():
            cid = info.get("cid"); break
    cursor = 0
    for _ in range(pages):
        if cid:
            d = _get(P_TAG_POSTS.format(id=cid), count=30, offset=cursor)
        else:
            d = _get(P_SEARCH_POSTS, keyword=tag, count=30, offset=cursor)
        found.update(_authors_from_posts(d))
        if not d.get("has_more"):
            break
        cursor = d.get("cursor", cursor + 30)
    return found


def uid_for(handle):
    return _get(P_USERNAME.format(u=handle)).get("uid")


_LINK_CACHE = {}
_JUNK_MAIL = re.compile(r"(\.(png|jpe?g|gif|webp|svg|css|js)$)|sentry|wixpress|example\.|@2x|noreply|no-reply|linktr\.ee|beacons\.ai|domain\.com|yourname|email@|name@|user@", re.I)

def emails_from_link(url):
    """Email from the creator's link-in-bio page (Linktree, Beacons, Stan, Carrd...). Read-only GET; only plain text is parsed, nothing is executed."""
    import urllib.parse, ipaddress, socket, html as _html
    if not url or url in _LINK_CACHE:
        return _LINK_CACHE.get(url)
    _LINK_CACHE[url] = None
    try:
        p = urllib.parse.urlparse(url)
        if p.scheme not in ("http", "https") or not p.hostname or "." not in p.hostname:
            return None
        try:
            if any(ipaddress.ip_address(a[4][0]).is_private for a in socket.getaddrinfo(p.hostname, None)):
                return None
        except Exception:
            return None
        r = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0 (compatible; QuiverBot/1.0)"}, stream=True)
        raw = b""
        for chunk in r.iter_content(65536):
            raw += chunk
            if len(raw) > 400_000:
                break
        txt = _html.unescape(raw.decode("utf-8", "ignore"))
        txt = urllib.parse.unquote(txt)
        cand = re.findall(r"mailto:\s*([^\"'<>?\s]+)", txt, re.I) + EMAIL_RE.findall(txt)
        for c in cand:
            c = c.strip(".,;:)").lower()
            host = ".".join(p.hostname.lower().split(".")[-2:])
            if EMAIL_RE.fullmatch(c) and not _JUNK_MAIL.search(c) and c.split("@")[1] != host and not c.split("@")[1].endswith("." + host):
                _LINK_CACHE[url] = c
                return c
    except Exception:
        return None
    return None


def profile(handle, uid=None):
    uid = uid or uid_for(handle)
    d = _get(P_USER.format(u=uid), region="US")
    u = d.get("user") or d.get("data", {}).get("user") or {}
    bio = u.get("signature") or ""
    emails = EMAIL_RE.findall(bio) or ([u["bio_email"]] if u.get("bio_email") else [])
    link_mail = None
    if not emails and u.get("bio_url"):
        link_mail = emails_from_link(u.get("bio_url"))
        if link_mail:
            emails = [link_mail]
    return {
        "handle": handle,
        "uid": u.get("uid") or u.get("id") or uid,
        "sec_uid": u.get("sec_uid") or u.get("secUid"),
        "name": u.get("nickname") or handle,
        "followers": u.get("follower_count") or u.get("followerCount") or 0,
        "region": u.get("region") or "",
        "language": u.get("language") or "",
        "bio": bio,
        "email": emails[0].strip(".").lower() if emails else None,
        "verified": bool(u.get("verification_type")),
        "bio_url": u.get("bio_url") or "",
        "email_from_link": bool(link_mail),
    }


def recent_videos(uid, count=30, pages=4):
    vids, cursor, now = [], 0, time.time()
    for _ in range(pages):
        d = _get(P_USER_POSTS.format(id=uid), count=count, offset=cursor, max_cursor=cursor,
                 region="US", with_pinned_posts=1)
        for p in d.get("aweme_list") or []:
            st = p.get("statistics") or {}
            vids.append({
                "id": p.get("aweme_id"),
                "desc": p.get("desc") or "",
                "views": st.get("play_count") or 0,
                "pinned": bool(p.get("is_top")),
                "age_days": (now - (p.get("create_time") or now)) / 86400,
                "url": p.get("share_url") or "",
            })
        old_enough = [v for v in vids if not v["pinned"]]
        nxt = d.get("max_cursor") or d.get("cursor")
        if len(old_enough) >= max(C.MEDIAN_VIDEOS, getattr(C, "SCREEN_VIDEOS", 10)) or not d.get("has_more") or not nxt or nxt == cursor:
            break
        cursor = nxt
    seen, out = set(), []
    for v in vids:
        if v["id"] not in seen:
            seen.add(v["id"]); out.append(v)
    return out


def median_views(vids, n=None):
    """Median of the last n unpinned videos, newest first. n=5 for pricing (Nadia section 4), 10 for screening (section 1)."""
    n = n or C.MEDIAN_VIDEOS
    pool = [v["views"] for v in vids if not v["pinned"]]
    pool = pool[:n]
    if len(pool) < n:
        return None
    return statistics.median(pool)


def screen_median(vids):
    """Screening median: last 10 unpinned videos (Nadia section 1); falls back to the 5-video median if fewer than 10 exist."""
    m = median_views(vids, getattr(C, "SCREEN_VIDEOS", 10))
    return m if m is not None else median_views(vids)


P_SEARCH_USER = "/v1/search/user"


def search_users(keyword, offset=0):
    """One request -> ~10-20 accounts WITH followers + bio (no per-profile request needed)."""
    d = _get(P_SEARCH_USER, keyword=keyword, count=20, offset=offset, region="US")
    out = []
    for it in d.get("user_list") or []:
        u = it.get("user_info") or it.get("user") or it
        h = (u.get("unique_id") or "").lower()
        if not h:
            continue
        bio = u.get("signature") or ""
        emails = EMAIL_RE.findall(bio)
        out.append({"handle": h, "uid": u.get("uid"), "name": u.get("nickname") or h,
                    "followers": u.get("follower_count") or 0, "region": u.get("region") or "",
                    "bio": bio, "email": emails[0].strip(".").lower() if emails else None})
    return out, bool(d.get("has_more")), d.get("cursor", offset + 20)


def followings(uid, offset=0, count=30):
    """Accounts that a creator follows (niche creators follow other niche creators). 1 request -> up to 30 stubs WITH followers + bio."""
    d = _get(f"/v1/user/{uid}/followings", count=count, offset=offset)
    out = []
    for it in d.get("followings") or []:
        u = it.get("user") or it
        h = (u.get("unique_id") or "").lower()
        if not h:
            continue
        bio = u.get("signature") or ""
        em = EMAIL_RE.findall(bio)
        out.append({"handle": h, "uid": u.get("uid"), "name": u.get("nickname") or h,
                    "followers": u.get("follower_count") or 0, "region": u.get("region") or "",
                    "bio": bio, "email": em[0].strip(".").lower() if em else None})
    return out, bool(d.get("has_more"))


def search_videos(keyword, offset=0):
    """Authors of videos matching a keyword (TikTok video search) -> list of profile stubs."""
    d = _get(P_SEARCH_POSTS, keyword=keyword, count=30, offset=offset, region="US")
    items = d.get("aweme_list") or d.get("search_item_list") or d.get("data") or []
    out, seen = [], set()
    for it in items:
        post = it.get("aweme_info") or it
        a = post.get("author") or {}
        h = (a.get("unique_id") or "").lower()
        if not h or h in seen:
            continue
        seen.add(h)
        bio = a.get("signature") or ""
        em = EMAIL_RE.findall(bio)
        out.append({"handle": h, "uid": a.get("uid"), "name": a.get("nickname") or h,
                    "followers": a.get("follower_count") or 0, "region": a.get("region") or "",
                    "bio": bio, "email": em[0].strip(".").lower() if em else None})
    return out



def search_video_ids(keyword, offset=0):
    """Video ids matching a keyword (for the commenter search). 1 request -> up to 30 ids."""
    d = _get(P_SEARCH_POSTS, keyword=keyword, count=30, offset=offset, region="US")
    items = d.get("aweme_list") or d.get("search_item_list") or d.get("data") or []
    out = []
    for it in items:
        post = it.get("aweme_info") or it
        if post.get("aweme_id"):
            out.append(str(post["aweme_id"]))
    return out


def commenters(video_id, cursor=0, count=30):
    """People who commented under a niche video: warm audience, often creators themselves. 1 request -> up to ~20-30 profile stubs."""
    d = _get(f"/v1/post/{video_id}/comments", count=count, cursor=cursor, offset=cursor)
    out, seen = [], set()
    for c in d.get("comments") or []:
        u = c.get("user") or {}
        h = (u.get("unique_id") or "").lower()
        if not h or h in seen:
            continue
        seen.add(h)
        bio = u.get("signature") or ""
        em = EMAIL_RE.findall(bio)
        out.append({"handle": h, "uid": u.get("uid"), "name": u.get("nickname") or h,
                    "followers": u.get("follower_count") or 0, "region": u.get("region") or "",
                    "bio": bio, "email": em[0].strip(".").lower() if em else None})
    return out, bool(d.get("has_more")), d.get("cursor", cursor + count)


def _install_send_precheck():
    """Right before sending, re-measure each queued creator's median live and drop anyone below the floor
    (queue/CRM medians can be stale or inflated: 21 Dec 2026, Chloe 13.8K -> 1.0K, Tausala 6.6K -> 1.5K)."""
    import crm
    orig = crm.queued_today
    if getattr(orig, "_prechecked", False):
        return

    def checked():
        from concurrent.futures import ThreadPoolExecutor
        rows = list(orig())
        def live_of(item):
            n, r = item
            try:
                h = str(r[1]).lstrip("@")
                return screen_median(recent_videos(profile(h)["uid"])), None
            except Exception as e:
                return None, e
        with ThreadPoolExecutor(8) as ex:
            res = list(ex.map(live_of, rows))
        out = []
        for (n, r), (live, err) in zip(rows, res):
            h = str(r[1]).lstrip("@")
            if err is not None:
                print("  precheck failed, keeping row:", str(err)[:120], flush=True)
            elif live is not None and live < C.MEDIAN_MIN:
                crm.mark_queue(n, "removed")
                print(f"  precheck: @{h} live median {live:.0f} < {C.MEDIAN_MIN}, removed from queue", flush=True)
                continue
            out.append((n, r))
        return out
    checked._prechecked = True
    crm.queued_today = checked


try:
    _install_send_precheck()
except Exception as _e:
    print("send precheck not installed:", _e, flush=True)


def _install_screen10():
    """Screening (filters.full_check) uses the median of the last 10 videos; pricing keeps the last 5 (Nadia rules)."""
    import filters
    orig = filters.full_check
    if getattr(orig, "_screen10", False):
        return

    def full_check(p, med, vids, *a, **k):
        try:
            m10 = median_views(vids, getattr(C, "SCREEN_VIDEOS", 10))
        except Exception:
            m10 = None
        return orig(p, m10 if m10 is not None else med, vids, *a, **k)
    full_check._screen10 = True
    filters.full_check = full_check


try:
    _install_screen10()
except Exception as _e:
    print("screen10 not installed:", _e, flush=True)


def _install_deals_watch():
    """Morning agent run only: at exit check the Deals tab (new Quiver videos / passed deadlines), see outbox.deals_watch."""
    import atexit, sys
    if len(sys.argv) < 2 or sys.argv[1] != "morning":
        return

    def _w():
        try:
            import outbox
            outbox.deals_watch()
        except Exception as e:
            print("deals_watch failed:", e, flush=True)
    atexit.register(_w)


try:
    _install_deals_watch()
except Exception as _e:
    print("deals_watch not installed:", _e, flush=True)
