#!/usr/bin/env python3
"""Build the watchfaces install hub.

Clones the public source repos, runs their tests and Zeus builds, extracts the
Balance 2 .zpk package, generates a permanent zpkd1:// QR code for its GitHub
Pages URL, and renders a static install site into _site/.
"""
import datetime
import hashlib
import html
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import qrcode
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "_site"
WORK = ROOT / "_work"

# Classic and latest-firmware device sources for Amazfit Balance 2.
BALANCE2_SOURCES = {9568512, 9568513, 9568515, 9572608, 9572609, 9572611}

COMPONENTS = [
    {
        "slug": "fenix-8",
        "title": "Fenix 8",
        "folder": "fenix-8",
        "repo": "Farmfield/Fenix-8",
        "kind": "Watch face",
        "tagline": "Fenix-style face with editable complications, theme colours and a compact runtime.",
        "preview": "assets/previews/fenix-8.png",
        "pair": None,
    },
    {
        "slug": "infocal-classic",
        "title": "Infocal Classic",
        "folder": "infocal-classic",
        "repo": "Farmfield/Infocal-Classic",
        "kind": "Watch face",
        "tagline": "Editable Infocal Classic with Classic or Neo complications and a choice of Infocal or three-line numerals.",
        "preview": "assets/previews/infocal-classic.png",
        "pair": None,
    },
    {
        "slug": "balance-2-1",
        "title": "Balance 2.1",
        "folder": "balance-2.1",
        "repo": "Farmfield/Balance-2.1",
        "kind": "Watch face",
        "tagline": "Original blue Balance 2.1 face: topographic contours, six-field rim readouts (date, sunrise/sunset, world clock, steps, distance, battery), weather, heart rate and Time or Full AOD.",
        "preview": "assets/previews/balance-2-1.png",
        "pair": None,
    },
    {
        "slug": "balance-x",
        "title": "Balance X",
        "folder": "balance-x",
        "repo": "Farmfield/Balance-X",
        "kind": "Watch face",
        "tagline": "Black Balance face with white Balance 3 digits, rim readouts and a live curved Balance Timer countdown.",
        "preview": "assets/previews/balance-x.png",
        "pair": "Pairs with Balance Timer",
    },
    {
        "slug": "balance-timer",
        "title": "Balance Timer",
        "folder": "balance-timer",
        "repo": "Farmfield/Balance-Timer",
        "kind": "Companion app",
        "tagline": "Repeatable countdown timer that starts, restarts and alerts on its own, and feeds the Timers Arrow watch face.",
        "preview": "assets/previews/balance-timer.png",
        "pair": "Pairs with Timers Arrow",
    },
    {
        "slug": "health-overview",
        "title": "Health Overview",
        "folder": "health-overview",
        "repo": "Farmfield/Health-Overview",
        "kind": "Companion app",
        "tagline": "Health dashboard opened by tapping the heart-rate area on Timers Arrow and Balance X. Shows heart rate, calories, macros, movement, stress, sleep and food history; full food data needs a paired Health Bridge helper.",
        "preview": "assets/previews/health-overview.png",
        "pair": "Opens from compatible watch faces",
    },
    {
        "slug": "timers-arrow",
        "title": "Timers Arrow",
        "folder": "timers-arrow",
        "repo": "Farmfield/Timers-Arrow",
        "kind": "Watch face",
        "tagline": "Contour face with Balance 2 or Balance 3 numerals, sunrise/world clock, weather, steps, distance, battery and heart rate from the watch, plus a live curved countdown from the companion Balance Timer app.",
        "preview": "assets/previews/timers-arrow.png",
        "pair": "Pairs with Balance Timer",
    },
]

SOURCE_REPOS = [
    ("Fenix 8", "Watch face", "Farmfield/Fenix-8"),
    ("Infocal Classic", "Watch face", "Farmfield/Infocal-Classic"),
    ("Balance 2.1", "Watch face", "Farmfield/Balance-2.1"),
    ("Balance X", "Watch face", "Farmfield/Balance-X"),
    ("Balance Timer", "Companion app", "Farmfield/Balance-Timer"),
    ("Health Overview", "Companion app", "Farmfield/Health-Overview"),
    ("Timers Arrow", "Watch face", "Farmfield/Timers-Arrow"),
    ("Infocal Homage", "Archived watch face", "Farmfield/Infocal-Homage"),
]

CARD_BG = (22, 27, 34)


def npm() -> str:
    if os.name == "nt":
        return "npm.cmd"
    return "npm"


def run(cmd, cwd, capture=False):
    print(f"  $ {' '.join(cmd)}", flush=True)
    env = dict(os.environ, CI="true", npm_config_fund="false", npm_config_audit="false")
    result = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
    )
    if result.returncode != 0:
        if capture and result.stdout:
            print(result.stdout[-4000:], flush=True)
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(cmd)} in {cwd}")
    return result.stdout if capture else ""


