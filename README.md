# Watchfaces install hub

Install page and permanent install QR codes for Farmfield's Amazfit round-screen watch faces and companion apps.

**Install page:** https://farmfield.github.io/watchfaces/

## How it works

Every run of `.github/workflows/pages.yml`:

1. Clones the public source repositories (no secrets, no Zepp login).
2. Runs each project's tests and `npm run build` with Zeus CLI.
3. Checks the built package declares all Balance 2 device sources (classic and latest firmware).
4. Extracts every per-resolution device package (`.zpk`) from the multi-device `.zab`: the Balance 2 family 480×480 package stays at `packages/<name>.zpk`, and the other round-screen targets are published as `packages/<name>-r480-nxp.zpk`, `packages/<name>-r466.zpk` and `packages/<name>-r454.zpk`.
5. Generates a permanent `zpkd1://` QR code for every package URL and renders the install page, deploying it to GitHub Pages.

The QR codes point to stable URLs (`zpkd1://farmfield.github.io/watchfaces/packages/<name>.zpk` and the resolution-suffixed variants), so they never expire and always install the latest successful build from each source repo's `main` branch.

The workflow runs on pushes to this repo, manually via **Actions -> Build install hub -> Run workflow**, and once a day on a schedule to pick up updates pushed to the source repositories.

## Source repositories

| Project | Type | Source | License |
| --- | --- | --- | --- |
| Fenix 8 | Watch face | [Farmfield/Fenix-8](https://github.com/Farmfield/Fenix-8) | MIT |
| Infocal Z | Watch face | [Farmfield/Infocal-Z](https://github.com/Farmfield/Infocal-Z) | MIT |
| Balance 2 Custom | Watch face | [Farmfield/Balance-2-Custom](https://github.com/Farmfield/Balance-2-Custom) | MIT |
| Balance 3 Custom | Watch face | [Farmfield/Balance-3-Custom](https://github.com/Farmfield/Balance-3-Custom) | MIT |
| Face Timer | Companion app | [Farmfield/Face-Timer](https://github.com/Farmfield/Face-Timer) | MIT |
| Health Overview | Companion app | [Farmfield/Health-Overview](https://github.com/Farmfield/Health-Overview) | MIT |
| Time's Arrow | Watch face | [Farmfield/Times-Arrow](https://github.com/Farmfield/Times-Arrow) | MIT |
| Infocal Homage | Archived watch face | [Farmfield/Infocal-Homage](https://github.com/Farmfield/Infocal-Homage) | MIT |

The source is public so anyone can clone, fork and build it themselves. Issues and discussions are disabled and external contributions are not accepted.

## Compatibility

Infocal Z, Time's Arrow, Balance 2 Custom and Balance 3 Custom ship native artwork for **480×480**, **466×466** and **454×454** round-screen Amazfit watches: Balance 1–3 (and XT/Ultra/Ti variants), Balance 2 family including latest-firmware sources, Active Max, Active 3 Premium, Cheetah / Cheetah Round / Cheetah Pro / Cheetah 2 Pro / Cheetah 2 Ultra, T-Rex 2, T-Rex 3, T-Rex 3 Pro (44/48 mm), T-Rex Ultra, T-Rex Ultra 2 and T-Rex Dual Solar. Each watch face card shows the matching QR codes and `.zpk` downloads. Fenix 8 and the companion apps are built for Amazfit Balance 2.

## Local build

Requires Python 3.10+, Node.js 22+, git, and the public source repos reachable on GitHub.

```bash
pip install pillow qrcode
python scripts/build_site.py
```

The generated site is written to `_site/`.

## License

MIT. See [LICENSE](LICENSE).
