# Telescope Release Notifier

Polls public press-release galleries/APIs and the STScI MAST science archive for new releases from **JWST**, **Hubble (HST)**, **Nancy Grace Roman**, and **TESS**, and posts Discord embeds via webhook.

## Monitored Sources
- **Public releases:**
  - NASA/ESA Webb Flickr Atom feed
  - ESA/Webb (`esawebb.org/images/`) and ESA/Hubble (`esahubble.org/images/`) galleries
  - NASA Image & Video Library API (`images-api.nasa.gov`) for Roman, JWST, Hubble, and TESS
- **MAST science archive (`mast.stsci.edu/api/v0/invoke`):**
  - `Mast.Caom.Filtered` polling newly public `t_obs_release` image observations across `JWST`, `HST`, `TESS`, and `ROMAN`.
  - Batches drops of >3 observations per telescope into a single summary embed so embargo lifts do not flood your channel.

## First-Run Behavior
On an empty SQLite database (`STATE_DB_PATH`), the bot seeds existing items silently without spamming Discord (`NOTIFY_ON_FIRST_RUN=false`). Subsequent polls notify only on genuinely new releases.

## Option 1: Docker
```bash
cp .env.example .env
# Edit .env and set DISCORD_WEBHOOK_URL
docker compose up -d --build
```

## Option 2: LXC (Debian / Ubuntu)
Copy the `telescope-notifier` directory into your LXC container and run:
```bash
sudo bash lxc/install.sh
sudo nano /etc/telescope-notifier.env   # set DISCORD_WEBHOOK_URL
sudo systemctl start telescope-notifier
sudo journalctl -u telescope-notifier -f
```