def clone_repo(component, dest: Path):
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    local_root = os.environ.get("HUB_SOURCE_ROOT")
    if local_root:
        source = Path(local_root) / component["folder"]
        # Clone the local repo's committed HEAD (main branch) so the hub build
        # matches what CI would see from GitHub.
        run(["git", "clone", "--quiet", "--branch", "main", str(source), str(dest)], cwd=dest.parent)
    else:
        url = f"https://github.com/{component['repo']}.git"
        run(["git", "clone", "--quiet", "--depth", "1", "--branch", "main", url, str(dest)], cwd=dest.parent)


def extract_balance2_package(zab_path: Path):
    with zipfile.ZipFile(zab_path) as zab:
        manifest = json.loads(zab.read("manifest.json"))
        entries = [entry["name"] for entry in manifest.get("zpks", [])]
        if not entries:
            raise RuntimeError(f"{zab_path.name}: manifest lists no zpk packages")
        candidates = []
        for name in entries:
            zpk_bytes = zab.read(name)
            with zipfile.ZipFile(io.BytesIO(zpk_bytes)) as zpk:
                device_zip = zpk.read("device.zip")
            with zipfile.ZipFile(io.BytesIO(device_zip)) as device:
                app_json = json.loads(device.read("app.json"))
            sources = {int(p["deviceSource"]) for p in app_json.get("platforms", [])}
            candidates.append((name, zpk_bytes, app_json, sources))
    matching = [c for c in candidates if BALANCE2_SOURCES <= c[3]]
    if not matching:
        found = "; ".join(f"{name}: {sorted(sources)}" for name, _, _, sources in candidates)
        raise RuntimeError(
            f"{zab_path.name}: no package declares all Balance 2 device sources "
            f"{sorted(BALANCE2_SOURCES)} (found {found})"
        )
    name, zpk_bytes, app_json, sources = matching[0]
    return name, zpk_bytes, app_json, sources


