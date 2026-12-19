# Watchfaces install hub

Install page and permanent install QR codes for Farmfield's Amazfit Balance 2 watch faces and companion apps.

**Install page:** https://farmfield.github.io/watchfaces/

## How it works

Every run of `.github/workflows/pages.yml`:

1. Clones the public source repositories (no secrets, no Zepp login).
2. Runs each project's tests and `npm run build` with Zeus CLI.
3. Checks the built package declares all Balance 2 device sources (classic and latest firmware).
4. Publishes the latest `.zpk` at a fixed GitHub Pages URL and generates a permanent `zpkd1://` QR code for it.
5. Renders the install page and deploys it to GitHub Pages.

The QR codes point to stable URLs (`zpkd1://farmfield.github.io/watchfaces/packages/<name>.zpk`), so they never expire and always install the latest successful build from each source repo's `main` branch.

The workflow runs on pushes to this repo, manually via **Actions -> Build install hub -> Run workflow**, and once a day on a schedule to pick up updates pushed to the source repositories.

## Source repositories

| Project | Type | Source | License |
| --- | --- | --- | --- |
| Fenix 8 | Watch face | [Farmfield/Fenix-8](https://github.com/Farmfield/Fenix-8) | MIT |
| Infocal Classic | Watch face | [Farmfield/Infocal-Classic](https://github.com/Farmfield/Infocal-Classic) | MIT |
| Balance 2.1 | Watch face | [Farmfield/Balance-2.1](https://github.com/Farmfield/Balance-2.1) | MIT |
| Balance X | Watch face | [Farmfield/Balance-X](https://github.com/Farmfield/Balance-X) | MIT |
| Balance Timer | Companion app | [Farmfield/Balance-Timer](https://github.com/Farmfield/Balance-Timer) | MIT |
| Health Overview | Companion app | [Farmfield/Health-Overview](https://github.com/Farmfield/Health-Overview) | MIT |
| Timers Arrow | Watch face | [Farmfield/Timers-Arrow](https://github.com/Farmfield/Timers-Arrow) | MIT |
| Infocal Homage | Archived watch face | [Farmfield/Infocal-Homage](https://github.com/Farmfield/Infocal-Homage) | MIT |

The source is public so anyone can clone, fork and build it themselves. Issues and discussions are disabled and external contributions are not accepted.

## Compatibility

The packages on the hub are built for **Amazfit Balance 2** only. Support for other watch models is not implemented yet.

## Local build

Requires Python 3.10+, Node.js 22+, git, and the public source repos reachable on GitHub.

```bash
pip install pillow qrcode
python scripts/build_site.py
```

The generated site is written to `_site/`.

## License

MIT. See [LICENSE](LICENSE).
