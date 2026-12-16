#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
if [ ! -e .env ]; then
  [ ! -e keystore ] || { echo "Missing original environment" >&2; exit 1; }
  for key in PLM_DB_PASSWORD PLM_STORE PLM_JWT; do
    printf '%s=%s\n' "$key" "$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  done >.env
fi
. ./.env
if [ ! -e keystore ]; then
  export PLM_STORE
  keytool -genseckey -keystore keystore -storetype PKCS12 -alias plmr1 -keyalg AES -keysize 256 -storepass:env PLM_STORE -keypass:env PLM_STORE
fi
docker compose up -d db es smtp front receiver
docker compose up -d back