def build_component(component):
    slug = component["slug"]
    print(f"== Building {component['title']} ({component['repo']}) ==", flush=True)
    dest = WORK / slug
    clone_repo(component, dest)
    # npm install rather than npm ci: some committed lockfiles lag their package.json.
    run([npm(), "install", "--no-audit", "--no-fund"], cwd=dest)

    run([npm(), "test"], cwd=dest)

    run([npm(), "run", "build"], cwd=dest)
    dist = dest / "dist"
    zabs = sorted(dist.glob("*.zab"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not zabs:
        raise RuntimeError(f"{component['repo']}: no .zab produced in dist/")
    zpk_name, zpk_bytes, app_json, sources = extract_balance2_package(zabs[0])

    (SITE / "packages").mkdir(parents=True, exist_ok=True)
    zpk_path = SITE / "packages" / f"{slug}.zpk"
    zpk_path.write_bytes(zpk_bytes)

    # Permanent QR code for the fixed GitHub Pages package URL.
    repo_full = os.environ.get("GITHUB_REPOSITORY") or "farmfield/watchfaces"
    owner, repo = repo_full.split("/", 1)
    host = (os.environ.get("HUB_PAGES_HOST") or f"{owner.lower()}.github.io/{repo.lower()}").rstrip("/")
    qr_url = f"zpkd1://{host}/packages/{slug}.zpk"
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=4)
    qr.add_data(qr_url)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    qr_img.save(SITE / "packages" / f"{slug}-qr.png", optimize=True)

    # Preview image: flatten transparency onto the card colour and downscale.
    (SITE / "previews").mkdir(parents=True, exist_ok=True)
    with Image.open(ROOT / component["preview"]) as im:
        im = im.convert("RGBA")
        flat = Image.new("RGBA", im.size, CARD_BG + (255,))
        flat.alpha_composite(im)
        rgb = flat.convert("RGB").resize((360, 360), Image.LANCZOS)
        rgb.save(SITE / "previews" / f"{slug}.png", optimize=True)
    preview_rev = hashlib.sha256((SITE / "previews" / f"{slug}.png").read_bytes()).hexdigest()[:8]

    sha = run(["git", "rev-parse", "--short", "HEAD"], cwd=dest, capture=True).strip()
    meta = {
        "slug": slug,
        "title": component["title"],
        "kind": component["kind"],
        "tagline": component["tagline"],
        "pair": component.get("pair"),
        "repo": component["repo"],
        "repoUrl": f"https://github.com/{component['repo']}",
        "appName": app_json["app"]["appName"],
        "appId": app_json["app"]["appId"],
        "version": app_json["app"]["version"]["name"],
        "versionCode": app_json["app"]["version"]["code"],
        "zpkFile": zpk_name,
        "zpkBytes": len(zpk_bytes),
        "zpkSize": f"{len(zpk_bytes) / (1024 * 1024):.2f} MB",
        "sources": sorted(sources),
        "qrUrl": qr_url,
        "commit": sha,
        "previewRev": preview_rev,
        "builtAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }
    print(
        f"  -> {component['title']} v{meta['version']} ({meta['zpkSize']}), "
        f"{len(sources)} device sources, commit {sha}",
        flush=True,
    )
    return meta


CSS = """
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; background: #0d1117; color: #e6edf3; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; line-height: 1.55; }
a { color: #6ad3e0; }
main { max-width: 1080px; margin: 0 auto; padding: 40px 20px 56px; }
header { text-align: center; margin-bottom: 28px; }
h1 { margin: 0 0 8px; font-size: clamp(1.7rem, 4vw, 2.4rem); font-weight: 650; letter-spacing: -0.01em; }
.sub { color: #9aa7b4; max-width: 640px; margin: 0 auto; }
.pill { display: inline-block; margin-top: 14px; padding: 5px 12px; border-radius: 999px; font-size: 0.82rem; font-weight: 600; background: #2b2114; color: #f2c47a; border: 1px solid #5c4523; }
.panel { background: #161b22; border: 1px solid #2a323d; border-radius: 16px; padding: 22px 24px; margin: 22px 0; }
.panel h2 { margin: 0 0 10px; font-size: 1.1rem; }
ol.steps { margin: 0; padding-left: 22px; }
ol.steps li { margin: 6px 0; }
.note { color: #9aa7b4; font-size: 0.92rem; margin: 10px 0 0; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 20px; margin: 26px 0; }
.card { background: #161b22; border: 1px solid #2a323d; border-radius: 18px; padding: 20px; display: flex; flex-direction: column; gap: 12px; }
.card-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.badge { font-size: 0.76rem; font-weight: 650; text-transform: uppercase; letter-spacing: 0.05em; padding: 3px 9px; border-radius: 999px; background: #1f3a44; color: #8fdce8; }
.badge.app { background: #342a4a; color: #c9b6f2; }
.ver { font-size: 0.82rem; color: #9aa7b4; }
.card h2 { margin: 0; font-size: 1.35rem; }
.preview { width: 100%; max-width: 260px; height: auto; aspect-ratio: 1 / 1; object-fit: contain; align-self: center; border-radius: 24px; display: block; background: #161b22; }
.tagline { margin: 0; color: #b6c2ce; font-size: 0.95rem; }
.pair { margin: 0; font-size: 0.85rem; color: #f2c47a; }
.install { display: flex; align-items: center; gap: 16px; margin-top: auto; padding-top: 6px; }
.qr { width: 148px; height: 148px; background: #fff; padding: 6px; border-radius: 12px; flex: none; image-rendering: pixelated; }
.qr-text { font-size: 0.86rem; color: #9aa7b4; }
.qr-text strong { display: block; color: #e6edf3; font-size: 0.92rem; margin-bottom: 2px; }
.chips { display: flex; gap: 6px; flex-wrap: wrap; }
.chip { font-size: 0.78rem; padding: 2px 9px; border-radius: 999px; background: #21262d; color: #c9d1d9; border: 1px solid #30363d; }
.btns { display: flex; gap: 10px; flex-wrap: wrap; }
.btn { display: inline-block; text-decoration: none; font-weight: 600; font-size: 0.9rem; padding: 9px 14px; border-radius: 10px; background: #217785; color: #fff; }
.btn:hover { background: #2a8f9f; }
.btn.ghost { background: transparent; color: #c9d1d9; border: 1px solid #30363d; }
.btn.ghost:hover { border-color: #6ad3e0; color: #6ad3e0; }
.meta { font-size: 0.78rem; color: #7d8996; margin: 0; }
.sources { list-style: none; padding: 0; margin: 0; display: grid; gap: 8px; }
.sources li { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding: 9px 12px; background: #0d1117; border: 1px solid #212832; border-radius: 10px; font-size: 0.93rem; }
.sources .kind { color: #8b98a5; font-size: 0.82rem; }
footer { text-align: center; color: #7d8996; font-size: 0.82rem; margin-top: 30px; }
@media (max-width: 520px) { .install { flex-direction: column; align-items: flex-start; } .qr { width: 190px; height: 190px; } }
"""


def render_html(metas, build_time):
    cards = []
    for meta in metas:
        slug = meta["slug"]
        badge_cls = "badge app" if meta["kind"] == "Companion app" else "badge"
        pair = f'<p class="pair">{html.escape(meta["pair"])}</p>' if meta.get("pair") else ""
        cards.append(
            f"""
    <article class="card" id="{slug}">
      <div class="card-head"><span class="{badge_cls}">{html.escape(meta["kind"])}</span><span class="ver">v{html.escape(meta["version"])}</span></div>
      <h2>{html.escape(meta["title"])}</h2>
      <img class="preview" src="previews/{slug}.png?v={meta["previewRev"]}" alt="{html.escape(meta["title"])} preview" width="360" height="360" loading="lazy">
      <p class="tagline">{html.escape(meta["tagline"])}</p>
      {pair}
      <div class="chips"><span class="chip">Amazfit Balance 2</span></div>
      <div class="install">
        <img class="qr" src="packages/{slug}-qr.png" alt="Install QR code for {html.escape(meta['title'])}" width="148" height="148">
        <div class="qr-text"><strong>Scan to install</strong>Zepp app &rarr; watch &rarr; Developer Mode &rarr; scan QR (open this page on another screen).</div>
      </div>
      <div class="btns">
        <a class="btn" href="packages/{slug}.zpk" download>Download .zpk ({html.escape(meta["zpkSize"])})</a>
        <a class="btn ghost" href="{html.escape(meta["repoUrl"])}">Source</a>
      </div>
      <p class="meta">Built {html.escape(meta["builtAt"])} from {html.escape(meta["commit"])}</p>
    </article>"""
        )

    repo_items = []
    for title, kind, repo in SOURCE_REPOS:
        repo_items.append(
            f'<li><a href="https://github.com/{repo}">{repo}</a><span class="kind">{html.escape(kind)}</span></li>'
        )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="Install Farmfield's Amazfit Balance 2 watch faces and companion apps with permanent QR codes.">
<title>Watch faces &amp; apps for Amazfit Balance 2</title>
<style>{CSS}</style>
</head>
<body>
<main>
  <header>
    <h1>Watch faces &amp; apps for Amazfit Balance 2</h1>
    <p class="sub">Free, MIT-licensed watch faces and companion apps. Scan a QR code with the Zepp app to install the latest build.</p>
    <span class="pill">Currently built for Amazfit Balance 2 only &middot; other models are not adapted yet</span>
  </header>

  <section class="panel">
    <h2>How to install</h2>
    <ol class="steps">
      <li>Open this page on a computer or another screen, with the Zepp app on the phone paired to your watch.</li>
      <li>In the Zepp app: <strong>Profile &rarr; Settings &rarr; About</strong>, tap the Zepp logo 7 times to enable Developer Mode.</li>
      <li>Go to <strong>Profile &rarr; your watch &rarr; Developer Mode</strong> and tap the scan icon in the top right.</li>
      <li>Scan the QR code of the watch face or app you want. To update later, scan the same code again.</li>
    </ol>
    <p class="note">These QR codes are self-hosted on GitHub Pages and never expire. A self-hosted install works, but the Zepp app may not list it under Developer Mode. You can also download the <code>.zpk</code> file directly from each card. Balance Timer pairs with Timers Arrow; install both for the live countdown panel. Health Overview opens from the heart-rate area on compatible watch faces.</p>
  </section>

  <section class="grid">{''.join(cards)}
  </section>

  <section class="panel" id="source">
    <h2>Source code, forks and license</h2>
    <p class="note" style="margin-top:0">Everything is MIT-licensed and public. Clone or fork any repository to build it or continue development yourself. Issues and discussions are disabled and external contributions are not accepted; these pages are provided as-is, without support.</p>
    <ul class="sources">{''.join(repo_items)}</ul>
  </section>

  <footer>
    Built {html.escape(build_time)} by GitHub Actions from the public source repositories &middot;
    <a href="https://github.com/{html.escape(os.environ.get('GITHUB_REPOSITORY') or 'Farmfield/watchfaces')}">hub source &amp; build workflow</a>
  </footer>
</main>
</body>
</html>
"""


def main():
    if SITE.exists():
        shutil.rmtree(SITE)
    SITE.mkdir(parents=True)
    WORK.mkdir(parents=True, exist_ok=True)

    # Build components sequentially so logs stay readable and npm output stays ordered.
    metas = []
    for component in COMPONENTS:
        metas.append(build_component(component))

    build_time = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    (SITE / "index.html").write_text(render_html(metas, build_time), encoding="utf-8")
    (SITE / "build-info.json").write_text(
        json.dumps({"builtAt": build_time, "components": metas}, indent=2), encoding="utf-8"
    )
    (SITE / ".nojekyll").write_text("", encoding="utf-8")
    print(f"Site ready in {SITE} ({len(metas)} packages)", flush=True)


if __name__ == "__main__":
    sys.exit(main())
