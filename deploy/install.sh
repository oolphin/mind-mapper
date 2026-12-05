#!/usr/bin/env bash
# Installation native de Mind Mapper, sans conteneur.
#
# Distributions prises en charge :
#   - Debian 13, Ubuntu 24.04 et plus                     (apt, Caddy par défaut)
#   - Fedora (version courante)                            (dnf, Caddy par défaut)
#   - RHEL 9 et 10, AlmaLinux, Rocky Linux, CentOS Stream  (dnf, nginx par défaut)
#
# Usage, en root depuis la racine du dépôt :
#   ./deploy/install.sh                        questions posées à l'écran, avec valeurs par défaut
#   ./deploy/install.sh mindmapper.exemple.fr [options]
#
# Options :
#   --port N           port HTTPS public (défaut 443)
#   --api-port N       port local de l'API, sur 127.0.0.1 (défaut 8000)
#   --proxy NOM        caddy ou nginx (défaut : caddy, nginx sur RHEL ; mémorisé)
#   --admin-email A    adresse du premier administrateur (défaut admin@<domaine>)
#   --yes              aucune question : valeurs par défaut pour ce qui n'est pas précisé
#
# Le premier administrateur est créé avec un mot de passe provisoire, affiché une seule fois
# en fin d'installation. Il doit le changer à sa première connexion.
#
# Le script est relançable : une nouvelle exécution met à jour le code sans toucher à la base,
# et reprend les ports enregistrés dans /etc/mind-mapper/api.env si on ne les précise pas.
set -euo pipefail

PREFIX=/opt/mind-mapper
ETC=/etc/mind-mapper
ENV_FILE="$ETC/api.env"
SRC="$(cd "$(dirname "$0")/.." && pwd)"
NODE_MIN_MAJOR=22
NODE_VERSION=24.23.0   # LTS, utilisée seulement si la distribution fournit un Node trop ancien

log() { printf '\n== %s\n' "$*"; }
die() { printf 'Erreur : %s\n' "$*" >&2; exit 1; }

DOMAIN="" PROXY="" PORT="" API_PORT="" ADMIN_EMAIL="" ASSUME_YES=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --port) PORT="${2:-}"; shift 2 ;;
    --api-port) API_PORT="${2:-}"; shift 2 ;;
    --proxy) PROXY="${2:-}"; shift 2 ;;
    --admin-email) ADMIN_EMAIL="${2:-}"; shift 2 ;;
    --yes|-y) ASSUME_YES=1; shift ;;
    -h|--help) sed -n '2,24p' "$0"; exit 0 ;;
    -*) die "option inconnue : $1" ;;
    *) DOMAIN="$1"; shift ;;
  esac
done
[[ $EUID -eq 0 ]] || die "le script doit être lancé en root."

# --- Paramètres --------------------------------------------------------------------

# Valeurs enregistrées lors d'une installation précédente
saved() { [[ -f $ENV_FILE ]] && sed -n "s/^$1=//p" "$ENV_FILE" | tail -1; return 0; }
[[ -z $PORT ]] && PORT="$(saved MM_PUBLIC_PORT)"
[[ -z $API_PORT ]] && API_PORT="$(saved MM_API_PORT)"
[[ -z $PROXY ]] && PROXY="$(saved MM_PROXY)"

ask() {  # ask VARIABLE "question" défaut
  local var=$1 question=$2 default=$3 answer
  [[ -n ${!var} ]] && return 0
  if [[ $ASSUME_YES == 0 && -t 0 ]]; then
    read -r -p "$question [$default] : " answer
    printf -v "$var" '%s' "${answer:-$default}"
  else
    printf -v "$var" '%s' "$default"
  fi
}

ask DOMAIN "Nom DNS du serveur" "$(hostname -f 2>/dev/null || hostname)"
[[ $DOMAIN =~ ^[A-Za-z0-9.-]+$ ]] || die "nom de domaine invalide : $DOMAIN"
ask PORT "Port HTTPS public" 443
ask API_PORT "Port local de l'API (127.0.0.1)" 8000
ask ADMIN_EMAIL "Adresse du premier administrateur" "admin@$DOMAIN"

valid_port() { [[ $1 =~ ^[0-9]+$ ]] && (( $1 >= 1 && $1 <= 65535 )); }
valid_port "$PORT" || die "port HTTPS invalide : $PORT"
valid_port "$API_PORT" || die "port de l'API invalide : $API_PORT"
[[ $PORT != "$API_PORT" ]] || die "le port HTTPS et le port de l'API doivent être différents"
[[ $PORT != 80 ]] || die "le port 80 sert à la redirection HTTP, choisissez un autre port HTTPS"
[[ $ADMIN_EMAIL =~ ^[^@[:space:]]+@[^@[:space:]]+$ ]] || die "adresse invalide : $ADMIN_EMAIL"

