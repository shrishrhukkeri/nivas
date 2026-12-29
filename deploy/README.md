# Install on a Raspberry Pi 5

Use the current 64-bit Raspberry Pi OS, with the Pi on the same Wi-Fi as the nodes. The hub starts on boot and restarts itself after a fault.

## 1. Copy the project

From your computer, in the project folder:

```bash
rsync -a --exclude .venv --exclude node_modules --exclude data --exclude .env --exclude secrets.h ./ pi@raspberrypi.local:nivas/
```

## 2. Run the setup

On the Pi:

```bash
sudo bash nivas/deploy/setup.sh
```

It installs everything, names the Pi `nivas`, gives each node its own password, downloads the local AI model (Qwen 3.5 2B, about 2.7 GB) and starts NIVAS. It is safe to run again.

At the end it prints the lines for `firmware/nivas_node/secrets.h`. **They are shown once.**

## 3. Connect the nodes

Follow the [node guide](../firmware/README.md). Then open http://nivas.local:8000 on any phone on the same Wi-Fi.

## 4. Add the supervisor AI

Put your key after `GROQ_API_KEY=`, then restart:

```bash
sudo nano /opt/nivas/.env
```

```bash
sudo systemctl restart nivas
```

## In a real building

```bash
sudo bash nivas/deploy/setup.sh pilot
```

This turns off the simulator and gives each flat, family and manager a sign-in code, kept in `/opt/nivas/.env`. For HTTPS and push notifications, install Caddy, put your domain in `Caddyfile` and copy it to `/etc/caddy/Caddyfile`.

Choose demo or pilot on the first run. Later runs keep the existing `.env`.

## If something is wrong

```bash
curl -s http://127.0.0.1:8000/api/health
```

```bash
journalctl -u nivas -n 50
```

## What is protected

- Every node has its own password and can only write to its own room.
- In a real building, residents sign in with a code over HTTPS. Sign-in cookies are signed.
- The service cannot write anywhere except its data folder.

## The online demo

The simulated building also runs on Render's free plan, in Singapore, using [`render.yaml`](../render.yaml).

- **Update it:** open the service in Render and choose **Manual Deploy > Deploy latest commit**.
- **Turn on Groq:** add `GROQ_API_KEY` under **Environment** in Render. Never put it in this repo.
- **Sleep:** it stops after 15 minutes without visitors, and the next visit wakes it up.
