#!/bin/sh
set -e

# Railway runs schema migrations once in its controlled pre-deploy phase.
# Administrator provisioning is an explicit one-off operator command.

# Attach the configured bot to this deployment's HTTPS webhook.
if [ -n "$TELEGRAM_BOT_TOKEN" ]; then
    echo "Configuring Telegram webhook..."
    python manage.py set-telegram-webhook
fi

# Start the server
exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers
