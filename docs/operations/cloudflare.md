# Demonstrate PONDER through Cloudflare

[Operations](../README.md#operations) · [Workspace](../guides/workspace.md#hosted-workspace)

The coordinator runs the live PONDER workspace at `http://127.0.0.1:8080`.
The tunnel publishes that web service. Keep the origin on loopback.
Leave router port forwarding, the databases and worker addresses alone.

The sign-in page is publicly reachable on a published hostname. Use your own
PONDER account to present. Anyone you give a [normal account](../guides/workspace.md#accounts-and-roles)
can perform real research, use the home cluster and add personal documents.
Never share your elevated password. This deployment depends on the home cluster and is intended for [demonstrations](infrastructure.md#development-today).

## Startup before Windows sign-in

The permanent sites share the coordinator's Ubuntu distribution and named
tunnel. The Windows task ending in `LDS Study Graph WSL Boot` runs at startup
with S4U, without an interactive session or trigger delay. It holds WSL open
with `/bin/sleep infinity`. The separate ChatGupta boot task is a fallback.
The Linux account has lingering enabled so its systemd user manager starts
at boot. Both web services and the tunnel are enabled there.

The tunnel's user unit has the following dependencies and pre-start check.
Keep the existing connector credentials and start command private.

```ini
[Unit]
Wants=chatgupta.service lds-study-graph-web.service
After=chatgupta.service lds-study-graph-web.service

[Service]
ExecStartPre=%h/.local/bin/wait-for-web-origins
```

Install the check with `install -Dm755 scripts/wait-for-web-origins.sh ~/.local/bin/wait-for-web-origins`.
Run `systemctl --user daemon-reload` after editing the unit. The check waits up
to about 20 seconds for HTTP on ports 8080 and 8500. The connector can then
serve either site while the other recovers. Database readiness can take longer.

To test a cold boot, leave Windows at the sign-in screen and check both public
sites from a second device. After signing in, compare the timestamps in
`journalctl --user -b -u chatgupta -u lds-study-graph-web -u chatgupta-cloudflare`
with Windows Task Scheduler history. The temporary demo link below has a
separate lifecycle.

## Temporary link

On the coordinator, run the following from the project root to print the current URL.

```bash
scripts/ponder-demo.sh link
```

To start a demo after a reboot, run `scripts/ponder-demo.sh start`.
If the demo is already running, this prints the existing link. Otherwise
the script checks the local sign-in page and signed-out history response,
starts a separate user service, and checks those responses over HTTPS.
It uses `~/.local/bin/cloudflared` and the systemd user journal.

Run `scripts/ponder-demo.sh stop` when finished. This stops only
`ponder-demo.service`. Closing the terminal leaves it running. The
[Quick Tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
URL expires when the process stops and changes at the next start. Check the
current link before signing in. Do not put a temporary URL in invitations
for future demonstrations.

## Permanent hostname on the existing tunnel

The intended address is `https://ponder-research.org`. If the domain
is in the same Cloudflare account as the existing tunnel,
use the dashboard to add a second published application. This shares the
connector's availability with ChatGupta. A separate tunnel is also possible
if you need independent maintenance.

1. Open [Cloudflare Tunnels](https://dash.cloudflare.com/?to=/:account/tunnels)
   and select the account and tunnel whose routes include `app.chat-gupta.org`.
   Leave that route and its connector untouched.
2. For invitation-only demonstrations, configure a [Cloudflare Access
   application](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)
   for the **new** hostname with an allow policy for invited addresses before
   publishing the route. PONDER sign-in still applies. Stop the temporary
   link so it cannot bypass the Access policy.
3. Under **Routes → Add route → Published application**, select
   `ponder-research.org`. Leave both the subdomain and path blank to
   include the login, assets and API. Set **Service URL** to
   `http://127.0.0.1:8080`. With separate fields choose **HTTP** and enter
   `127.0.0.1:8080`. Save. See [Cloudflare's route instructions](https://developers.cloudflare.com/tunnel/get-started/).
4. Run `scripts/ponder-demo.sh check` to verify the PONDER sign-in page and
   the signed-out History response locally and over public HTTPS. This
   check expects PONDER to handle sign-in. If Cloudflare Access is enabled,
   use a browser with an authorized email address instead.
5. Open the new HTTPS address on a phone using cellular data. Check sign-in,
   a live Ask, its citations, History and sign-out. Confirm ChatGupta still
   opens on its own hostname. Stop any remaining Quick Tunnel after cutover.

### If the new hostname is still pending

An existing tunnel can be healthy before a newly registered domain resolves.
Check that the zone is active and the hostname has an active certificate
under **SSL/TLS → Edge Certificates**. Cloudflare documents the
[Universal SSL issuance window](https://developers.cloudflare.com/ssl/edge-certificates/universal-ssl/enable-universal-ssl/).
Keep the temporary link available until the permanent site passes a signed-in
test. Adding another route for the same hostname will not speed up DNS.

PONDER redirects plain HTTP browser visits forwarded by Cloudflare to HTTPS
and rejects insecure writes. Local access to `http://127.0.0.1:8080` still
works. To redirect at Cloudflare before requests reach the coordinator, enable
[Always Use HTTPS](https://developers.cloudflare.com/ssl/edge-certificates/additional-options/always-use-https/)
once all hostnames in the zone support HTTPS.

To withdraw the permanent address, remove only the PONDER published route
and check the associated DNS record. Do not remove the shared tunnel.
