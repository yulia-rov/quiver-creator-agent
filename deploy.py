"""Deploy by Google Sheet: Claude writes new code into the tab 'Agent deploy' of the CRM sheet, this script
(run by .github/workflows/deploy.yml every 15 minutes) checks it and commits it to the repo.
Layout of the tab: B1 = version (set LAST by Claude), B2 = applied version (set by this script), B3 = status.
Row 4 = header; from row 5: A file, B part, C parts, D sha256 of the whole file, E content (every chunk starts with '~').
Only plain *.py files in the repo root and requirements.txt may be changed. Nothing is applied unless the checks pass."""
import os, re, sys, json, time, hashlib, datetime, subprocess, traceback

SHEET_ID = os.environ.get("CRM_SHEET_ID", "1bl2mYzrt79GgzxzFsd4l4AyDdWYaH9c9iiWAS369-XU")
TAB = "Agent deploy"
ALLOWED = re.compile(r"^(?:[a-z_0-9]+\.py|requirements\.txt)$")


def sheet_tab():
    import gspread
    from google.oauth2.service_account import Credentials
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    creds = Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    sh = gspread.authorize(creds).open_by_key(SHEET_ID)
    try:
        return sh.worksheet(TAB)
    except gspread.WorksheetNotFound:
        return None


def run(*cmd, check=True):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(cmd)} failed: {(r.stdout + r.stderr)[-1500:]}")
    return r


def collect(vals):
    files = {}
    for row in vals[4:]:
        row = row + [""] * (5 - len(row))
        name, part, parts, sha, content = row[:5]
        if not name:
            continue
        files.setdefault(name, {"parts": int(parts), "sha": sha, "chunks": {}})
        files[name]["chunks"][int(part)] = content[1:] if content.startswith("~") else content
    out = {}
    for name, f in files.items():
        if not ALLOWED.match(name):
            raise RuntimeError(f"file not allowed: {name}")
        if sorted(f["chunks"]) != list(range(1, f["parts"] + 1)):
            raise RuntimeError(f"{name}: missing parts ({sorted(f['chunks'])} of {f['parts']})")
        text = "".join(f["chunks"][i] for i in range(1, f["parts"] + 1))
        if hashlib.sha256(text.encode("utf-8")).hexdigest() != f["sha"]:
            raise RuntimeError(f"{name}: checksum mismatch")
        out[name] = text
    if not out:
        raise RuntimeError("no files in the deploy tab")
    return out


def alert(subject, body):
    try:
        import gmail
        gmail.send_report("Quiver deploy: " + subject, body)
    except Exception:
        traceback.print_exc()


def main():
    ws = sheet_tab()
    if ws is None:
        print("no deploy tab"); return
    vals = ws.get_all_values()
    cell = lambda r, c: (vals[r][c] if len(vals) > r and len(vals[r]) > c else "")
    version, applied = cell(0, 1).strip(), cell(1, 1).strip()
    if not version or version == applied:
        print("nothing to deploy"); return
    now = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    try:
        files = collect(vals)
        old = {n: (open(n, encoding="utf-8").read() if os.path.exists(n) else None) for n in files}
        changed = [n for n in files if files[n] != old[n]]
        for n in changed:
            with open(n, "w", encoding="utf-8", newline="") as fh:
                fh.write(files[n])
        if changed:
            run(sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt")
            for n in changed:
                if n.endswith(".py"):
                    run(sys.executable, "-m", "py_compile", n)
            run(sys.executable, "-c", "import config, crm, gmail, writer, filters, tiktok, main")
            run("git", "config", "user.name", "quiver-deploy")
            run("git", "config", "user.email", "deploy@users.noreply.github.com")
            run("git", "add", *changed)
            run("git", "commit", "-m", f"deploy: {version} ({', '.join(changed)})")
            run("git", "pull", "--rebase", "-q")
            run("git", "push", "-q")
            sha = run("git", "rev-parse", "--short", "HEAD").stdout.strip()
            status = f"OK {now}: {', '.join(changed)} -> {sha}"
        else:
            status = f"OK {now}: already identical, nothing to commit"
    except Exception as e:
        traceback.print_exc()
        status = f"FAILED {now}: {str(e)[-300:]}"
        alert("не применилось", f"Версия {version}\n{status}\nКод в репозитории не изменён.")
    ws.update("B2:B3", [[version], [status]])
    print(status)
    if status.startswith("FAILED"):
        sys.exit(1)


def run_outbox():
    try:
        import outbox
        outbox.run()
    except Exception:
        traceback.print_exc()
    try:
        import screen
        screen.run()
    except Exception:
        traceback.print_exc()


if __name__ == "__main__":
    try:
        main()
    finally:
        run_outbox()
