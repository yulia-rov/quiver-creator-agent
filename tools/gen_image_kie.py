#!/usr/bin/env python3
"""gen_image_kie - generate or edit an image via kie.ai (Nano Banana family).

No text is baked into the picture; captions are composited later.
Env: KIE_API_KEY (entered by the owner, never printed or logged).
Models: google/nano-banana (text->image), google/nano-banana-edit (needs public --ref URLs).
"""

import argparse
import json
import os
import sys
import time
import urllib.request

BASE = "https://api.kie.ai"


def emit(d):
    print(json.dumps(d, ensure_ascii=False))
    sys.exit(0)


def fail(msg, code="error", exit_code=1, **kw):
    print(json.dumps({"error": msg, "code": code, **kw}), file=sys.stderr)
    sys.exit(exit_code)


def call(method, path, key, body=None):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--prompt", required=True)
    p.add_argument("--out")
    p.add_argument("--ref", action="append", default=[])
    p.add_argument("--aspect", default="9:16")
    p.add_argument("--format", default="png")
    p.add_argument("--timeout", type=int, default=240)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()

    model = "google/nano-banana-edit" if a.ref else "google/nano-banana"
    inp = {"prompt": a.prompt, "output_format": a.format, "aspect_ratio": a.aspect}
    if a.ref:
        inp["image_urls"] = a.ref
    body = {"model": model, "input": inp}

    if a.dry_run:
        emit({"dry_run": True, "model": model, "request": body})

    key = (os.environ.get("KIE_API_KEY") or "").strip()
    if not key:
        fail("KIE_API_KEY is not set.", code="missing_key", exit_code=2)
    if not a.out:
        fail("--out is required.", code="bad_usage", exit_code=2)

    r = call("POST", "/api/v1/jobs/createTask", key, body)
    if r.get("code") != 200:
        fail(f"createTask failed: {r.get('msg')}", code="create_failed", api_code=r.get("code"))
    task = r["data"]["taskId"]
    print("task", task, file=sys.stderr)

    t0, wait = time.time(), 3
    while time.time() - t0 < a.timeout:
        time.sleep(wait)
        wait = min(wait + 1, 8)
        s = call("GET", f"/api/v1/jobs/recordInfo?taskId={task}", key)
        d = s.get("data") or {}
        st = d.get("state")
        if st == "success":
            urls = json.loads(d["resultJson"])["resultUrls"]
            os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
            urllib.request.urlretrieve(urls[0], a.out)
            emit({"out": a.out, "task": task, "credits": d.get("creditsConsumed")})
        if st == "fail":
            fail(f"generation failed: {d.get('failMsg')}", code="gen_failed", fail_code=d.get("failCode"))
    fail("timed out waiting for the task", code="timeout", task=task)


if __name__ == "__main__":
    main()