if [[ $PORT == 443 ]]; then PUBLIC_URL="https://$DOMAIN"; else PUBLIC_URL="https://$DOMAIN:$PORT"; fi

# --- Détection de la distribution -------------------------------------------------

# shellcheck source=/dev/null
. /etc/os-release
FAMILY=""
case " ${ID} ${ID_LIKE:-} " in
  *" debian "*|*" ubuntu "*) FAMILY=debian ;;
  *" fedora "*) [[ $ID == fedora ]] && FAMILY=fedora || FAMILY=rhel ;;
  *" rhel "*|*" centos "*) FAMILY=rhel ;;
esac
[[ -n $FAMILY ]] || die "distribution non prise en charge : ${PRETTY_NAME:-$ID}"
RHEL_MAJOR="${VERSION_ID%%.*}"

if [[ -z $PROXY ]]; then
  # Caddy n'est pas dans les dépôts officiels RHEL : nginx y est le choix naturel.
  [[ $FAMILY == rhel ]] && PROXY=nginx || PROXY=caddy
fi
[[ $PROXY == caddy || $PROXY == nginx ]] || die "--proxy accepte caddy ou nginx"
[[ $FAMILY == rhel && $PROXY == caddy ]] && die "Caddy n'est pas disponible dans les dépôts RHEL, utilisez --proxy nginx"

log "Système : ${PRETTY_NAME:-$ID} (famille $FAMILY), proxy : $PROXY, HTTPS : $PORT, API : 127.0.0.1:$API_PORT"

# --- Paquets ----------------------------------------------------------------

if [[ $FAMILY == debian ]]; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q
  apt-get install -y -q python3 python3-venv postgresql "$PROXY" rsync openssl curl ca-certificates xz-utils \
    nodejs npm iproute2
else
  if [[ $FAMILY == rhel && $RHEL_MAJOR == 9 ]]; then
    # RHEL 9 livre PostgreSQL 13 et Python 3.9 par défaut : on prend les versions récentes d'AppStream.
    dnf -y -q module reset postgresql >/dev/null
    dnf -y -q module enable postgresql:16
    PKGS="python3.12"
  else
    PKGS="python3"
  fi
  # curl-minimal, présent sur les images RHEL, entre en conflit avec le paquet curl : on garde celui en place.
  command -v curl >/dev/null || PKGS="$PKGS curl"
  # shellcheck disable=SC2086
  dnf -y -q install $PKGS postgresql-server postgresql "$PROXY" rsync openssl tar xz iproute \
    policycoreutils-python-utils nodejs npm
fi

# Les ports choisis ne doivent pas être pris par un autre programme
port_owner() { ss -Hltnp "sport = :$1" 2>/dev/null | sed -n 's/.*users:(("\([^"]*\)".*/\1/p' | head -1; }
owner="$(port_owner "$PORT")"
[[ -z $owner || $owner == caddy || $owner == nginx ]] || die "le port $PORT est déjà utilisé par $owner"
owner="$(port_owner "$API_PORT")"
[[ -z $owner || $owner == uvicorn || $owner == python* ]] || die "le port $API_PORT est déjà utilisé par $owner"

# --- Python 3.12 minimum ------------------------------------------------------------

PYTHON=""
for candidate in python3.14 python3.13 python3.12 python3; do
  if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
    PYTHON="$(command -v "$candidate")"; break
  fi
done
[[ -n $PYTHON ]] || die "Python 3.12 ou plus est introuvable."
log "Python : $("$PYTHON" --version)"

# --- Node.js pour construire le front ------------------------------------------------

NODE_BIN=""
if command -v node >/dev/null; then
  major="$(node -p 'process.versions.node.split(".")[0]')"
  (( major >= NODE_MIN_MAJOR )) && NODE_BIN="$(dirname "$(command -v node)")"
fi
if [[ -z $NODE_BIN ]]; then
  # Node officiel, vérifié par son empreinte SHA-256 publiée sur nodejs.org.
  case "$(uname -m)" in x86_64) arch=x64 ;; aarch64) arch=arm64 ;; *) die "architecture non prise en charge" ;; esac
  tarball="node-v${NODE_VERSION}-linux-${arch}.tar.xz"
  tmp="$(mktemp -d)"
  log "Node de la distribution trop ancien, téléchargement de Node ${NODE_VERSION}"
  curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/${tarball}" -o "$tmp/$tarball"
  curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/SHASUMS256.txt" -o "$tmp/SHASUMS256.txt"
  (cd "$tmp" && grep " ${tarball}\$" SHASUMS256.txt | sha256sum -c --quiet -) || die "empreinte de Node invalide"
  rm -rf "$PREFIX/node" && install -d "$PREFIX/node"
  tar -xJf "$tmp/$tarball" -C "$PREFIX/node" --strip-components=1
  rm -rf "$tmp"
  NODE_BIN="$PREFIX/node/bin"
fi
export PATH="$NODE_BIN:$PATH"
log "Node : $(node --version)"

# --- Compte de service et dossiers ----------------------------------------------------

id mindmapper >/dev/null 2>&1 || useradd --system --home-dir "$PREFIX" --no-create-home --shell /usr/sbin/nologin mindmapper
install -d -m 755 "$PREFIX"
install -d -o mindmapper -g mindmapper -m 750 /var/lib/mind-mapper
install -d -o postgres -g postgres -m 700 /var/backups/mind-mapper
install -d -o root -g mindmapper -m 750 "$ETC"

# --- PostgreSQL ---------------------------------------------------------------------

if [[ $FAMILY != debian ]]; then
  PGDATA=/var/lib/pgsql/data
  if [[ ! -f $PGDATA/PG_VERSION ]]; then
    log "Initialisation de PostgreSQL"
    postgresql-setup --initdb
    # Connexions TCP locales par mot de passe (scram) au lieu d'ident, attendu par l'application.
    sed -ri 's/^(host\s+all\s+all\s+(127\.0\.0\.1\/32|::1\/128)\s+)ident/\1scram-sha-256/' "$PGDATA/pg_hba.conf"
  fi
fi
systemctl enable --now postgresql
for _ in $(seq 1 30); do runuser -u postgres -- psql -tAc 'SELECT 1' >/dev/null 2>&1 && break; sleep 1; done

FIRST_INSTALL=0
if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='mindmapper'" | grep -q 1; then
  log "Création de la base"
  DBPWD="$(openssl rand -hex 24)"
  (cd / && runuser -u postgres -- psql -q -v ON_ERROR_STOP=1 -v pwd="'$DBPWD'" -f - ) < "$SRC/deploy/postgresql/01-base.sql"
  sed "s#CHANGER_MOI#$DBPWD#" "$SRC/deploy/mind-mapper.env.example" > "$ENV_FILE"
  FIRST_INSTALL=1
fi
[[ -f $ENV_FILE ]] || die "$ENV_FILE est absent alors que la base existe déjà. Recréez-le à partir de deploy/mind-mapper.env.example."

setenv() {  # met à jour ou ajoute une variable dans api.env
  local tmp
  tmp="$(mktemp)"
  grep -v "^$1=" "$ENV_FILE" > "$tmp" || true
  printf '%s=%s\n' "$1" "$2" >> "$tmp"
  cat "$tmp" > "$ENV_FILE"
  rm -f "$tmp"
}
setenv MM_PUBLIC_PORT "$PORT"
setenv MM_API_PORT "$API_PORT"
setenv MM_PROXY "$PROXY"
setenv MM_ALLOWED_ORIGINS "'[\"$PUBLIC_URL\"]'"
chown root:mindmapper "$ENV_FILE"
chmod 640 "$ENV_FILE"

# --- API ------------------------------------------------------------------------

log "Installation de l'API"
rsync -a --delete --exclude '.venv' --exclude '__pycache__' --exclude '*.egg-info' "$SRC/api/" "$PREFIX/api/"
[[ -x $PREFIX/venv/bin/python ]] || "$PYTHON" -m venv "$PREFIX/venv"
"$PREFIX/venv/bin/pip" install -q --upgrade pip
"$PREFIX/venv/bin/pip" install -q "$PREFIX/api"
rm -rf "$PREFIX"/api/*.egg-info "$PREFIX"/api/build

# shellcheck source=/dev/null
with_env() { (cd "$PREFIX/api" && set -a && . "$ENV_FILE" && set +a && "$@"); }
with_env "$PREFIX/venv/bin/alembic" upgrade head
if [[ $FIRST_INSTALL == 1 ]]; then
  (cd / && runuser -u postgres -- psql -q -v ON_ERROR_STOP=1 -f -) < "$SRC/deploy/postgresql/02-audit.sql"
fi

# Premier administrateur, avec un mot de passe provisoire (sans effet s'il en existe déjà un)
ADMIN_OUT="$(with_env "$PREFIX/venv/bin/python" -m app.cli bootstrap-admin "$ADMIN_EMAIL" "Administrateur")"
ADMIN_TEMP="$(sed -n 's/^ADMIN_TEMP_PASSWORD=//p' <<<"$ADMIN_OUT")"

# --- Front -----------------------------------------------------------------------

log "Construction du front"
rsync -a --delete --exclude node_modules --exclude dist "$SRC/web/" "$PREFIX/web/"
(cd "$PREFIX/web" && npm ci --no-audit --no-fund --loglevel=error && npm run build --silent)
rm -rf "$PREFIX/web/node_modules"

# Droits : code lisible par le service seulement, front lisible par le reverse proxy.
chown -R root:mindmapper "$PREFIX"
chmod -R u=rwX,g=rX,o= "$PREFIX"
chmod o+x "$PREFIX" "$PREFIX/web"
chmod -R o+rX "$PREFIX/web/dist"

# --- Reverse proxy ------------------------------------------------------------------

log "Configuration de $PROXY"
if [[ $PROXY == caddy ]]; then
  if [[ $PORT == 443 ]]; then SITE="$DOMAIN"; else SITE="$DOMAIN:$PORT"; fi
  sed "s#__SITE__#$SITE#; s#__API_PORT__#$API_PORT#" "$SRC/deploy/caddy/Caddyfile" > /etc/caddy/Caddyfile
  install -d -o caddy -g caddy /var/log/caddy
else
  CERT_DIR=/etc/ssl/mind-mapper
  install -d -m 755 "$CERT_DIR"
  if [[ ! -f $CERT_DIR/fullchain.pem ]]; then
    # Certificat autosigné provisoire : à remplacer par un certificat de votre PKI.
    openssl req -x509 -newkey rsa:3072 -nodes -days 825 -subj "/CN=$DOMAIN" \
      -addext "subjectAltName=DNS:$DOMAIN" \
      -keyout "$CERT_DIR/privkey.pem" -out "$CERT_DIR/fullchain.pem" 2>/dev/null
    chmod 600 "$CERT_DIR/privkey.pem"
  fi
  conf="$(sed "s#__DOMAIN__#$DOMAIN#g; s#__PORT__#$PORT#g; s#__API_PORT__#$API_PORT#g" "$SRC/deploy/nginx/mind-mapper.conf")"
  if [[ $PORT != 443 ]]; then conf="$(sed '/BEGIN-REDIRECT/,/END-REDIRECT/d' <<<"$conf")"; fi
  printf '%s\n' "$conf" > /etc/nginx/conf.d/mind-mapper.conf
  if [[ -L /etc/nginx/sites-enabled/default ]]; then rm -f /etc/nginx/sites-enabled/default; fi
  nginx -t -q
fi

# --- SELinux et pare-feu (RHEL, Fedora) -------------------------------------------------

if command -v selinuxenabled >/dev/null && selinuxenabled; then
  log "SELinux"
  setsebool -P httpd_can_network_connect 1          # proxy vers l'API locale
  semanage fcontext -a -t httpd_sys_content_t "$PREFIX/web/dist(/.*)?" 2>/dev/null \
    || semanage fcontext -m -t httpd_sys_content_t "$PREFIX/web/dist(/.*)?"
  restorecon -R "$PREFIX/web/dist"
  if [[ $PORT != 443 ]]; then
    semanage port -a -t http_port_t -p tcp "$PORT" 2>/dev/null || semanage port -m -t http_port_t -p tcp "$PORT"
  fi
fi

if command -v firewall-cmd >/dev/null && firewall-cmd --state >/dev/null 2>&1; then
  log "firewalld"
  if [[ $PORT == 443 ]]; then
    firewall-cmd -q --permanent --add-service=http --add-service=https
  else
    firewall-cmd -q --permanent --add-port="$PORT/tcp"
  fi
  firewall-cmd -q --reload
fi

# --- Services ---------------------------------------------------------------------

log "Services systemd"
install -m 644 "$SRC"/deploy/systemd/*.service "$SRC"/deploy/systemd/*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now mind-mapper-backup.timer
systemctl enable mind-mapper-api.service
systemctl restart mind-mapper-api.service
# Si l'on change de reverse proxy lors d'une mise à jour, l'ancien est arrêté pour libérer le port.
OTHER_PROXY=caddy; [[ $PROXY == caddy ]] && OTHER_PROXY=nginx
if systemctl list-unit-files "$OTHER_PROXY.service" >/dev/null 2>&1 && systemctl is-enabled -q "$OTHER_PROXY" 2>/dev/null; then
  systemctl disable --now "$OTHER_PROXY"
fi
systemctl enable "$PROXY"
systemctl restart "$PROXY"

for _ in $(seq 1 30); do curl -fsS "http://127.0.0.1:$API_PORT/api/health" >/dev/null 2>&1 && break; sleep 1; done
curl -fsS "http://127.0.0.1:$API_PORT/api/health" >/dev/null || die "l'API ne répond pas, voir : journalctl -u mind-mapper-api"

echo
echo "Installation terminée : $PUBLIC_URL"
if [[ -n $ADMIN_TEMP ]]; then
  printf '\n  Premier administrateur\n'
  printf '    Adresse      : %s\n' "$ADMIN_EMAIL"
  printf '    Mot de passe : %s   (provisoire, affiché une seule fois)\n\n' "$ADMIN_TEMP"
  printf '  Il devra être changé dès la première connexion.\n'
  printf "  Les autres comptes se créent ensuite dans l'onglet Comptes de l'interface.\n"
fi
