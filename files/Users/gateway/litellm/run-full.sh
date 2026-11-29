#!/bin/sh
set -a
. /Users/gateway/litellm/secrets.env
set +a
exec /Users/gateway/.local/bin/litellm --config /Users/gateway/litellm/config-full.yaml --host 127.0.0.1 --port 4000
