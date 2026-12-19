#!/usr/bin/env python3
"""Build the watchfaces install hub.

Clones the public source repos, runs their tests and Zeus builds, extracts each
per-resolution device package from the multi-device .zab, generates permanent
zpkd1:// QR codes for their GitHub Pages URLs, and renders a static install site
into _site/.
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
WIDTH_LABELS = {480: "480 x 480", 466: "466 x 466", 454: "454 x 454"}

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
        "slug": "infocal-z",
        "title": "Infocal Z",
        "folder": "infocal-z",
        "repo": "Farmfield/Infocal-Z",
        "kind": "Watch face",
        "tagline": "Editable Infocal Z with Infocal numerals, Classic or Neo complications, 20 main/accent colours, Face Timer countdown in the World time field and a Health Overview shortcut on the heart-rate area.",
        "preview": "assets/previews/infocal-z.png",
        "pair": "Pairs with Face Timer and Health Overview",
    },
    {
        "slug": "balance-2-custom",
        "title": "Balance 2 Custom",
        "folder": "balance-2-custom",
        "repo": "Farmfield/Balance-2-Custom",
        "kind": "Watch face",
        "tagline": "Original blue Balance 2 topographic face: six configurable edge complication slots, height lines On/Off, 21 main and accent colours, weather, heart rate, a live curved Face Timer countdown in any World time slot and Time or Full AOD.",
        "preview": "assets/previews/balance-2-custom.png",
        "pair": "Pairs with Face Timer and Health Overview",
    },
    {
        "slug": "balance-3-custom",
        "title": "Balance 3 Custom",
        "folder": "balance-3-custom",
        "repo": "Farmfield/Balance-3-Custom",
        "kind": "Watch face",
        "tagline": "Black Balance face with white Balance 3 digits, six configurable edge complication slots, main and accent colours and a live curved Face Timer countdown.",
        "preview": "assets/previews/balance-3-custom.png",
        "pair": "Pairs with Face Timer and Health Overview",
    },
    {
        "slug": "face-timer",
        "title": "Face Timer",
        "folder": "face-timer",
        "repo": "Farmfield/Face-Timer",
        "kind": "Companion app",
        "tagline": "Repeatable countdown timer that starts, restarts and alerts on its own, and feeds the Infocal Z, Time's Arrow, Balance 2 Custom and Balance 3 Custom watch faces.",
        "preview": "assets/previews/face-timer.png",
        "pair": "Pairs with Infocal Z, Time's Arrow, Balance 2 Custom and Balance 3 Custom",
    },
    {
        "slug": "health-overview",
        "title": "Health Overview",
        "folder": "health-overview",
        "repo": "Farmfield/Health-Overview",
        "kind": "Companion app",
        "tagline": "Health dashboard opened by tapping the heart-rate area on Infocal Z, Time's Arrow, Balance 2 Custom and Balance 3 Custom. Shows heart rate, calories, macros, movement, stress, sleep and food history; full food data needs a paired Health Bridge helper.",
        "preview": "assets/previews/health-overview.png",
        "pair": "Opens from compatible watch faces",
    },
    {
        "slug": "times-arrow",
        "title": "Time's Arrow",
        "folder": "times-arrow",
        "repo": "Farmfield/Times-Arrow",
        "kind": "Watch face",
        "tagline": "Orange contour face with Balance 2 or Balance 3 numerals, six configurable edge complication slots, height lines On/Off, 21 main and accent colours, weather, heart rate and a live curved countdown from the companion Face Timer app.",
        "preview": "assets/previews/times-arrow.png",
        "pair": "Pairs with Face Timer and Health Overview",
    },
]

SOURCE_REPOS = [
    ("Fenix 8", "Watch face", "Farmfield/Fenix-8"),
    ("Infocal Z", "Watch face", "Farmfield/Infocal-Z"),
    ("Balance 2 Custom", "Watch face", "Farmfield/Balance-2-Custom"),
    ("Balance 3 Custom", "Watch face", "Farmfield/Balance-3-Custom"),
    ("Face Timer", "Companion app", "Farmfield/Face-Timer"),
    ("Health Overview", "Companion app", "Farmfield/Health-Overview"),
    ("Time's Arrow", "Watch face", "Farmfield/Times-Arrow"),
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


def read_device_names(dest: Path):
    """Read deviceSource -> device family name from a repo's device-catalogue.cjs."""
    catalogue = dest / "scripts" / "device-catalogue.cjs"
    if not catalogue.exists():
        return {}
    script = (
        "const c=require('./scripts/device-catalogue.cjs');const o={};"
        "for(const t of Object.values(c.TARGETS))for(const [n,ss] of t.platforms)for(const s of ss)o[s]=n;"
        "process.stdout.write(JSON.stringify(o))"
    )
    try:
        out = run(["node", "-e", script], cwd=dest, capture=True)
        return {int(k): v for k, v in json.loads(out).items()}
    except Exception as exc:  # keep the hub building even if a repo has no catalogue
        print(f"  ! could not read device catalogue from {dest.name}: {exc}", flush=True)
        return {}


