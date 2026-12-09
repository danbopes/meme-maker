# meme-maker

Paste a video link, and the bot posts the video itself in your channel, so people can watch it without
leaving Discord.

## Add it to your server

**[Add meme-maker to a server](https://discord.com/oauth2/authorize?client_id=1580304534880653446&scope=applications.commands)**

You need *Manage Server* on the server. The bot asks for no permissions and doesn't join as a member: it only
adds the `/post` command.

Then, in any channel:

```
/post url:https://… caption:optional text
```

The video shows up as your reply, labelled "**you used /post**". It takes a few seconds to a couple of minutes,
depending on the video. If it can't be posted, the "thinking…" message disappears and only you see the reason.

Good to know:

- Anything [yt-dlp supports](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md) should work,
  as long as it's public. Videos longer than 15 minutes are refused, and big ones are shrunk to about 10 MB, so
  long clips lose quality.
- It runs on one small server and posts one video at a time, so it may be slow when busy, and it comes with no
  uptime promises. It's a hobby project.
- **Privacy:** it keeps no copies. The video is downloaded, uploaded to Discord and deleted. The server logs
  the link, your user ID and the server ID for troubleshooting; it never sees your messages.
- Admins can limit who can use `/post`, and where, under Server Settings → Integrations → meme-maker.
- To remove it, kick it from Server Settings → Integrations.
- Problems or requests: [open an issue](https://github.com/danbopes/meme-maker/issues).

## How it works

It's a small Discord bot with one slash command:

```
/post url:<link> caption:<optional text>
```

It downloads the video with [yt-dlp](https://github.com/yt-dlp/yt-dlp) (nightly), makes it fit the
upload cap, and posts it as the reply to the command, in the channel the command was used in. Discord labels
that reply "**<user> used /post**", so it's clear who shared it. Nothing is tied to a particular server: the
command is global.

- **No permissions:** the reply is sent with the interaction's own token, so the app needs no server
  permissions and no bot member in the server.
- **Format:** h264/aac first, since they play everywhere including Discord on iOS; then the largest file under the
  upload cap (`MAX_UPLOAD_MB`), up to 1080p. If the download is still too big, it is re-encoded (two-pass x264)
  to fit.
- **While it works:** the channel shows "<app> is thinking…". If the download fails, that message is removed and
  only the poster sees why.
- **yt-dlp nightly:** installed into the work directory at startup and refreshed when a `/post` arrives more than
  24 hours after the last update. The image carries a fallback copy.
- **Footprint:** HTTP interactions only (no gateway connection). It idles at ~50 MiB, with nothing running
  between commands. Storage is temporary (emptyDir).
- **Safety:** only `http(s)` links that resolve to public addresses are accepted, downloads must decode as video
  before they're uploaded, and `k8s/networkpolicy.yaml` limits outbound traffic to DNS and the public internet
  (yt-dlp follows redirects, which a pre-flight check can't cover). One job at a time by default.

## Running your own

### Discord setup

The bot never connects to the gateway: Discord sends each `/post` to the interactions endpoint over HTTPS.
The bot token is used for one thing: registering the `/post` command at startup.

1. Create an application at <https://discord.com/developers/applications>.
2. **General Information:** copy the **Public Key**.
3. **Bot:** reset and copy the **Token**. Leave all *Privileged Gateway Intents* off. Turn off *Public Bot* if
   only you should be able to add it.
4. **Installation:** under *Installation Contexts* keep only *Guild Install*, with the `applications.commands`
   scope and no `bot` scope or permissions.
5. Deploy (below) with the token and public key, and wait for the pod to be ready.
6. **General Information:** set **Interactions Endpoint URL** to `https://<your-host>/interactions` and save.
   Discord checks the URL when you save it, so the bot has to be running with the right public key.
7. Add it to a server (replace `APP_ID`):
   `https://discord.com/oauth2/authorize?client_id=APP_ID&scope=applications.commands`

Server admins can restrict who can use `/post` and in which channels under Server Settings → Integrations.

### Configuration

| Variable | Default | |
| --- | --- | --- |
| `DISCORD_BOT_TOKEN` | required | Secret |
| `DISCORD_PUBLIC_KEY` | required | Application public key |
| `DISCORD_COMMAND_NAME` | `post` | |
| `MAX_UPLOAD_MB` | `10` | Largest file to upload. Discord's own limit for app replies is far higher (1 GiB), so this is what decides the quality/size trade-off; Discord's limit applies if it's lower |
| `MAX_DURATION_SECONDS` | `900` | Longer videos are refused |
| `MAX_CONCURRENT_JOBS` / `MAX_QUEUED_JOBS` | `1` / `25` | |
| `JOB_TIMEOUT_SECONDS` | `720` | Discord's reply token lasts 15 minutes |
| `FFMPEG_THREADS` | `2` | |
| `YTDLP_CHANNEL` | `nightly` | `nightly` or `stable` |
| `YTDLP_UPDATE_INTERVAL_HOURS` | `24` | |
| `YTDLP_COOKIES_FILE` | | Netscape cookies file, for sites that need a login |
| `WORK_DIR` | `/work` | Downloads and yt-dlp installs |
| `PORT` | `8080` | |
| `LOG_LEVEL` | `INFO` | |

### Kubernetes

Manifests in `k8s/` target a `meme-maker` namespace behind traefik + cert-manager; change the host in
`k8s/ingress.yaml` and the image in `k8s/deployment.yaml` for your setup.

```bash
kubectl apply -f k8s/namespace.yaml

# Secrets, without putting the token in shell history or argv:
read -rs "TOKEN?Bot token: "; echo          # bash: read -rsp 'Bot token: ' TOKEN
kubectl -n meme-maker create secret generic meme-maker-secrets \
  --from-file=DISCORD_BOT_TOKEN=<(printf %s "$TOKEN") \
  --from-literal=DISCORD_PUBLIC_KEY=<public key>
unset TOKEN

kubectl apply -k k8s/

# Optional overrides:
cp k8s/configmap.example.yaml k8s/configmap.yaml   # git-ignored
kubectl apply -f k8s/configmap.yaml
```

CI (`.github/workflows/build-and-deploy.yml`) runs the tests and pushes `ghcr.io/<owner>/<repo>:latest` and
`:sha-<short>` on every push to `main`. To have it roll out too, apply `k8s/deploy-rbac.yaml`, build a kubeconfig
from the `deployer-token` secret, and store it base64-encoded as the `KUBECONFIG_DEPLOY` repository secret.

### Development

```bash
uv sync
uv run pytest
docker build -t meme-maker .
```
