# meme-maker

A small Discord bot with one slash command:

```
/post url:<link> caption:<optional text>
```

It downloads the video with [yt-dlp](https://github.com/yt-dlp/yt-dlp) (nightly), makes it fit the server's
upload limit, and posts it in the channel the command was used in, **under the poster's name and avatar**
(through a channel webhook). The person who ran the command gets a private reply with a link to the post.
Nothing is tied to a particular server: the command is global, so the bot works in every server it's invited to.

- **Format:** h264/aac first, since they play everywhere including Discord on iOS; then the largest file under the
  upload limit, up to 1080p. Discord sends the server's real limit with each command, so boosted servers get
  bigger files automatically. If the download is still too big, it is re-encoded (two-pass x264) to fit.
- **yt-dlp nightly:** installed into the work directory at startup and refreshed when a `/post` arrives more than
  24 hours after the last update. The image carries a fallback copy.
- **Fallback:** without *Manage Webhooks* in the channel, the bot posts as itself with "Posted by @user".
- **Footprint:** HTTP interactions only (no gateway connection). It idles at ~50 MiB, with nothing running
  between commands. Storage is temporary (emptyDir).
- **Safety:** only `http(s)` links that resolve to public addresses are accepted, downloads must decode as video
  before they're uploaded, and `k8s/networkpolicy.yaml` limits outbound traffic to DNS and the public internet
  (yt-dlp follows redirects, which a pre-flight check can't cover). One job at a time by default.

## Discord setup

1. Create an application at <https://discord.com/developers/applications>. Note the **Public Key**
   (General Information) and reset/copy the **Bot Token** (Bot).
2. Deploy (below) and wait for the pod to be ready.
3. Set **Interactions Endpoint URL** to `https://<your-host>/interactions` and save. Discord checks the URL
   when you save it, so the bot has to be running with the right public key.
4. Invite the bot (replace `APP_ID`):
   `https://discord.com/oauth2/authorize?client_id=APP_ID&scope=bot+applications.commands&permissions=536923136`
   (View Channel, Send Messages, Embed Links, Attach Files, Manage Webhooks). You can instead leave
   *Manage Webhooks* out of the invite and grant it only on the channels where `/post` should work.

The command is registered globally at startup. Server admins can restrict where it's usable under
Server Settings → Integrations.

## Configuration

| Variable | Default | |
| --- | --- | --- |
| `DISCORD_BOT_TOKEN` | required | Secret |
| `DISCORD_PUBLIC_KEY` | required | Application public key |
| `DISCORD_COMMAND_NAME` | `post` | |
| `DISCORD_WEBHOOK_NAME` | `Meme Maker` | Name of the webhook the bot creates |
| `DEFAULT_ATTACHMENT_LIMIT_MB` | `10` | Only if Discord doesn't send the limit |
| `MAX_DURATION_SECONDS` | `900` | Longer videos are refused |
| `MAX_CONCURRENT_JOBS` / `MAX_QUEUED_JOBS` | `1` / `10` | |
| `JOB_TIMEOUT_SECONDS` | `720` | Discord's reply token lasts 15 minutes |
| `FFMPEG_THREADS` | `2` | |
| `YTDLP_CHANNEL` | `nightly` | `nightly` or `stable` |
| `YTDLP_UPDATE_INTERVAL_HOURS` | `24` | |
| `YTDLP_COOKIES_FILE` | | Netscape cookies file, for sites that need a login |
| `WORK_DIR` | `/work` | Downloads and yt-dlp installs |
| `PORT` | `8080` | |
| `LOG_LEVEL` | `INFO` | |

## Kubernetes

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

## Development

```bash
uv sync
uv run pytest
docker build -t meme-maker .
```