def collect_packages(zab_path: Path, source_names=None):
    """Return (packages, primary) from a .zab. Each package is one zpk device package."""
    source_names = source_names or {}
    with zipfile.ZipFile(zab_path) as zab:
        manifest = json.loads(zab.read("manifest.json"))
        entries = [entry["name"] for entry in manifest.get("zpks", [])]
        if not entries:
            raise RuntimeError(f"{zab_path.name}: manifest lists no zpk packages")
        packages = []
        for name in entries:
            zpk_bytes = zab.read(name)
            with zipfile.ZipFile(io.BytesIO(zpk_bytes)) as zpk:
                device_zip = zpk.read("device.zip")
            with zipfile.ZipFile(io.BytesIO(device_zip)) as device:
                app_json = json.loads(device.read("app.json"))
            sources = {int(p["deviceSource"]) for p in app_json.get("platforms", [])}
            names = []
            for platform in app_json.get("platforms", []):
                source = int(platform["deviceSource"])
                label = platform.get("name") or source_names.get(source)
                if label and label not in names:
                    names.append(label)
            packages.append({
                "zpk_name": name,
                "zpk_bytes": zpk_bytes,
                "app_json": app_json,
                "sources": sources,
                "deviceNames": names,
                "designWidth": int(app_json.get("designWidth", 480)),
            })
    primary = next((p for p in packages if BALANCE2_SOURCES <= p["sources"]), None)
    if not primary:
        found = "; ".join(f"{p['zpk_name'][:8]}: {sorted(p['sources'])[:4]}..." for p in packages)
        raise RuntimeError(
            f"{zab_path.name}: no package declares all Balance 2 device sources "
            f"{sorted(BALANCE2_SOURCES)} (found {found})"
        )
    used = set()
    # Deterministic order: primary first, then by descending resolution.
    others = sorted((p for p in packages if p is not primary), key=lambda p: -p["designWidth"])
    for p in others:
        width = p["designWidth"]
        if width == 480:
            key = "r480-nxp" if "r480-nxp" not in used else "r480-alt"
        else:
            key = f"r{width}"
        base, n = key, 2
        while key in used:
            key = f"{base}-{n}"
            n += 1
        p["key"] = key
        used.add(key)
    primary["key"] = ""
    return [primary] + others, primary


