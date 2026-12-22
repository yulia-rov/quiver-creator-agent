"""Reply card: for every creator reply that needs Yulia's decision, live TikTok numbers + Nadia ratio + recommended action (in Russian).
Never raises: on any failure returns a short text so the report is still sent."""
import traceback
import tiktok, writer

USD_PER_1000 = 6.0   # US view value, Yulia/Nadia rule (skill quiver-creator-outreach)


def _fmt(n):
    try:
        n = float(n)
    except Exception:
        return "?"
    return f"{n / 1000:.1f}K" if n >= 1000 else f"{n:.0f}"


def build(handle, reply_text, crm_followers=None, crm_median=None, kind=None):
    try:
        return _build(handle, reply_text, crm_followers, crm_median, kind)
    except Exception:
        traceback.print_exc()
        return "карточка не собралась (проверьте TikTok вручную)"


def _build(handle, reply_text, crm_followers, crm_median, kind):
    h = str(handle).lstrip("@")
    foll = med5 = med10 = None
    note = ""
    try:
        p = tiktok.profile(h)
        vids = tiktok.recent_videos(p["uid"])
        foll = p.get("followers")
        med5 = tiktok.median_views(vids, 5)
        med10 = tiktok.median_views(vids, 10)
    except Exception:
        traceback.print_exc()
        note = " (TikTok сейчас не прочитался, цифры из CRM)"
    if foll is None:
        foll = _num(crm_followers)
    if med5 is None:
        med5 = _num(crm_median)
    vf = (med5 / foll) if (med5 and foll) else None
    ask = writer.ask_usd(reply_text)
    # rule check (Nadia): followers 1.5K-60K, median10 >= 2K, v/f 0.7-15
    problems = []
    if foll is not None and not (1500 <= foll <= 60000):
        problems.append("подписчики вне 1.5K–60K")
    m10 = med10 if med10 is not None else med5
    if m10 is not None and m10 < 2000:
        problems.append("медиана 10 видео < 2K")
    if vf is not None and not (0.7 <= vf <= 15):
        problems.append(f"просмотры/подписчики {vf:.2f} вне 0.7–15")
    lines = [f"подписчики {_fmt(foll)}, медиана 5 видео {_fmt(med5)}, медиана 10 видео {_fmt(med10)}, просм/подп {vf:.2f}" if vf else
             f"подписчики {_fmt(foll)}, медиана 5 видео {_fmt(med5)}, медиана 10 видео {_fmt(med10)}"]
    lines[0] += note
    lines.append("правила: " + ("не проходит: " + "; ".join(problems) if problems else "проходит"))
    if med5:
        v100 = med5 / 3 / 1000 * USD_PER_1000
        v30 = v100 * 0.3
        lines.append(f"ценность видео при 100% США ${v100:.0f}, при 30% США ${v30:.0f} (США% по скриншоту зрителей, пока неизвестен)")
    else:
        v100 = v30 = None
    lines.append("её цена за 1 видео: " + (f"≈${ask:.0f}" if ask else "не названа"))
    # recommendation
    if problems:
        rec = "вежливый отказ, она не проходит правила"
    elif kind in ("NO", "AGENCY"):
        rec = "вежливый отказ"
    elif ask is None:
        rec = ("попросить скриншот «Зрители → Страны», затем оффер пакетом: $50 сразу если США ≥30% (иначе $25 сразу) "
               "+ $25 за каждые 25K органических просмотров на 14-й день, максимум $500, Premium бесплатно")
    else:
        ratio100 = v100 / ask if (v100 and ask) else None
        ratio30 = v30 / ask if (v30 and ask) else None
        if ratio30 is not None and ratio30 >= 1:
            rec = f"принять её цену ${ask:.0f} (выгодно даже при 30% США), сначала скриншот США"
        elif ratio100 is not None and ratio100 >= 1:
            rec = (f"её цена ${ask:.0f} окупается только если США высокая: сначала скриншот США; "
                   f"потолок ≈${v30:.0f}–${v100:.0f} в зависимости от США%")
        elif ratio100 is not None and ratio100 >= 0.33:
            rec = (f"её цена ${ask:.0f} выше ценности (≈${v100:.0f} даже при 100% США): предложить пакет "
                   f"$25–50 сразу + $25 за 25K, не её цену")
        else:
            rec = f"её цена ${ask:.0f} намного выше ценности (≈${v100:.0f} при 100% США): вежливый отказ без встречного числа"
        lines.append(f"отношение ценность/цена при 100% США: {ratio100:.2f}" if ratio100 is not None else "")
    lines.append("рекомендация: " + rec)
    return "\n    ".join(x for x in lines if x)


def _num(x):
    try:
        return float(str(x).replace(",", "").replace("K", "000"))
    except Exception:
        return None
