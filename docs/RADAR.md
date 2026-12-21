# Hook radar

Nightly GitHub Action (`.github/workflows/radar.yml`, 01:00 UTC) runs `tools/radar.py`:
searches TikTok users per niche (claire / mia / linda / general), reads their feeds via Tokapi,
ranks photo carousels by save% and like% (boosted posts excluded), downloads slide 1 of the best ones
and writes `assets/hooks/radar.md` + `radar.json`. The daily scheduled task reads these files.
