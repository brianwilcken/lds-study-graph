#!/usr/bin/env bash
# Check the permanent hostname or manage a separate temporary demonstration URL.
set -euo pipefail
unit=ponder-demo.service
origin=http://127.0.0.1:8080
public_site=https://ponder-research.org

check_origin() {
    local site=$1 code
    curl --noproxy '*' --max-time 10 --fail --silent --show-error "$site/login" |
        grep -F 'Sign in | PONDER' >/dev/null || {
            echo "PONDER sign-in is unavailable at $site/login" >&2
            return 1
        }
    code=$(curl --noproxy '*' --max-time 10 --silent --show-error --output /dev/null \
        --write-out '%{http_code}' "$site/api/research")
    if [[ $code != 401 ]]; then
        echo "Expected a signed-out history request to return 401. Received $code." >&2
        return 1
    fi
}

show_link() {
    local invocation url
    systemctl --user is-active --quiet "$unit" || return 1
    invocation=$(systemctl --user show --value --property=InvocationID "$unit")
    [[ $invocation =~ ^[0-9a-f]{32}$ ]] || return 1
    # A URL from a previous process is no longer ours.
    url=$(journalctl --user "_SYSTEMD_INVOCATION_ID=$invocation" --no-pager --output=cat |
        sed -nE 's#.*(https://[a-z0-9-]+\.trycloudflare\.com)[[:space:]].*#\1#p' | tail -n 1)
    [[ -n $url ]] || return 1
    printf '%s/login\n' "$url"
}

case ${1:-link} in
    check)
        check_origin "$origin"
        check_origin "$public_site"
        printf 'PONDER sign-in and signed-out history checks passed at %s/login\n' "$public_site"
        ;;
    link)
        show_link || { echo 'No current demo link. Run scripts/ponder-demo.sh start on Jupiter.' >&2; exit 1; }
        ;;
    start)
        if systemctl --user is-active --quiet "$unit"; then
            show_link
            exit
        fi
        check_origin "$origin"
        systemd-run --user --unit="$unit" --description='PONDER temporary Cloudflare demo' --collect \
            --property=NoNewPrivileges=yes --property=UMask=0077 --property=Restart=no \
            --property=After=lds-study-graph-web.service \
            "$HOME/.local/bin/cloudflared" tunnel --no-autoupdate --metrics 127.0.0.1:20242 --url "$origin"
        for attempt in {1..30}; do
            sleep 1
            if link=$(show_link) && check_origin "${link%/login}" 2>/dev/null; then
                printf '%s\n' "$link"
                exit 0
            fi
        done
        systemctl --user stop "$unit" || true
        echo "Unable to verify the demo. Check journalctl --user -u $unit" >&2
        exit 1
        ;;
    stop)
        if systemctl --user is-active --quiet "$unit"; then
            systemctl --user stop "$unit"
        fi
        ;;
    *)
        echo 'Usage: scripts/ponder-demo.sh [check|link|start|stop]' >&2
        exit 2
        ;;
esac
