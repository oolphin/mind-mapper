#!/usr/bin/env bash
# Installation native de Mind Mapper sur Debian 13 ou Ubuntu 24.04, sans conteneur.
# À lancer en root depuis la racine du dépôt :  sudo ./deploy/install.sh mindmapper.exemple.fr
# Le script est relançable : il met à jour le code sans toucher à la base ni à la configuration existante.
set -euo pipefail

DOMAIN="${1:?Usage : $0 nom.de.domaine}"
PREFIX=/opt/mind-mapper
ETC=/etc/mind-mapper
SRC="$(cd "$(dirname "$0")/.." && pwd)"

[[ $EUID -eq 0 ]] || { echo "À lancer en root."; exit 1; }

echo "== Paquets système"
apt-get update -q
apt-get install -y -q python3 python3-venv postgresql caddy nodejs npm rsync openssl

echo "== Compte de service"
id mindmapper >/dev/null 2>&1 || useradd --system --home "$PREFIX" --shell /usr/sbin/nologin mindmapper
install -d -o mindmapper -g mindmapper -m 750 /var/lib/mind-mapper
install -d -o postgres -g postgres -m 700 /var/backups/mind-mapper
install -d -o root -g mindmapper -m 750 "$ETC"

echo "== Base PostgreSQL"
if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='mindmapper'" | grep -q 1; then
  DBPWD="$(openssl rand -base64 32 | tr -d '/+=' | cut -c1-32)"
  runuser -u postgres -- psql -q -v pwd="'$DBPWD'" -f "$SRC/deploy/postgresql/01-base.sql"
  sed "s#CHANGER_MOI#$DBPWD#; s#mindmapper.exemple.fr#$DOMAIN#" "$SRC/deploy/mind-mapper.env.example" > "$ETC/api.env"
  chown root:mindmapper "$ETC/api.env"; chmod 640 "$ETC/api.env"
  FIRST_INSTALL=1
fi

echo "== Code de l'API"
rsync -a --delete --exclude '.venv' --exclude '__pycache__' "$SRC/api/" "$PREFIX/api/"
[[ -d $PREFIX/venv ]] || python3 -m venv "$PREFIX/venv"
"$PREFIX/venv/bin/pip" install -q --upgrade pip
"$PREFIX/venv/bin/pip" install -q "$PREFIX/api"

(cd "$PREFIX/api" && set -a && . "$ETC/api.env" && set +a && "$PREFIX/venv/bin/alembic" upgrade head)
[[ ${FIRST_INSTALL:-0} == 1 ]] && runuser -u postgres -- psql -q -f "$SRC/deploy/postgresql/02-audit.sql"

echo "== Front"
rsync -a --delete --exclude node_modules --exclude dist "$SRC/web/" "$PREFIX/web/"
(cd "$PREFIX/web" && npm ci --no-audit --no-fund --silent && npm run build --silent)

chown -R root:mindmapper "$PREFIX"; chmod -R o-rwx "$PREFIX"
chmod -R o+rX "$PREFIX/web/dist"

echo "== Services"
install -m 644 "$SRC"/deploy/systemd/*.service "$SRC"/deploy/systemd/*.timer /etc/systemd/system/
sed "s#mindmapper.exemple.fr#$DOMAIN#" "$SRC/deploy/caddy/Caddyfile" > /etc/caddy/Caddyfile
install -d -o caddy -g caddy /var/log/caddy
systemctl daemon-reload
systemctl enable --now mind-mapper-api.service mind-mapper-backup.timer
systemctl restart mind-mapper-api.service
systemctl reload caddy || systemctl restart caddy

echo
echo "Installation terminée : https://$DOMAIN"
[[ ${FIRST_INSTALL:-0} == 1 ]] && echo "Créez le premier administrateur :
  cd $PREFIX/api && runuser -u mindmapper -- bash -c 'set -a; . $ETC/api.env; $PREFIX/venv/bin/python -m app.cli create-admin admin@$DOMAIN \"Votre nom\"'"
