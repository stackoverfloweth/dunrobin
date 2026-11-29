#!/bin/sh
set -a
. /Users/gateway/litellm/safe.env
set +a
exec /Users/gateway/.local/bin/litellm --config /Users/gateway/litellm/config-safe.yaml --host 127.0.0.1 --port 4001
