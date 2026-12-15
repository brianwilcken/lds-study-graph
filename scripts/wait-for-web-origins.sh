#!/bin/bash
# A Type=simple service starts before its HTTP socket is listening.
# Do not let one unavailable application block the other's tunnel.
set -u
ports=(8080 8500)
deadline=$((SECONDS + 20))
while (( SECONDS < deadline )); do
    pending=()
    for port in "${ports[@]}"; do
        if curl --noproxy '*' -fs --max-time 1 -o /dev/null "http://127.0.0.1:$port/"; then
            echo "Web origin on port $port is ready."
        else
            pending+=("$port")
        fi
    done
    (( ${#pending[@]} )) || exit 0
    ports=("${pending[@]}")
    sleep 0.5
done
echo "Starting tunnel while waiting for ports: ${ports[*]}" >&2
exit 0
