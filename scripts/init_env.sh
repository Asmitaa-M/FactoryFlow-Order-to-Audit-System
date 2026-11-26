#!/usr/bin/env bash
# Create .env from .env.example with freshly generated secrets. Never overwrites an existing .env.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -f .env ]; then echo ".env already exists; leaving it unchanged"; exit 0; fi
random_hex() { od -An -tx1 -N"$1" /dev/urandom | tr -d ' \n'; }
sed -e "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(random_hex 16)/" \
    -e "s/^JWT_SECRET=$/JWT_SECRET=$(random_hex 32)/" .env.example > .env
chmod 600 .env
echo "Created .env"
