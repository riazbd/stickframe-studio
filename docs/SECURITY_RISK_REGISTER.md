# Security risk register

Phase A document 9 of 9. Written 2026-12-15. Nothing in this register was changed during Phase A: the owner decided on
2026-12-15 (19:56 and 19:59 UTC) to keep the two production gaps as documented known issues and not to modify them
during the architecture audit. Evidence is in DEVELOPMENT_CHECKPOINT.md sections 19 to 21.

| ID | Risk | Status | Severity | Evidence | Owner decision |
|---|---|---|---|---|---|
| SR-1 | No login rate limiting for `studio.riaznur.com` | OPEN, known issue | High | Caddy has no rate-limit module; fail2ban runs only the `sshd` jail; the origin answers on its own address, bypassing any Cloudflare-only limit (`DOCKER-USER` empty, published ports bypass UFW). Cloudflare's own settings are not visible from the server. Checkpoint section 21.2, check 4 | Keep as known issue; no change in Phase A |
| SR-2 | No internal authentication or authorization between containers | OPEN, known issue | High | The app has no login or roles; Caddy `basic_auth` is one shared user. Containers of other projects on `riaznur_proxy` (`riaznur-web`, `restock-web-1`, `riley-web`, `timeline-staging-web-1`, `timeline-staging-api-1`, `lantern-app-1`) share the bridge with `stickframe-web:8765`. The app's guard is `ALLOWED_HOSTS` plus the `X-StickFrame: 1` header on writes (`backend/api/app.py`), which any caller on the network can send. Inferred from the layout, not tested inside other containers. Checkpoint section 21.2, check 3 | Keep as known issue; no change in Phase A |
| SR-3 | Public login page reachable from the internet | ACCEPTED residual exposure | Medium (depends on SR-1) | Checkpoint section 21.1 | Accepted 2026-12-15 as normal internet-facing access |
| SR-4 | Dev box could write production data or reach the live app | MITIGATED | was High | `/prod` mounted read-only; reduced secrets file; persistent nftables rules drop dev to web and dev to proxy, reject dev to host 80/443; tested across restart, recreate and table deletion. Checkpoint sections 19 and 20 | Done 2026-12-15 |
| SR-5 | A deploy from `main` would undo the dev isolation | OPEN, process risk | Medium | `deploy/ship.sh` copies `deploy/compose.yml` over the host file; the isolation lives on the branch's copy until merged. Checkpoint section 19 | Merge the branch's compose before any deploy, or re-apply |
| SR-6 | Docker restart and full reboot not tested for the firewall | UNVERIFIED | Low | systemd units are enabled; not exercised. Checkpoint section 20.4 | Test at the next planned maintenance |
| SR-7 | Public repository and public Actions logs | OPEN, process risk | Medium | `riazbd/stickframe-studio` is public; the VPS workflow prints to public logs | Never print secrets; keep it in every brief |
| SR-8 | Unpinned TTS and model versions run on Kaggle with the server's Kaggle token | OPEN, supply chain | Medium | `pip install chatterbox-tts` unpinned; `from_pretrained` unpinned (document 4) | Pin and record versions in Phase B |
| SR-9 | Model output steering the pipeline | MITIGATED | Medium | plans are sanitized (`shots.sanitize`), people words removed from paint prompts, vision answers parsed and clamped | Keep for every new role's artefact |

## Isolation that exists today
- Production paused; publishing of film output blocked by `film_publishing_approved` False.
- Dev box: read-only production data, no YouTube, Drive, Telegram, Modal or Cloudflare global credentials, and no
  network path to the live app except the public site behind its login.
- FREE_ONLY_MODE on; no paid providers selected.

## Required before any release of the new system (pre-release remediation)
These are the owner's decisions and are listed, not done:
1. SR-1: add login rate limiting at the origin (Caddy rate-limit module, or fail2ban jail on Caddy's auth failures),
   and restrict the origin to Cloudflare's addresses so limits cannot be bypassed.
2. SR-2: give the app its own authentication for writes (a server-side token or session, not a fixed header), or put
   `stickframe-web` on a network shared only with Caddy, so other projects' containers cannot reach it.
3. SR-5: merge the dev isolation compose with the release, and re-verify sections 19 to 21 after the deploy.
4. SR-6: test the firewall after a Docker restart and a reboot.
5. SR-8: pin package and model versions for every Kaggle run and record them in the run output.

Phase A changed none of these.