def make_qr(url: str, dest: Path):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    qr_img.save(dest, optimize=True)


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
    packages, primary = collect_packages(zabs[0], read_device_names(dest))
    if not primary["deviceNames"]:
        primary["deviceNames"] = ["Amazfit Balance 2"]

    (SITE / "packages").mkdir(parents=True, exist_ok=True)
    repo_full = os.environ.get("GITHUB_REPOSITORY") or "farmfield/watchfaces"
    owner, repo = repo_full.split("/", 1)
    host = (os.environ.get("HUB_PAGES_HOST") or f"{owner.lower()}.github.io/{repo.lower()}").rstrip("/")

    package_meta = []
    for p in packages:
        suffix = f"-{p['key']}" if p["key"] else ""
        zpk_path = SITE / "packages" / f"{slug}{suffix}.zpk"
        zpk_path.write_bytes(p["zpk_bytes"])
        qr_file = f"{slug}{suffix}-qr.png"
        qr_url = f"zpkd1://{host}/packages/{slug}{suffix}.zpk"
        make_qr(qr_url, SITE / "packages" / qr_file)
        label = WIDTH_LABELS.get(p["designWidth"], f"{p['designWidth']} px")
        if p["key"] == "r480-nxp":
            label += " NXP"
        package_meta.append({
            "key": p["key"] or "primary",
            "label": label,
            "designWidth": p["designWidth"],
            "zpkFile": zpk_path.name,
            "zpkBytes": len(p["zpk_bytes"]),
            "zpkSize": f"{len(p['zpk_bytes']) / (1024 * 1024):.2f} MB",
            "qrFile": qr_file,
            "qrUrl": qr_url,
            "devices": p["deviceNames"],
            "sources": sorted(p["sources"]),
        })

    # Preview image: flatten transparency onto the card colour and downscale.
    (SITE / "previews").mkdir(parents=True, exist_ok=True)
    with Image.open(ROOT / component["preview"]) as im:
        im = im.convert("RGBA")
        flat = Image.new("RGBA", im.size, CARD_BG + (255,))
        flat.alpha_composite(im)
        rgb = flat.convert("RGB").resize((360, 360), Image.LANCZOS)
        rgb.save(SITE / "previews" / f"{slug}.png", optimize=True)
    preview_rev = hashlib.sha256((SITE / "previews" / f"{slug}.png").read_bytes()).hexdigest()[:8]

    app_json = primary["app_json"]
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
        "zpkFile": package_meta[0]["zpkFile"],
        "zpkBytes": package_meta[0]["zpkBytes"],
        "zpkSize": package_meta[0]["zpkSize"],
        "sources": package_meta[0]["sources"],
        "qrUrl": package_meta[0]["qrUrl"],
        "packages": package_meta,
        "commit": sha,
        "previewRev": preview_rev,
        "builtAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }
    sizes = ", ".join(f"{p['designWidth']}px/{p['zpkSize']}" for p in package_meta)
    print(
        f"  -> {component['title']} v{meta['version']} ({sizes}), "
        f"{sum(len(p['sources']) for p in package_meta)} device sources, commit {sha}",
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
.sub { color: #9aa7b4; max-width: 680px; margin: 0 auto; }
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
.qr.small { width: 104px; height: 104px; }
.qr-text { font-size: 0.86rem; color: #9aa7b4; }
.qr-text strong { display: block; color: #e6edf3; font-size: 0.92rem; margin-bottom: 2px; }
.alt-title { margin: 4px 0 0; font-size: 0.8rem; font-weight: 650; text-transform: uppercase; letter-spacing: 0.05em; color: #9aa7b4; }
.alt-install { display: flex; align-items: center; gap: 12px; }
.alt-install .qr-text { font-size: 0.8rem; }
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
@media (max-width: 520px) { .install { flex-direction: column; align-items: flex-start; } .qr { width: 190px; height: 190px; } .qr.small { width: 130px; height: 130px; } }
"""


def device_chips(packages):
    # Group device names across every package (primary first), keeping catalogue order.
    chips = []
    seen = set()
    for p in packages:
        for name in p.get("devices") or []:
            label = name if name.startswith("Amazfit") else f"Amazfit {name}"
            if label not in seen:
                seen.add(label)
                chips.append(label)
    if not chips:
        chips = ["Amazfit Balance 2"]
    return chips


def render_html(metas, build_time):
    cards = []
    for meta in metas:
        slug = meta["slug"]
        badge_cls = "badge app" if meta["kind"] == "Companion app" else "badge"
        pair = f'<p class="pair">{html.escape(meta["pair"])}</p>' if meta.get("pair") else ""
        chips = "".join(f'<span class="chip">{html.escape(name)}</span>' for name in device_chips(meta["packages"]))
        primary = meta["packages"][0]
        other_packages = meta["packages"][1:]
        if other_packages:
            primary_title = f"Balance 2 family &middot; {html.escape(primary['label'])}"
            extras = ['\n      <p class="alt-title">Other round-screen Amazfit watches</p>']
        else:
            primary_title = "Amazfit Balance 2"
            extras = []
        for p in other_packages:
            devices = ", ".join(p.get("devices") or [])
            key_suffix = f"-{p['key']}"
            extras.append(
                f"""
      <div class="alt-install">
        <img class="qr small" src="packages/{slug}{key_suffix}-qr.png" alt="Install QR code for {html.escape(meta['title'])} on {html.escape(p['label'])} watches" width="104" height="104">
        <div class="qr-text"><strong>{html.escape(p['label'])} &middot; v{html.escape(meta['version'])}</strong>{html.escape(devices)}<br><a href="packages/{slug}{key_suffix}.zpk" download>Download .zpk ({html.escape(p['zpkSize'])})</a></div>
      </div>"""
            )
        extras_html = "".join(extras)
        cards.append(
            f"""
    <article class="card" id="{slug}">
      <div class="card-head"><span class="{badge_cls}">{html.escape(meta["kind"])}</span><span class="ver">v{html.escape(meta["version"])}</span></div>
      <h2>{html.escape(meta["title"])}</h2>
      <img class="preview" src="previews/{slug}.png?v={meta["previewRev"]}" alt="{html.escape(meta["title"])} preview" width="360" height="360" loading="lazy">
      <p class="tagline">{html.escape(meta["tagline"])}</p>
      {pair}
      <div class="chips">{chips}</div>
      <div class="install">
        <img class="qr" src="packages/{slug}-qr.png" alt="Install QR code for {html.escape(meta['title'])}" width="148" height="148">
        <div class="qr-text"><strong>Scan to install &middot; {primary_title}</strong>Zepp app &rarr; watch &rarr; Developer Mode &rarr; scan QR (open this page on another screen).</div>
      </div>{extras_html}
      <div class="btns">
        <a class="btn" href="packages/{slug}.zpk" download>Download .zpk ({html.escape(primary["zpkSize"])})</a>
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
<meta name="description" content="Install Farmfield's Amazfit round-screen watch faces and companion apps with permanent QR codes.">
<title>Watch faces &amp; apps for Amazfit round-screen watches</title>
<style>{CSS}</style>
</head>
<body>
<main>
  <header>
    <h1>Watch faces &amp; apps for Amazfit round-screen watches</h1>
    <p class="sub">Free, MIT-licensed watch faces and companion apps. Scan a QR code with the Zepp app to install the latest build.</p>
    <span class="pill">Built for Balance 1&ndash;3, T-Rex 2, Cheetah, Active 3 Premium and Active Max (480 / 466 / 454 px round screens)</span>
  </header>

  <section class="panel">
    <h2>How to install</h2>
    <ol class="steps">
      <li>Open this page on a computer or another screen, with the Zepp app on the phone paired to your watch.</li>
      <li>In the Zepp app: <strong>Profile &rarr; Settings &rarr; About</strong>, tap the Zepp logo 7 times to enable Developer Mode.</li>
      <li>Go to <strong>Profile &rarr; your watch &rarr; Developer Mode</strong> and tap the scan icon in the top right.</li>
      <li>Scan the QR code that matches your watch screen: <strong>Balance 2 family</strong> for the 480&times;480 Balance 2 / Balance 3 / T-Rex 3 / Active Max class, or the <strong>other round-screen</strong> code for 454&times;454 (T-Rex 2, Cheetah Round, T-Rex Ultra), 466&times;466 (Active 3 Premium, Cheetah 2 Pro, T-Rex 3 Pro 44 mm, T-Rex Dual Solar) and 480&times;480 NXP models (Balance 1, Cheetah Pro). To update later, scan the same code again.</li>
    </ol>
    <p class="note">These QR codes are self-hosted on GitHub Pages and never expire. Each watch face ships native artwork for 480&times;480, 466&times;466 and 454&times;454 round screens. Face Timer pairs with Infocal Z, Time's Arrow, Balance 2 Custom and Balance 3 Custom; Health Overview opens from the heart-rate area on those faces when installed.</p>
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
