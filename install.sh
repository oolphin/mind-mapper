#!/usr/bin/env bash
# Mind Mapper - installation complète en un seul fichier.
# (c) 2026 Guy SOW / LAB-INF0 - contact@thetekitpro.fr
#
# Ce fichier contient tout : le code de l'API, l'interface déjà construite et toutes les
# configurations. Copiez-le seul sur le serveur, puis lancez-le en root :
#
#   sudo bash mind-mapper-install.sh
#
# Un assistant pose trois questions (nom DNS, port HTTPS, premier administrateur), vérifie
# que le port est libre, affiche un récapitulatif, puis installe tout seul. Rien n'est à
# préparer avant : paquets système, PostgreSQL, Python et son environnement virtuel, reverse
# proxy HTTPS, services. À la fin, un résumé donne l'adresse, l'identifiant et le mot de
# passe provisoire de l'administrateur. À sa première connexion, il choisit son mot de
# passe puis configure la double authentification.
#
# Sans question, pour un déploiement automatisé :
#   sudo bash mind-mapper-install.sh mindmapper.corp.local --port 8443 --admin-email admin@corp.local --yes
#   sudo MM_DOMAIN=mindmapper.corp.local MM_PORT=8443 bash mind-mapper-install.sh --yes
#
# Distributions prises en charge :
#   Debian 13, Ubuntu 24.04 et plus                       apt, Caddy par défaut
#   Fedora 44 et suivantes                                dnf, Caddy par défaut
#   RHEL 9 et 10, AlmaLinux, Rocky Linux, CentOS Stream   dnf, nginx par défaut
#
# Options (entre parenthèses, la variable d'environnement équivalente) :
#   NOM                nom DNS du serveur (MM_DOMAIN)
#   --port N           port HTTPS public ; défaut 443, ou le premier libre parmi 8443, 9443... (MM_PORT)
#   --api-port N       port local de l'API, sur 127.0.0.1 ; défaut 8000 ou suivant libre (MM_API_PORT)
#   --proxy NOM        caddy ou nginx, mémorisé pour les mises à jour (MM_PROXY)
#   --admin-email A    identifiant du premier administrateur, défaut admin@mind-map.local ;
#                      un domaine seul (corp.local) donne admin@corp.local (MM_ADMIN_EMAIL)
#   --admin-name N     nom affiché du premier administrateur, défaut Administrateur (MM_ADMIN_NAME)
#   --yes              aucune question : options, variables ou valeurs par défaut
#   --reset-admin      avec --admin-email : nouveau mot de passe provisoire pour cet administrateur
#   --uninstall        désinstalle proprement, après une dernière sauvegarde de la base ;
#                      la base et les sauvegardes sont gardées, sauf avec --purge
#   --version          affiche la version embarquée
#
# Relancer le fichier met l'application à jour sans rien redemander : nom, ports, comptes et
# données sont repris tels quels, la base est sauvegardée avant, et tout revient en arrière
# si une étape échoue. Une option passée sur la ligne de commande change le réglage voulu.
# Tant que l'administrateur ne s'est jamais connecté, chaque passage lui donne un nouveau
# mot de passe provisoire. Détail des opérations : /var/log/mind-mapper-install.log.
#
# Pour les développeurs, depuis le dépôt : ./install.sh --bundle dist/mind-mapper-install.sh
# fabrique ce fichier. Lancé directement depuis le dépôt, install.sh construit l'interface lui-même.
set -euo pipefail

BUNDLE_VERSION="dev"
PREFIX=/opt/mind-mapper
ETC=/etc/mind-mapper
ENV_FILE="$ETC/api.env"
SELF="$(readlink -f "${BASH_SOURCE[0]}")"
PAYLOAD_MARK="__MIND_MAPPER_PAYLOAD__"

log() { printf '\n== %s\n' "$*"; }
die() { printf 'Erreur : %s\n' "$*" >&2; exit 1; }

# =============================================================================
# Fabrication du fichier autonome (depuis le dépôt uniquement)
# =============================================================================

# Node.js n'est utile que pour construire l'interface quand le script est lancé
# depuis le dépôt. On prend celui du système s'il convient (Vite demande 20.19+
# ou 22.12+), sinon une version officielle est téléchargée dans un dossier
# temporaire, vérifiée par son empreinte, puis effacée en fin d'installation.
node_ok() {
  command -v node >/dev/null && command -v npm >/dev/null && node -e '
    const [a, b] = process.versions.node.split(".").map(Number);
    process.exit((a === 20 && b >= 19) || (a === 22 && b >= 12) || a >= 23 ? 0 : 1);' 2>/dev/null
}
ensure_node() {
  local dest=$1 arch mirror file
  node_ok && return 0
  case "$(uname -m)" in
    x86_64) arch=x64 ;;
    aarch64) arch=arm64 ;;
    *) die "architecture $(uname -m) non prise en charge pour Node.js : utilisez le fichier autonome" ;;
  esac
  mirror="${MM_NODE_MIRROR:-https://nodejs.org/dist/latest-v22.x}"
  log "Téléchargement de Node.js 22 (temporaire, pour construire l'interface)"
  curl -fsSL "$mirror/SHASUMS256.txt" -o "$dest/SHASUMS256.txt" || die "impossible de joindre $mirror"
  file="$(grep -oE "node-v[0-9.]+-linux-$arch\.tar\.gz" "$dest/SHASUMS256.txt" | head -1)"
  [[ -n $file ]] || die "archive Node.js introuvable sur $mirror"
  curl -fsSL "$mirror/$file" -o "$dest/$file" || die "téléchargement de $file impossible"
  (cd "$dest" && grep " $file\$" SHASUMS256.txt | sha256sum -c --quiet -) || die "empreinte de $file incorrecte"
  mkdir -p "$dest/node"
  tar -xzf "$dest/$file" -C "$dest/node" --strip-components=1
  export PATH="$dest/node/bin:$PATH"
  node_ok || die "Node.js téléchargé inutilisable"
}

# Construit l'interface dans une copie temporaire, pour ne laisser ni
# node_modules ni fichiers appartenant à root dans le dépôt.
build_web() {
  local repo=$1 dest=$2
  ensure_node "$dest"
  log "Construction de l'interface (Node $(node --version))"
  mkdir -p "$dest/web"
  tar -C "$repo/web" --exclude ./node_modules --exclude ./dist -cf - . | tar -C "$dest/web" -xf -
  (cd "$dest/web" && npm ci --no-audit --no-fund --loglevel=error && npm run build --silent) \
    || die "la construction de l'interface a échoué"
}

# Prépare l'application (API et interface construite) dans $1/app ; affiche la version.
stage_app() {
  local stage=$1 repo
  repo="$(dirname "$SELF")"
  [[ -d $repo/api && -d $repo/web ]] || die "la fabrication se lance depuis la racine du dépôt"
  build_web "$repo" "$stage" >&2
  mkdir -p "$stage/app/web" "$stage/app/api"
  tar -C "$repo/api" --exclude '.venv' --exclude '__pycache__' --exclude '*.egg-info' --exclude '.pytest_cache' \
    --exclude '.ruff_cache' --exclude './tests' --exclude '*.db' -cf - . | tar -C "$stage/app/api" -xf -
  cp -r "$stage/web/dist" "$stage/app/web/dist"
  git -C "$repo" describe --tags --always --dirty 2>/dev/null || date +%Y%m%d
}

script_head() {  # le script lui-même, version renseignée, sans contenu embarqué
  sed "s/^BUNDLE_VERSION=\"dev\"$/BUNDLE_VERSION=\"$1\"/" "$SELF" | sed "/^${PAYLOAD_MARK}.*\$/,\$d"
}

finish_bundle() {
  chmod 755 "$1"
  ( cd "$(dirname "$1")" && sha256sum "$(basename "$1")" > "$(basename "$1").sha256" )
  echo "Fichier prêt : $1 ($(du -h "$1" | cut -f1)), empreinte dans $1.sha256"
}

bundle() {
  local out="$1" version stage
  stage="$(mktemp -d)"
  trap 'rm -rf "$stage"' RETURN
  version="$(stage_app "$stage")"
  log "Assemblage de $out (version $version)"
  mkdir -p "$(dirname "$out")"
  {
    script_head "$version"
    echo "$PAYLOAD_MARK"
    tar -C "$stage/app" --owner=0 --group=0 --numeric-owner -czf - . | base64 -w 76
  } > "$out"
  finish_bundle "$out"
}

# =============================================================================
# Options
# =============================================================================

DOMAIN="" PROXY="" PORT="" API_PORT="" ADMIN_EMAIL="" ADMIN_NAME="" ASSUME_YES=0 RESET_ADMIN=0 UNINSTALL=0 PURGE=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --bundle) bundle "${2:?--bundle attend un chemin de sortie}"; exit 0 ;;
    --version) echo "Mind Mapper $BUNDLE_VERSION"; exit 0 ;;
    --port) PORT="${2:-}"; shift 2 ;;
    --api-port) API_PORT="${2:-}"; shift 2 ;;
    --proxy) PROXY="${2:-}"; shift 2 ;;
    --admin-email) ADMIN_EMAIL="${2:-}"; shift 2 ;;
    --admin-name) ADMIN_NAME="${2:-}"; shift 2 ;;
    --yes|-y) ASSUME_YES=1; shift ;;
    --reset-admin) RESET_ADMIN=1; shift ;;
    --uninstall) UNINSTALL=1; shift ;;
    --purge) PURGE=1; shift ;;
    -h|--help) sed -n '2,/^set -euo pipefail$/p' "$SELF" | sed '$d'; exit 0 ;;
    -*) die "option inconnue : $1" ;;
    *) DOMAIN="$1"; shift ;;
  esac
done
[[ $EUID -eq 0 ]] || die "le script doit être lancé en root (sudo bash $0)."
if [[ $PURGE == 1 && $UNINSTALL == 0 ]]; then die "--purge s'utilise avec --uninstall"; fi

# =============================================================================
# Désinstallation
# =============================================================================

uninstall() {
  local proxy port url pghost pgport stamp final="" answer unit p
  env_val() { [[ -f $ENV_FILE ]] && sed -n "s/^$1=//p" "$ENV_FILE" | tail -1 | tr -d "'\""; return 0; }
  proxy="$(env_val MM_PROXY)"
  port="$(env_val MM_PUBLIC_PORT)"
  url="$(env_val MM_DATABASE_URL)"
  pghost="$(sed -n 's/.*[?&]host=\([^&]*\).*/\1/p' <<<"$url")"
  pgport="$(sed -n 's/.*[?&]port=\([0-9]*\).*/\1/p' <<<"$url")"
  [[ -n $pghost ]] && export PGHOST=$pghost
  [[ -n $pgport ]] && export PGPORT=$pgport

  if [[ $ASSUME_YES == 0 && -t 0 ]]; then
    echo "Mind Mapper va être désinstallé de ce serveur."
    if [[ $PURGE == 0 ]]; then
      read -r -p "Supprimer aussi la base de données et les sauvegardes ? [o/N] : " answer
      [[ $answer =~ ^[oOyY] ]] && PURGE=1
    fi
    if [[ $PURGE == 1 ]]; then
      echo "La base et les sauvegardes seront supprimées (une dernière sauvegarde est gardée dans /root)."
    else
      echo "La base, les sauvegardes et /etc/mind-mapper/api.env seront gardés pour une réinstallation."
    fi
    read -r -p "Confirmer la désinstallation ? [o/N] : " answer
    [[ $answer =~ ^[oOyY] ]] || die "désinstallation annulée"
  fi

  stamp="$(date +%Y%m%d-%H%M%S)"
  if (cd / && runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname='mindmapper'" 2>/dev/null | grep -q 1); then
    log "Dernière sauvegarde de la base"
    final="/root/mind-mapper-derniere-sauvegarde-$stamp.dump"
    (cd / && runuser -u postgres -- pg_dump --format=custom mindmapper) > "$final"
    chmod 600 "$final"
    echo "Sauvegarde : $final"
  fi

  log "Arrêt des services"
  for unit in mind-mapper-api.service mind-mapper-backup.timer mind-mapper-backup.service \
              mind-mapper-tls.path mind-mapper-tls.service \
              mind-mapper-journaux.path mind-mapper-journaux.service; do
    systemctl disable -q --now "$unit" 2>/dev/null || true
    rm -f "/etc/systemd/system/$unit"
  done
  systemctl daemon-reload

  log "Reverse proxy"
  rm -f /etc/nginx/conf.d/mind-mapper.conf /etc/nginx/mind-mapper-tls.conf /etc/caddy/mind-mapper-tls.caddy
  rm -f /etc/sysctl.d/60-mind-mapper-ping.conf
  rm -f /usr/sbin/mind-mapper-secours /usr/local/sbin/mind-mapper-secours
  if [[ -f /etc/nginx/.mind-mapper-site-defaut-retire ]]; then
    [[ -f /etc/nginx/sites-available/default ]] && ln -sf ../sites-available/default /etc/nginx/sites-enabled/default
    rm -f /etc/nginx/.mind-mapper-site-defaut-retire
  fi
  if [[ -f /etc/caddy/Caddyfile.avant-mind-mapper ]]; then
    mv -f /etc/caddy/Caddyfile.avant-mind-mapper /etc/caddy/Caddyfile
  elif [[ -f /etc/caddy/Caddyfile ]] && grep -q "installation de Mind Mapper" /etc/caddy/Caddyfile; then
    printf '# Caddyfile vide : Mind Mapper a été désinstallé.\n' > /etc/caddy/Caddyfile
    systemctl disable -q --now caddy 2>/dev/null || true
  fi
  for p in caddy nginx; do
    if systemctl is-active -q "$p" 2>/dev/null; then systemctl reload "$p" 2>/dev/null || systemctl restart "$p" || true; fi
  done

  if command -v selinuxenabled >/dev/null && selinuxenabled; then
    log "SELinux"
    semanage fcontext -d "$PREFIX/web/dist(/.*)?" 2>/dev/null || true
    if [[ -n $port && $port != 443 ]]; then semanage port -d -t http_port_t -p tcp "$port" 2>/dev/null || true; fi
  fi
  if command -v firewall-cmd >/dev/null && firewall-cmd --state >/dev/null 2>&1 && [[ -n $port && $port != 443 ]]; then
    log "firewalld"
    firewall-cmd -q --permanent --remove-port="$port/tcp" 2>/dev/null || true
    firewall-cmd -q --reload
  fi

  log "Fichiers"
  rm -rf "$PREFIX" /var/lib/mind-mapper /var/lib/mind-mapper-precedent /etc/ssl/mind-mapper /var/tmp/mind-mapper-install.*
  if [[ $PURGE == 1 ]]; then
    log "Base de données"
    (cd / && runuser -u postgres -- psql -q -c "DROP DATABASE IF EXISTS mindmapper" -c "DROP ROLE IF EXISTS mindmapper") || true
    rm -rf /var/backups/mind-mapper "$ETC"
  fi
  userdel mindmapper 2>/dev/null || true

  echo
  echo "Mind Mapper est désinstallé."
  if [[ $PURGE == 1 ]]; then
    echo "  Base et sauvegardes supprimées.${final:+ Dernière sauvegarde gardée : $final}"
  else
    echo "  Gardés pour une réinstallation : la base mindmapper, /var/backups/mind-mapper et $ENV_FILE."
    echo "  Pour tout supprimer : sudo bash $(basename "$SELF") --uninstall --purge"
  fi
  echo "  PostgreSQL, $proxy et les autres paquets système restent installés : d'autres services peuvent s'en servir."
  exit 0
}

if [[ $UNINSTALL == 1 ]]; then uninstall; fi

# =============================================================================
# Assistant : paramètres
# =============================================================================
# Installation neuve : quelques questions (nom DNS, port HTTPS, premier administrateur),
# un récapitulatif, puis tout le reste se fait seul. Mise à jour ou réinstallation : aucune
# question, les réglages en place sont repris tels quels (une option les change toujours).
# Sans terminal, ou avec --yes, les valeurs viennent des options, des variables MM_* ou des
# valeurs par défaut.

saved() { [[ -f $ENV_FILE ]] && sed -n "s/^$1=//p" "$ENV_FILE" | tail -1 | tr -d "'\""; return 0; }

# Couleurs et mise en forme, seulement sur un vrai terminal (rien dans les journaux).
if [[ -t 1 && -z ${NO_COLOR:-} ]]; then
  B=$'\e[1m' D=$'\e[2m' G=$'\e[32m' Y=$'\e[33m' C=$'\e[36m' R=$'\e[31m' N=$'\e[0m'
else
  B="" D="" G="" Y="" C="" R="" N=""
fi
INTERACTIVE=0
[[ $ASSUME_YES == 0 && -t 0 ]] && INTERACTIVE=1
warn() { printf '  %s!%s %s\n' "$Y" "$N" "$*"; }
rule() { printf '  %s%s%s\n' "$D" "────────────────────────────────────────────────────────────" "$N"; }

ask() {  # ask VARIABLE "question" défaut
  local var=$1 question=$2 default=$3 answer
  if [[ $INTERACTIVE == 1 ]]; then
    read -r -p "  $question ${D}[$default]${N} : " answer
    printf -v "$var" '%s' "${answer:-$default}"
  else
    printf -v "$var" '%s' "$default"
  fi
}

# Programme qui écoute sur un port TCP, vide si le port est libre. Fonctionne avant
# l'installation des paquets : sans « ss », on lit /proc directement.
port_owner() {
  local port=$1 line name hex inode fd pid
  if command -v ss >/dev/null; then
    line="$(ss -Hltnp "sport = :$port" 2>/dev/null | head -1)"
    [[ -z $line ]] && return 0
    name="$(sed -n 's/.*users:(("\([^"]*\)".*/\1/p' <<<"$line")"
    echo "${name:-un programme inconnu}"
    return 0
  fi
  hex="$(printf '%04X' "$port")"
  inode="$(awk -v h="$hex" 'FNR > 1 && $4 == "0A" && toupper(substr($2, length($2) - 3)) == h { print $10; exit }' \
    /proc/net/tcp /proc/net/tcp6 2>/dev/null)"
  [[ -z $inode ]] && return 0
  for fd in /proc/[0-9]*/fd/*; do
    if [[ "$(readlink "$fd" 2>/dev/null)" == "socket:[$inode]" ]]; then
      pid="${fd#/proc/}"; pid="${pid%%/*}"
      cat "/proc/$pid/comm" 2>/dev/null && return 0
    fi
  done
  echo "un programme inconnu"
}
valid_port() { [[ $1 =~ ^[0-9]+$ ]] && (( $1 >= 1 && $1 <= 65535 )); }
# Raison pour laquelle un port HTTPS ne convient pas, vide s'il convient. Le reverse proxy
# (caddy ou nginx) est reconfiguré par l'installation : ses ports comptent comme libres.
https_port_problem() {
  local port=$1 owner
  valid_port "$port" || { echo "ce n'est pas un numéro de port (1 à 65535)"; return 0; }
  [[ $port != 80 ]] || { echo "le port 80 sert à la redirection vers HTTPS"; return 0; }
  owner="$(port_owner "$port")"
  [[ -z $owner || $owner == caddy || $owner == nginx ]] || { echo "il est déjà utilisé par $owner"; return 0; }
  if [[ $port == 443 ]]; then
    # Sur 443, le port 80 sert à rediriger vers HTTPS : il doit être libre aussi.
    owner="$(port_owner 80)"
    [[ -z $owner || $owner == caddy || $owner == nginx ]] || echo "le port 80, qui redirige vers HTTPS, est déjà utilisé par $owner"
  fi
  return 0
}
api_port_free() {
  local owner
  owner="$(port_owner "$1")"
  [[ -z $owner || $owner == uvicorn || $owner == python* ]]
}
first_free_https() {
  local p
  for p in 443 8443 9443 10443 11443; do [[ -z "$(https_port_problem "$p")" ]] && { echo "$p"; return 0; }; done
  echo 443
}
first_free_api() {
  local p
  for p in $(seq 8000 8099); do api_port_free "$p" && [[ $p != "$PORT" ]] && { echo "$p"; return 0; }; done
  echo 8000
}
# Un nom de domaine seul (mind-map.local) donne admin@mind-map.local.
admin_from() { if [[ $1 == *@* ]]; then echo "${1,,}"; else echo "admin@${1,,}"; fi; }

# Variables d'environnement, pour un déploiement automatisé (Ansible, cloud-init...).
DOMAIN="${DOMAIN:-${MM_DOMAIN:-}}"
PORT="${PORT:-${MM_PORT:-}}"
API_PORT="${API_PORT:-${MM_API_PORT:-}}"
PROXY="${PROXY:-${MM_PROXY:-}}"
ADMIN_EMAIL="${ADMIN_EMAIL:-${MM_ADMIN_EMAIL:-}}"
ADMIN_NAME="${ADMIN_NAME:-${MM_ADMIN_NAME:-}}"

UPDATE=0
[[ -f $ENV_FILE ]] && UPDATE=1
[[ -z $PROXY ]] && PROXY="$(saved MM_PROXY)"

printf '\n  %sMind Mapper %s%s\n' "$B" "$BUNDLE_VERSION" "$N"
if [[ $UPDATE == 1 ]]; then
  # Mise à jour ou réinstallation sur une base gardée : rien n'est redemandé.
  DOMAIN="${DOMAIN:-$(saved MM_DOMAIN)}"
  PORT="${PORT:-$(saved MM_PUBLIC_PORT)}"
  API_PORT="${API_PORT:-$(saved MM_API_PORT)}"
  if [[ -f $PREFIX/VERSION ]]; then
    printf '  Installation existante (version %s) : mise à jour, réglages et données conservés.\n' "$(cat "$PREFIX/VERSION")"
  else
    printf '  Configuration précédente trouvée dans %s : réinstallation avec les mêmes réglages.\n' "$ENV_FILE"
  fi
  DOMAIN="${DOMAIN:-$(hostname -f 2>/dev/null || cat /proc/sys/kernel/hostname)}"
  PORT="${PORT:-443}"
  API_PORT="${API_PORT:-8000}"
  ADMIN_NAME="${ADMIN_NAME:-Administrateur}"
  [[ -z $ADMIN_EMAIL ]] || ADMIN_EMAIL="$(admin_from "$ADMIN_EMAIL")"
elif [[ $INTERACTIVE == 1 ]]; then
  printf "  Assistant d'installation. Trois questions, puis tout s'installe seul, en quelques minutes.\n"
  printf '  %sEntrée garde la valeur proposée entre crochets.%s\n\n' "$D" "$N"
  while true; do
    if [[ -z $DOMAIN || ${asked_domain:-0} == 1 ]]; then
      asked_domain=1
      printf '  %s1/3%s  Nom DNS par lequel les utilisateurs joindront le serveur\n' "$C" "$N"
      ask DOMAIN "Nom DNS" "${DOMAIN:-$(hostname -f 2>/dev/null || cat /proc/sys/kernel/hostname)}"
      until [[ $DOMAIN =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]]; do
        printf '  %sNom invalide%s : lettres, chiffres, points et tirets seulement.\n' "$R" "$N"
        DOMAIN=""; ask DOMAIN "Nom DNS" "$(hostname -f 2>/dev/null || cat /proc/sys/kernel/hostname)"
      done
      echo
    fi
    if [[ -z $PORT || ${asked_port:-0} == 1 ]]; then
      asked_port=1
      printf "  %s2/3%s  Port d'écoute HTTPS %s(443 : adresse sans numéro de port)%s\n" "$C" "$N" "$D" "$N"
      suggestion="${PORT:-$(first_free_https)}"
      [[ -n "$(https_port_problem "$suggestion")" ]] && suggestion="$(first_free_https)"
      [[ $suggestion != 443 && -n "$(https_port_problem 443)" ]] && printf '  %sLe port 443 est pris : %s.%s\n' "$D" "$(https_port_problem 443)" "$N"
      PORT=""; ask PORT "Port HTTPS" "$suggestion"
      while problem="$(https_port_problem "$PORT")" && [[ -n $problem ]]; do
        printf '  %sPort %s refusé%s : %s.\n' "$R" "$PORT" "$N" "$problem"
        PORT=""; ask PORT "Port HTTPS" "$(first_free_https)"
      done
      printf '  %s✓ port %s libre%s\n\n' "$G" "$PORT" "$N"
    fi
    if [[ -z $ADMIN_EMAIL || ${asked_admin:-0} == 1 ]]; then
      asked_admin=1
      printf "  %s3/3%s  Premier administrateur %s(un nom de domaine seul suffit : admin@ est ajouté)%s\n" "$C" "$N" "$D" "$N"
      prev="${ADMIN_EMAIL:-admin@mind-map.local}"; ADMIN_EMAIL=""
      ask ADMIN_EMAIL "Identifiant" "$prev"
      ADMIN_EMAIL="$(admin_from "$ADMIN_EMAIL")"
      until [[ $ADMIN_EMAIL =~ ^[a-z0-9._%+-]+@[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]]; do
        printf "  %sIdentifiant invalide%s : il a la forme d'une adresse, par exemple admin@mind-map.local.\n" "$R" "$N"
        ADMIN_EMAIL=""; ask ADMIN_EMAIL "Identifiant" "admin@mind-map.local"
        ADMIN_EMAIL="$(admin_from "$ADMIN_EMAIL")"
      done
      prev="${ADMIN_NAME:-Administrateur}"; ADMIN_NAME=""
      ask ADMIN_NAME "Nom affiché" "$prev"
      echo
    fi
    [[ $PORT == 443 ]] && url="https://$DOMAIN" || url="https://$DOMAIN:$PORT"
    rule
    printf '  Adresse          %s%s%s\n' "$B" "$url" "$N"
    printf '  Administrateur   %s (%s)\n' "$ADMIN_EMAIL" "$ADMIN_NAME"
    printf '  Mot de passe     provisoire, généré et affiché à la fin\n'
    printf '  Première connexion : nouveau mot de passe puis double authentification\n'
    rule
    read -r -p "  Lancer l'installation ? [O/n] : " answer
    [[ -z $answer || $answer =~ ^[oOyY] ]] && break
    # Réponse non : on repose les trois questions avec les réponses données en valeurs par défaut.
    asked_domain=1 asked_port=1 asked_admin=1
    echo
  done
else
  # Sans terminal ou avec --yes : options, variables MM_* ou valeurs par défaut.
  DOMAIN="${DOMAIN:-$(hostname -f 2>/dev/null || cat /proc/sys/kernel/hostname)}"
  PORT="${PORT:-$(first_free_https)}"
  ADMIN_EMAIL="$(admin_from "${ADMIN_EMAIL:-admin@mind-map.local}")"
  ADMIN_NAME="${ADMIN_NAME:-Administrateur}"
fi
[[ -n $API_PORT ]] || API_PORT="$(first_free_api)"

[[ $DOMAIN =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] || die "nom de domaine invalide : $DOMAIN"
DOMAIN="${DOMAIN,,}"
valid_port "$PORT" || die "port HTTPS invalide : $PORT"
valid_port "$API_PORT" || die "port de l'API invalide : $API_PORT"
[[ $PORT != "$API_PORT" ]] || die "le port HTTPS et le port de l'API doivent être différents"
problem="$(https_port_problem "$PORT")"
[[ -z $problem ]] || die "port HTTPS $PORT impossible : $problem. Choisissez-en un autre avec --port"
api_port_free "$API_PORT" || die "le port $API_PORT de l'API est déjà utilisé par $(port_owner "$API_PORT") : choisissez-en un autre avec --api-port"
if [[ $RESET_ADMIN == 1 && -z $ADMIN_EMAIL ]]; then die "--reset-admin demande --admin-email"; fi
if [[ -n $ADMIN_EMAIL ]]; then
  [[ $ADMIN_EMAIL =~ ^[^@[:space:]]+@[^@[:space:]]+$ ]] || die "identifiant invalide : $ADMIN_EMAIL"
fi
ADMIN_NAME="${ADMIN_NAME:-Administrateur}"

if [[ $PORT == 443 ]]; then PUBLIC_URL="https://$DOMAIN"; else PUBLIC_URL="https://$DOMAIN:$PORT"; fi
# =============================================================================
# Distribution
# =============================================================================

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

# Paquets système nécessaires, avec le reverse proxy choisi.
# Pango, HarfBuzz et les polices DejaVu servent au rapport PDF (WeasyPrint).
package_list() {  # package_list proxy
  if [[ $FAMILY == debian ]]; then
    echo "python3 python3-venv postgresql $1 rsync openssl curl ca-certificates iproute2 tar gzip" \
      "libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core"
  else
    local py=python3
    [[ $FAMILY == rhel && $RHEL_MAJOR == 9 ]] && py=python3.12
    echo "$py postgresql-server postgresql $1 rsync openssl iproute tar gzip policycoreutils-python-utils" \
      "pango harfbuzz dejavu-sans-fonts dejavu-sans-mono-fonts"
  fi
}
# =============================================================================
# Vérification du serveur
# =============================================================================

INSTALL_LOG=/var/log/mind-mapper-install.log
( umask 077; printf '\n===== %s : Mind Mapper %s =====\n' "$(date '+%F %T')" "$BUNDLE_VERSION" >> "$INSTALL_LOG" )
TOTAL_STEPS=7
step() { printf '\n%s[%s/%s]%s %s%s%s\n' "$C" "$1" "$TOTAL_STEPS" "$N" "$B" "$2" "$N"; }
ok() { printf '  %s✓%s %s\n' "$G" "$N" "$*"; }
log() { printf '  · %s\n' "$*"; }
# quiet "ce qui est fait" COMMANDE... : sortie dans le journal, affichée seulement en cas d'échec.
quiet() {
  local what=$1; shift
  if ! "$@" >>"$INSTALL_LOG" 2>&1; then
    printf '\n%s--- Dernières lignes du journal %s ---%s\n' "$R" "$INSTALL_LOG" "$N" >&2
    tail -n 30 "$INSTALL_LOG" >&2
    die "échec de $what (journal complet : $INSTALL_LOG)"
  fi
}

step 1 "Vérification du serveur"
[[ -d /run/systemd/system ]] || die "systemd n'est pas actif : Mind Mapper s'installe comme service systemd (serveur ou machine virtuelle, pas un conteneur simple)."
free_mb() { df -Pm "$1" 2>/dev/null | awk 'NR == 2 { print $4 }'; }
for spec in "/var/tmp:300" "/opt:500" "/var/lib:500"; do
  dir="${spec%%:*}" need="${spec##*:}"
  mb="$(free_mb "$dir")"
  [[ -z $mb ]] || (( mb >= need )) || die "place insuffisante dans $dir : $mb Mo libres, il en faut environ $need."
done
CLOCK_WARN=0
if [[ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" == no ]]; then
  CLOCK_WARN=1
  warn "l'horloge n'est pas synchronisée (NTP) : les codes de double authentification dépendent de l'heure exacte."
fi
ok "${PRETTY_NAME:-$ID}, reverse proxy $PROXY, HTTPS sur le port $PORT, API sur 127.0.0.1:$API_PORT"

# =============================================================================
# Contenu embarqué
# =============================================================================

WORK="$(mktemp -d /var/tmp/mind-mapper-install.XXXXXX)"
UPGRADE_STARTED=0
on_exit() {
  local rc=$?
  if [[ $rc != 0 && $UPGRADE_STARTED == 1 ]]; then rollback || true; fi
  rm -rf "$WORK"
  exit "$rc"
}
trap on_exit EXIT
SRC=""
payload_line() { grep -a -n -m1 -x "$1" "$SELF" | cut -d: -f1; }
if line="$(payload_line "$PAYLOAD_MARK")" && [[ -n $line ]]; then
  tail -n +"$((line + 1))" "$SELF" | base64 -d | tar -xzf - -C "$WORK" || die "contenu embarqué illisible, fichier incomplet ?"
  SRC="$WORK"
fi

# =============================================================================
# Paquets
# =============================================================================
# Tout ce dont l'application a besoin est installé ici, y compris l'environnement Python
# complet (python3-venv sur Debian/Ubuntu) : rien n'est à préparer à la main avant.
# Les sorties des gestionnaires de paquets vont dans le journal d'installation ; en cas
# d'échec, ses dernières lignes sont affichées.

APT_UPDATED=0
# pkg_install PAQUET... : installe ce qui manque, depuis les dépôts de la distribution.
pkg_install() {
  if [[ $FAMILY == debian ]]; then
    export DEBIAN_FRONTEND=noninteractive
    # Sur un serveur tout juste installé, les mises à jour automatiques tiennent souvent le
    # verrou d'apt : on attend qu'elles finissent au lieu d'échouer.
    local apt=(apt-get -o DPkg::Lock::Timeout=600)
    if [[ $APT_UPDATED == 0 ]]; then "${apt[@]}" update -q || return 1; APT_UPDATED=1; fi
    "${apt[@]}" install -y -q "$@"
  else
    dnf -y -q install "$@"
  fi
}

step 2 "Paquets système"
if [[ $FAMILY == rhel && $RHEL_MAJOR == 9 ]]; then
  # RHEL 9 livre PostgreSQL 13 et Python 3.9 par défaut : on prend les versions récentes d'AppStream.
  quiet "le choix de PostgreSQL 16" dnf -y -q module reset postgresql
  quiet "le choix de PostgreSQL 16" dnf -y -q module enable postgresql:16
fi
# curl-minimal, présent sur les images RHEL, entre en conflit avec le paquet curl : on garde celui en place.
EXTRA=()
[[ $FAMILY != debian ]] && ! command -v curl >/dev/null && EXTRA=(curl)
# shellcheck disable=SC2046
quiet "l'installation des paquets système" pkg_install $(package_list "$PROXY") "${EXTRA[@]}"
ok "PostgreSQL, $PROXY, Python et outils système en place"

# =============================================================================
# Environnement Python
# =============================================================================
# On retient le premier Python 3.12 ou plus capable de créer un environnement virtuel avec
# pip : un essai réel, dans un dossier temporaire, plutôt qu'une supposition. Sur Debian et
# Ubuntu, s'il manque le paquet venv de la version trouvée (python3.13-venv, par exemple),
# il est installé, puis l'essai est refait.

step 3 "Environnement Python"
py_recent() { "$1" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; }
py_version() { "$1" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")'; }
venv_works() {
  rm -rf "$WORK/venv-essai"
  "$1" -m venv "$WORK/venv-essai" >>"$INSTALL_LOG" 2>&1 \
    && "$WORK/venv-essai/bin/python" -m pip --version >>"$INSTALL_LOG" 2>&1
  local rc=$?
  rm -rf "$WORK/venv-essai"
  return $rc
}
PY_CANDIDATES=()
for candidate in python3.14 python3.13 python3.12 python3; do
  command -v "$candidate" >/dev/null && py_recent "$candidate" && PY_CANDIDATES+=("$(command -v "$candidate")")
done
(( ${#PY_CANDIDATES[@]} )) || die "Python 3.12 ou plus est introuvable après l'installation des paquets."
find_python() {
  local c
  for c in "${PY_CANDIDATES[@]}"; do venv_works "$c" && { echo "$c"; return 0; }; done
  return 1
}
if ! PYTHON="$(find_python)"; then
  extra=()
  for c in "${PY_CANDIDATES[@]}"; do
    v="$(py_version "$c")"
    if [[ $FAMILY == debian ]]; then extra+=("python$v-venv"); else extra+=("python$v-pip"); fi
  done
  log "Modules venv/pip manquants : installation de ${extra[*]}"
  for p in "${extra[@]}"; do pkg_install "$p" >>"$INSTALL_LOG" 2>&1 || true; done
  PYTHON="$(find_python)" || {
    tail -n 20 "$INSTALL_LOG" >&2
    die "impossible de créer un environnement Python avec ${PY_CANDIDATES[*]} (paquets essayés : ${extra[*]}). Journal : $INSTALL_LOG"
  }
fi

# L'environnement de l'application est refait s'il est absent, incomplet (pip manquant après
# une installation interrompue) ou bâti sur une autre version de Python (mise à niveau de la
# distribution) ; sinon il est gardé et seulement mis à jour.
venv_healthy() {
  [[ -x $PREFIX/venv/bin/python ]] && py_recent "$PREFIX/venv/bin/python" \
    && [[ "$(py_version "$PREFIX/venv/bin/python")" == "$(py_version "$PYTHON")" ]] \
    && "$PREFIX/venv/bin/python" -m pip --version >/dev/null 2>&1
}
install -d -m 755 "$PREFIX"
if venv_healthy; then
  ok "environnement existant gardé ($("$PREFIX/venv/bin/python" --version))"
else
  [[ -e $PREFIX/venv ]] && log "Environnement Python incomplet ou d'une autre version : il est refait"
  rm -rf "$PREFIX/venv"
  quiet "la création de l'environnement Python" "$PYTHON" -m venv "$PREFIX/venv"
  ok "environnement créé dans $PREFIX/venv ($("$PYTHON" --version))"
fi

# Lancé depuis le dépôt (pas de contenu embarqué) : l'interface est construite ici,
# maintenant que les paquets sont en place.
if [[ -z $SRC ]]; then
  REPO="$(dirname "$SELF")"
  [[ -d $REPO/api && -d $REPO/web ]] || die "fichier incomplet : ni contenu embarqué ni dépôt à côté du script"
  build_web "$REPO" "$WORK"
  mkdir -p "$WORK/api"
  tar -C "$REPO/api" --exclude ./.venv --exclude ./tests --exclude '__pycache__' --exclude '*.db' -cf - . | tar -C "$WORK/api" -xf -
  SRC="$WORK"
fi
[[ -f $SRC/api/pyproject.toml && -f $SRC/web/dist/index.html ]] || die "contenu de l'application introuvable"

# =============================================================================
# Compte de service, dossiers, PostgreSQL
# =============================================================================

step 4 "Base de données"

id mindmapper >/dev/null 2>&1 || useradd --system --home-dir "$PREFIX" --no-create-home --shell /usr/sbin/nologin mindmapper

# Vérifications automatiques : le ping part d'une socket ICMP sans privilège. Le noyau ne l'autorise
# qu'aux groupes compris dans net.ipv4.ping_group_range : on y fait entrer celui du service si besoin.
mm_gid="$(id -g mindmapper)"
if read -r ping_lo ping_hi < /proc/sys/net/ipv4/ping_group_range 2>/dev/null \
   && ! (( ping_lo <= mm_gid && mm_gid <= ping_hi )); then
  if (( ping_lo > ping_hi )); then ping_lo=$mm_gid; ping_hi=$mm_gid
  else (( mm_gid < ping_lo )) && ping_lo=$mm_gid; (( mm_gid > ping_hi )) && ping_hi=$mm_gid
  fi
  printf '# Mind Mapper : ping des vérifications automatiques (socket ICMP sans privilège)\nnet.ipv4.ping_group_range = %s %s\n' \
    "$ping_lo" "$ping_hi" > /etc/sysctl.d/60-mind-mapper-ping.conf
  sysctl -q -w "net.ipv4.ping_group_range=$ping_lo $ping_hi" 2>/dev/null \
    || warn "ping_group_range non modifiable ici : les vérifications par ping seront refusées, les autres marchent"
fi
install -d -m 755 "$PREFIX"
# Dossier d'état à root : le compte du service n'écrit que dans ses sous-dossiers. Il ne peut
# donc pas remplacer tls/ ou journaux/ par un lien vers un dossier système que les services
# root (certificats, journaux) traiteraient ensuite.
install -d -o root -g mindmapper -m 750 /var/lib/mind-mapper
install -d -o mindmapper -g mindmapper -m 700 /var/lib/mind-mapper/cache
install -d -o postgres -g postgres -m 700 /var/backups/mind-mapper
install -d -o root -g mindmapper -m 750 "$ETC"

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
# Le serveur peut être réglé sur un autre port que 5432 ou sans écoute TCP :
# on le repère par son socket local, puis toutes les commandes l'utilisent.
find_pg_socket() {
  local d f
  for d in /run/postgresql /var/run/postgresql /tmp; do
    [[ -S $d/.s.PGSQL.5432 ]] && { echo "$d 5432"; return 0; }
  done
  for d in /run/postgresql /var/run/postgresql /tmp; do
    for f in "$d"/.s.PGSQL.*; do
      [[ -S $f && $f != *.lock ]] && { echo "$d ${f##*.}"; return 0; }
    done
  done
  return 1
}
pg_ready=0
for _ in $(seq 1 60); do
  if found="$(find_pg_socket)"; then
    read -r PGHOST PGPORT <<<"$found"
    export PGHOST PGPORT
    (cd / && runuser -u postgres -- psql -tAc 'SELECT 1' >/dev/null 2>&1) && { pg_ready=1; break; }
  fi
  sleep 1
done
[[ $pg_ready == 1 ]] || die "PostgreSQL ne répond pas sur son socket local : voir « journalctl -u postgresql »"

psql_admin() { (cd / && runuser -u postgres -- psql -q -v ON_ERROR_STOP=1 "$@"); }

# L'application passe aussi par ce socket, avec le port réel du serveur.
# Un socket dans /tmp ne serait pas visible du service (PrivateTmp) : on cherche
# alors un autre dossier déclaré par le serveur.
PG_PORT="$PGPORT"
PG_SOCKET=""
IFS=',' read -ra pg_dirs <<<"$(cd / && runuser -u postgres -- psql -tAc 'SHOW unix_socket_directories')"
for d in "${pg_dirs[@]}"; do
  d="${d// /}"
  [[ -S $d/.s.PGSQL.$PG_PORT && $d != /tmp* ]] && { PG_SOCKET="$d"; break; }
done
[[ -n $PG_SOCKET ]] || die "socket PostgreSQL introuvable hors de /tmp (réglage unix_socket_directories)"
db_url() { printf 'postgresql+asyncpg://mindmapper:%s@/mindmapper?host=%s&port=%s' "$1" "$PG_SOCKET" "$PG_PORT"; }

# =============================================================================
# Mise à jour d'une installation existante : sauvegarde, puis retour arrière si besoin
# =============================================================================
# Avant de toucher à quoi que ce soit, on sauvegarde la base et on met de côté la version
# en place (code, environnement Python, interface, configuration, proxy, services). Si une
# étape échoue ensuite, y compris le démarrage de l'API, tout est remis comme avant et la
# base est restaurée depuis cette sauvegarde.
ROLLBACK_DIR=/var/lib/mind-mapper-precedent
OLD_VERSION=""
if [[ -f $PREFIX/VERSION && -f $ENV_FILE ]] \
   && (cd / && runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname='mindmapper'") | grep -q 1; then
  OLD_VERSION="$(cat "$PREFIX/VERSION")"
  log "Mise à jour de la version $OLD_VERSION : sauvegarde avant toute modification"
  PRE_DUMP="/var/backups/mind-mapper/avant-mise-a-jour-$(date +%Y%m%d-%H%M%S).dump"
  install -d -o postgres -g postgres -m 700 /var/backups/mind-mapper
  (cd / && runuser -u postgres -- pg_dump --format=custom --file="$PRE_DUMP" mindmapper) \
    || die "sauvegarde de la base impossible : mise à jour annulée, rien n'a été modifié"
  echo "Base sauvegardée : $PRE_DUMP"
  # On garde les 5 dernières sauvegardes d'avant mise à jour
  # shellcheck disable=SC2012
  ls -1t /var/backups/mind-mapper/avant-mise-a-jour-*.dump 2>/dev/null | tail -n +6 | xargs -r rm -f
  rm -rf "$ROLLBACK_DIR"
  install -d -m 700 "$ROLLBACK_DIR/etc"
  cp -a "$PREFIX" "$ROLLBACK_DIR/app"
  cp -a "$ENV_FILE" "$ROLLBACK_DIR/etc/api.env"
  for f in /etc/caddy/Caddyfile /etc/caddy/mind-mapper-tls.caddy /etc/nginx/conf.d/mind-mapper.conf \
           /etc/nginx/mind-mapper-tls.conf /etc/systemd/system/mind-mapper-*; do
    [[ -e $f ]] && cp -a --parents "$f" "$ROLLBACK_DIR/etc/"
  done
  UPGRADE_STARTED=1
fi

rollback() {
  set +e
  echo >&2
  echo "== La mise à jour a échoué : retour à la version $OLD_VERSION" >&2
  systemctl stop mind-mapper-api.service 2>/dev/null
  rm -rf "$PREFIX"
  cp -a "$ROLLBACK_DIR/app" "$PREFIX"
  cp -a "$ROLLBACK_DIR/etc/api.env" "$ENV_FILE"
  (cd "$ROLLBACK_DIR/etc" && find etc -type f) | while read -r f; do cp -a "$ROLLBACK_DIR/etc/$f" "/$f"; done
  if [[ -n ${PRE_DUMP:-} && -f $PRE_DUMP ]]; then
    echo "   Restauration de la base depuis $PRE_DUMP" >&2
    (cd / && runuser -u postgres -- psql -q -c "DROP DATABASE IF EXISTS mindmapper WITH (FORCE)" \
      -c "CREATE DATABASE mindmapper OWNER mindmapper ENCODING 'UTF8' TEMPLATE template0")
    (cd / && runuser -u postgres -- pg_restore --no-acl --exit-on-error -d mindmapper "$PRE_DUMP") \
      || echo "   Attention : restauration incomplète, la sauvegarde reste dans $PRE_DUMP" >&2
    (cd / && runuser -u postgres -- psql -q -d mindmapper <<'SQL'
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT SELECT, INSERT ON audit_log TO mindmapper;
GRANT USAGE ON SEQUENCE audit_log_id_seq TO mindmapper;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM mindmapper;
SQL
    )
  fi
  systemctl daemon-reload
  systemctl restart mind-mapper-api.service
  systemctl restart "$PROXY" 2>/dev/null
  if curl -fsS --retry 10 --retry-delay 1 --retry-connrefused "http://127.0.0.1:$(sed -n 's/^MM_API_PORT=//p' "$ENV_FILE" | tail -1)/api/health" >/dev/null; then
    echo "   Version $OLD_VERSION remise en service, données intactes." >&2
  else
    echo "   La version $OLD_VERSION ne répond pas : voir journalctl -u mind-mapper-api" >&2
  fi
}

if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='mindmapper'" | grep -q 1; then
  log "Création de la base"
  DBPWD="$(openssl rand -hex 24)"
  psql_admin -v pwd="'$DBPWD'" <<'SQL'
CREATE ROLE mindmapper LOGIN PASSWORD :pwd;
CREATE DATABASE mindmapper OWNER mindmapper ENCODING 'UTF8' TEMPLATE template0;
REVOKE ALL ON DATABASE mindmapper FROM PUBLIC;
\connect mindmapper
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL
  cat > "$ENV_FILE" <<EOF
# Configuration de Mind Mapper. Propriétaire root, groupe mindmapper, droits 640.
MM_ENV=prod
MM_DATABASE_URL='$(db_url "$DBPWD")'
MM_COOKIE_SECURE=true
MM_SESSION_TTL_HOURS=10
# true : les administrateurs voient toutes les interventions. false : seulement celles dont ils sont membres.
MM_ADMIN_SEES_ALL_PROJECTS=true
EOF
fi
[[ -f $ENV_FILE ]] || die "$ENV_FILE est absent alors que la base existe déjà : impossible de retrouver le mot de passe de la base."

setenv() {  # met à jour ou ajoute une variable dans api.env
  local tmp
  tmp="$(mktemp)"
  grep -v "^$1=" "$ENV_FILE" > "$tmp" || true
  printf '%s=%s\n' "$1" "$2" >> "$tmp"
  cat "$tmp" > "$ENV_FILE"
  rm -f "$tmp"
}
# Mot de passe de la base repris de l'installation précédente, adresse recalculée
DBPWD="$(saved MM_DATABASE_URL | sed -n "s|^'\\{0,1\\}postgresql+asyncpg://mindmapper:\\([^@]*\\)@.*|\\1|p")"
[[ -n $DBPWD ]] || die "mot de passe de la base introuvable dans $ENV_FILE"
setenv MM_DATABASE_URL "'$(db_url "$DBPWD")'"
setenv MM_DOMAIN "$DOMAIN"
setenv MM_PUBLIC_PORT "$PORT"
setenv MM_API_PORT "$API_PORT"
setenv MM_PROXY "$PROXY"
setenv MM_ALLOWED_ORIGINS "'[\"$PUBLIC_URL\"]'"
# Clé qui chiffre les secrets gardés en base (secret partagé RADIUS). Créée une seule fois :
# la changer rendrait illisibles les secrets déjà enregistrés.
[[ -n $(saved MM_SECRET_KEY) ]] || setenv MM_SECRET_KEY "$(openssl rand -hex 32)"
chown root:mindmapper "$ENV_FILE"
chmod 640 "$ENV_FILE"

# =============================================================================
# Application
# =============================================================================

step 5 "Application"
rsync -a --delete "$SRC/api/" "$PREFIX/api/"
# L'environnement Python a été préparé (et vérifié) à l'étape 3.
VPY="$PREFIX/venv/bin/python"
quiet "la mise à jour de pip" "$VPY" -m pip install -q --upgrade pip
quiet "l'installation des dépendances Python" "$VPY" -m pip install -q "$PREFIX/api"
ok "API et dépendances Python installées"
rm -rf "$PREFIX"/api/*.egg-info "$PREFIX"/api/build

chown -R root:mindmapper "$PREFIX/api" "$PREFIX/venv"
chmod -R u=rwX,g=rX,o= "$PREFIX/api" "$PREFIX/venv"

# Les commandes tournent sous le compte de service, comme l'API elle-même.
# shellcheck source=/dev/null
with_env() { (cd "$PREFIX/api" && set -a && . "$ENV_FILE" && set +a && runuser -u mindmapper -- "$@"); }
quiet "la mise à jour du schéma de la base" with_env "$PREFIX/venv/bin/alembic" upgrade head
ok "schéma de la base à jour"
# Pour les tests de la CI : simule une panne juste après les migrations
if [[ ${MM_SIMULER_ECHEC:-} == apres-migrations ]]; then die "échec simulé après les migrations (test)"; fi

# Journal d'audit en ajout seul : l'application peut écrire, pas modifier ni effacer.
# Réappliqué à chaque passage, sans effet s'il est déjà en place.
psql_admin <<'SQL'
\connect mindmapper
ALTER TABLE audit_log OWNER TO postgres;
GRANT SELECT, INSERT ON audit_log TO mindmapper;
GRANT USAGE ON SEQUENCE audit_log_id_seq TO mindmapper;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM mindmapper;
SQL

# Premier administrateur : mot de passe provisoire tiré au hasard, jamais écrit sur le disque.
# À la première connexion, il faut en choisir un autre puis configurer la double authentification.
if [[ $RESET_ADMIN == 1 ]]; then
  ADMIN_OUT="$(with_env "$PREFIX/venv/bin/python" -m app.cli reset-admin "$ADMIN_EMAIL")"
else
  ADMIN_OUT="$(with_env "$PREFIX/venv/bin/python" -m app.cli bootstrap-admin "${ADMIN_EMAIL:-admin@mind-map.local}" "$ADMIN_NAME")"
fi
ADMIN_TEMP="$(sed -n 's/^ADMIN_TEMP_PASSWORD=//p' <<<"$ADMIN_OUT")"
if [[ -n $ADMIN_TEMP ]]; then
  ADMIN_EMAIL="$(sed -n 's/^ADMIN_EMAIL=//p' <<<"$ADMIN_OUT")"
  ok "premier administrateur prêt : $ADMIN_EMAIL (identifiants dans le résumé final)"
  # Si une étape suivante échoue, relancer l'installation en génère d'autres, tant que
  # personne ne s'en est servi.
else
  ok "comptes existants conservés"
fi
# Accès de secours : seule façon de reprendre la main sur un administrateur qui a perdu son
# mot de passe ou son TOTP. Réservé à root sur le serveur, il n'existe aucune route web pour ça.
# Rangée dans /usr/sbin : c'est le seul dossier que le secure_path de sudo contient partout
# (RHEL et AlmaLinux n'y mettent pas /usr/local/sbin). Lisible par tous pour qu'un compte
# ordinaire reçoive un message clair au lieu de « Permission non accordée » ; elle ne contient
# aucun secret et refuse de tourner sans root.
rm -f /usr/local/sbin/mind-mapper-secours
cat > /usr/sbin/mind-mapper-secours <<EOF
#!/bin/bash
# Mind Mapper : accès de secours d'un administrateur (mot de passe ou TOTP perdu, compte bloqué).
#   sudo mind-mapper-secours                          assistant pas à pas, avec retour arrière
#   sudo mind-mapper-secours ADRESSE [--reset-mfa]    sans question : mot de passe provisoire
# Copyright Guy SOW / LAB-INF0. Licence AGPL-3.0.
set -euo pipefail
if [[ \$EUID -ne 0 ]]; then
  echo "L'accès de secours se lance en root uniquement." >&2
  echo "  avec sudo :          sudo mind-mapper-secours" >&2
  echo "  depuis un shell root : su -   puis   mind-mapper-secours" >&2
  exit 1
fi
cd "$PREFIX/api"
set -a; . "$ENV_FILE"; set +a
export MM_OPERATOR="\${SUDO_USER:-root}"
if [[ \$# -eq 0 ]]; then
  exec runuser -u mindmapper -- "$PREFIX/venv/bin/python" -m app.cli secours
fi
exec runuser -u mindmapper -- "$PREFIX/venv/bin/python" -m app.cli reset-admin "\$@"
EOF
chown root:root /usr/sbin/mind-mapper-secours
chmod 755 /usr/sbin/mind-mapper-secours

install -d "$PREFIX/web"
rsync -a --delete "$SRC/web/dist/" "$PREFIX/web/dist/"
ok "interface installée"
echo "$BUNDLE_VERSION" > "$PREFIX/VERSION"

chown -R root:mindmapper "$PREFIX"
chmod -R u=rwX,g=rX,o= "$PREFIX"
chmod o+x "$PREFIX" "$PREFIX/web"
chmod -R o+rX "$PREFIX/web/dist"

# =============================================================================
# Services systemd
# =============================================================================

step 6 "Services, sauvegarde quotidienne et HTTPS"
cat > /etc/systemd/system/mind-mapper-api.service <<'EOF'
[Unit]
Description=Mind Mapper - API
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
Type=exec
User=mindmapper
Group=mindmapper
WorkingDirectory=/opt/mind-mapper/api
EnvironmentFile=/etc/mind-mapper/api.env
# Cache des polices (fontconfig) pour le rapport PDF, dans le seul dossier où le service peut écrire
Environment=XDG_CACHE_HOME=/var/lib/mind-mapper/cache
ExecStartPre=/opt/mind-mapper/venv/bin/alembic upgrade head
# Écoute uniquement en local : seul le reverse proxy est exposé.
ExecStart=/opt/mind-mapper/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port ${MM_API_PORT} --workers 2 --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=on-failure
RestartSec=5

NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectKernelLogs=yes
ProtectControlGroups=yes
ProtectClock=yes
ProtectHostname=yes
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
CapabilityBoundingSet=
AmbientCapabilities=
SystemCallArchitectures=native
SystemCallFilter=@system-service
SystemCallFilter=~@privileged @resources
UMask=0077
# Ni /proc des autres processus, ni mémoire partagée, ni trousseau du noyau, ni fichier core
# (un core contiendrait sessions et secrets en mémoire).
ProtectProc=invisible
PrivateIPC=yes
RemoveIPC=yes
KeyringMode=private
LimitCORE=0
TasksMax=512
ReadWritePaths=/var/lib/mind-mapper

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/mind-mapper-backup.service <<'EOF'
[Unit]
Description=Mind Mapper - sauvegarde de la base
After=postgresql.service

[Service]
Type=oneshot
User=postgres
UMask=0077
Environment=PGHOST=@PGHOST@ PGPORT=@PGPORT@
ExecStart=/bin/sh -c 'pg_dump --format=custom mindmapper > /var/backups/mind-mapper/mindmapper-$(date +%%Y%%m%%d-%%H%%M).dump'
ExecStartPost=/usr/bin/find /var/backups/mind-mapper -name "mindmapper-*.dump" -mtime +14 -delete
# Conservation du journal d'audit (onglet Journaux) : le compte de l'application n'a pas le droit
# d'y effacer quoi que ce soit, c'est donc la sauvegarde, sous le compte postgres, qui élague,
# une fois la copie du jour faite.
ExecStartPost=/bin/sh -c 'psql -q -X -d mindmapper -f @PREFIX@/elagage-audit.sql'
EOF
sed -i "s|@PGHOST@|$PG_SOCKET|; s|@PGPORT@|$PG_PORT|; s|@PREFIX@|$PREFIX|" /etc/systemd/system/mind-mapper-backup.service
cat > "$PREFIX/elagage-audit.sql" <<'SQL'
-- Lignes du journal d'audit plus anciennes que la durée choisie dans l'onglet Journaux (0 = tout garder)
DELETE FROM audit_log a
 USING app_setting s
 WHERE s.key = 'logs'
   AND COALESCE((s.value->>'audit_days')::int, 0) > 0
   AND a.at < now() - make_interval(days => (s.value->>'audit_days')::int);
SQL
chmod 644 "$PREFIX/elagage-audit.sql"

# --- Certificats HTTPS -------------------------------------------------------------------
# L'API tourne sans droits : quand un administrateur dépose un certificat dans l'interface,
# elle l'écrit dans /var/lib/mind-mapper/tls avec une demande (request.json). Ce dépôt
# déclenche mind-mapper-tls.service (root), qui refait ses propres vérifications, installe
# le certificat, contrôle la configuration du proxy, recharge, et revient en arrière si besoin.
install -d -o mindmapper -g mindmapper -m 750 /var/lib/mind-mapper/tls
install -d -m 755 "$PREFIX/bin"
cat > "$PREFIX/bin/mind-mapper-tls" <<'HELPER'
#!/bin/bash
# Mind Mapper - installation des certificats HTTPS déposés depuis l'interface.
#   mind-mapper-tls apply   traite la demande en attente (lancé par mind-mapper-tls.path)
#   mind-mapper-tls sync    réécrit la configuration TLS du proxy selon le certificat en place
#   mind-mapper-tls proxy   réécrit toute la configuration du proxy (installation)
# Demandes traitées par apply : certificat déposé, retour au certificat interne, port HTTPS,
# export de la clé privée dans un fichier PFX chiffré par le mot de passe choisi dans l'interface.
set -euo pipefail
umask 077
ENV_FILE=/etc/mind-mapper/api.env
STATE=/var/lib/mind-mapper/tls
SSL=/etc/ssl/mind-mapper
CUSTOM=$SSL/custom
REQ=$STATE/request.json
# Le dossier d'échange appartient au compte du service : root n'y suit jamais un lien.
# Lecture : dd iflag=nofollow vers une copie privée. Écriture : fichier neuf créé en exclusif
# (noclobber), donné à mindmapper sans suivre de lien (chown -h), puis renommé à sa place.
[[ -d $STATE && ! -L $STATE ]] || { echo "dossier $STATE absent ou remplacé par un lien" >&2; exit 1; }
WORK="$(mktemp -d)"
take() {  # take NOM : copie privée d'un fichier déposé par l'API (refuse un lien), chemin sur stdout
  local dst="$WORK/$1"
  rm -f "$dst"
  dd if="$STATE/$1" of="$dst" iflag=nofollow bs=64k count=64 status=none 2>/dev/null || return 1
  printf '%s' "$dst"
}
safe_write() {  # safe_write NOM MASQUE : stdin vers $STATE/NOM, lisible par l'API
  local tmp
  tmp="$STATE/.ecrit.$(od -An -N8 -tx8 /dev/urandom | tr -d ' ')"
  ( umask "$2"; set -o noclobber; cat > "$tmp" ) || return 1
  chown -h mindmapper:mindmapper "$tmp"
  mv -f -T "$tmp" "$STATE/$1"
}
get() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -1 | tr -d "'\""; }
PROXY="$(get MM_PROXY)"
DOMAIN="$(get MM_DOMAIN)"
PORT="$(get MM_PUBLIC_PORT)"; PORT=${PORT:-443}
API_PORT="$(get MM_API_PORT)"; API_PORT=${API_PORT:-8000}
PREFIX=@PREFIX@

# Configuration complète du reverse proxy, d'après api.env (nom, port HTTPS, port de l'API).
CSP="default-src 'self'; script-src 'self'; object-src 'none'; img-src 'self' data:; style-src 'self'; frame-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
write_proxy() {
  if [[ $PROXY == caddy ]]; then
    if [[ $PORT == 443 ]]; then SITE="$DOMAIN"; else SITE="$DOMAIN:$PORT"; fi
    # Options globales :
    # - skip_install_trust : Caddy n'essaie pas d'ajouter sa racine locale au magasin
    #   du système (il passerait par sudo, refusé au compte caddy) ;
    # - HTTP/1.1 et HTTP/2 seulement : HTTP/3 écoute en UDP, ce que SELinux et le
    #   pare-feu bloquent sur un port non standard, et n'apporte rien en réseau interne ;
    # - hors 443, pas de port 80 pour les redirections, il peut être pris ailleurs.
    GLOBAL=$'{\n\tskip_install_trust\n\tservers {\n\t\tprotocols h1 h2\n\t}\n'
    [[ $PORT == 443 ]] || GLOBAL+=$'\tauto_https disable_redirects\n'
    GLOBAL+=$'}\n'
    cat > /etc/caddy/Caddyfile <<EOF
# Généré par l'installation de Mind Mapper.
# Certificat : /etc/caddy/mind-mapper-tls.caddy, géré depuis l'interface (onglet Serveur).
# Journaux : journalctl -u caddy
$GLOBAL
$SITE {
	import /etc/caddy/mind-mapper-tls.caddy
	encode zstd gzip

	# 25 Mo au plus par requête (les imports de documents en font 20 au maximum)
	request_body {
		max_size 25MB
	}

	handle /api/* {
		# L'adresse du client est celle vue par Caddy : un X-Forwarded-For envoyé
		# par le navigateur est ignoré (aucun proxy de confiance déclaré).
		reverse_proxy 127.0.0.1:$API_PORT
	}

	handle {
		root * $PREFIX/web/dist
		try_files {path} /index.html
		file_server
	}

	header {
		Strict-Transport-Security "max-age=63072000; includeSubDomains"
		Content-Security-Policy "$CSP"
		X-Content-Type-Options nosniff
		Referrer-Policy no-referrer
		Permissions-Policy "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
		Cross-Origin-Opener-Policy same-origin
		X-Frame-Options DENY
		-Server
	}

	log
}
EOF

  else
    {
      echo "# Généré par l'installation de Mind Mapper."
      # Connexion : 10 essais par minute et par adresse au niveau du proxy, en plus des
      # blocages de l'API (par identifiant et par adresse, avec journal).
      echo 'limit_req_zone $binary_remote_addr zone=mm_login:10m rate=10r/m;'
      echo 'limit_req_zone $binary_remote_addr zone=mm_api:10m rate=20r/s;'
      echo 'limit_req_status 429;'
      # Connexions simultanées par adresse
      echo 'limit_conn_zone $binary_remote_addr zone=mm_conn:10m;'
      echo 'limit_conn_status 429;'
      if [[ $PORT == 443 ]]; then
        cat <<EOF
server {
    listen 80;
    server_name $DOMAIN;
    server_tokens off;
    return 301 https://\$host\$request_uri;
}
EOF
      fi
      cat <<EOF
server {
    listen $PORT ssl http2;
    server_name $DOMAIN;

    # Certificat géré depuis l'interface (onglet Serveur)
    include /etc/nginx/mind-mapper-tls.conf;
    ssl_protocols TLSv1.2 TLSv1.3;
    # TLS 1.2 : uniquement des suites AEAD avec échange de clé éphémère (profil « intermediate »
    # de Mozilla). TLS 1.3 n'a que des suites sûres et n'est pas concerné par ce réglage.
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305;
    ssl_prefer_server_ciphers off;
    ssl_session_cache shared:mm_tls:10m;
    ssl_session_timeout 1d;
    ssl_session_tickets off;
    server_tokens off;
    client_max_body_size 25m;
    client_body_timeout 30s;
    client_header_timeout 15s;
    send_timeout 30s;
    keepalive_timeout 30s;
    large_client_header_buffers 4 16k;
    limit_conn mm_conn 50;

    add_header Strict-Transport-Security "max-age=63072000; includeSubDomains" always;
    add_header Content-Security-Policy "$CSP" always;
    add_header X-Content-Type-Options nosniff always;
    add_header Referrer-Policy no-referrer always;
    add_header Permissions-Policy "camera=(), microphone=(), geolocation=(), payment=(), usb=()" always;
    add_header Cross-Origin-Opener-Policy same-origin always;
    add_header X-Frame-Options DENY always;

    root $PREFIX/web/dist;

    # Journaux : fichiers habituels de nginx, et copie dans le journal systemd pour l'onglet
    # Journaux de l'interface (étiquette mind_mapper_proxy).
    access_log /var/log/nginx/access.log;
    access_log syslog:server=unix:/dev/log,tag=mind_mapper_proxy,nohostname combined;
    error_log /var/log/nginx/error.log;
    error_log syslog:server=unix:/dev/log,tag=mind_mapper_proxy,nohostname warn;

    location = /api/auth/login {
        limit_req zone=mm_login burst=10 nodelay;
        proxy_pass http://127.0.0.1:$API_PORT;
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }

    location /api/ {
        limit_req zone=mm_api burst=100 nodelay;
        proxy_pass http://127.0.0.1:$API_PORT;
        proxy_set_header Host \$host;
        # Adresse réelle du client uniquement : un X-Forwarded-For fourni par le
        # navigateur ne doit pas permettre de contourner les blocages par adresse.
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }

    # Fichiers cachés (.git, .env…) jamais servis, même déposés par erreur dans le dossier web
    location ~ /\. {
        return 404;
    }

    location / {
        try_files \$uri /index.html;
    }
}
EOF
    } > /etc/nginx/conf.d/mind-mapper.conf
  fi
}

self_signed() {  # certificat provisoire de nginx, refait si le nom du serveur a changé
  install -d -m 755 "$SSL"
  if [[ -f $SSL/fullchain.pem ]] && openssl x509 -in "$SSL/fullchain.pem" -noout -checkhost "$DOMAIN" 2>/dev/null | grep -q 'does match'; then
    return 0
  fi
  openssl req -x509 -newkey rsa:3072 -nodes -days 825 -subj "/CN=$DOMAIN" -addext "subjectAltName=DNS:$DOMAIN" \
    -keyout "$SSL/privkey.pem" -out "$SSL/fullchain.pem" 2>/dev/null
  chmod 600 "$SSL/privkey.pem"
  chmod 644 "$SSL/fullchain.pem"
}

write_snippet() {
  if [[ $PROXY == caddy ]]; then
    if [[ -f $CUSTOM/fullchain.pem ]]; then
      echo "tls $CUSTOM/fullchain.pem $CUSTOM/privkey.pem"
    else
      echo "tls internal"
    fi > /etc/caddy/mind-mapper-tls.caddy
    chmod 644 /etc/caddy/mind-mapper-tls.caddy
  else
    local cert=$CUSTOM/fullchain.pem key=$CUSTOM/privkey.pem
    if [[ ! -f $cert ]]; then self_signed; cert=$SSL/fullchain.pem key=$SSL/privkey.pem; fi
    printf 'ssl_certificate     %s;\nssl_certificate_key %s;\n' "$cert" "$key" > /etc/nginx/mind-mapper-tls.conf
    chmod 644 /etc/nginx/mind-mapper-tls.conf
  fi
}

publish_current() {  # partie publique, lue par l'API pour l'afficher et l'exporter
  if [[ -f $CUSTOM/fullchain.pem ]]; then
    openssl x509 -in "$CUSTOM/fullchain.pem" | safe_write current.pem 027
    safe_write current-chain.pem 027 < "$CUSTOM/fullchain.pem"
  else
    rm -f "$STATE/current.pem" "$STATE/current-chain.pem"
  fi
}

proxy_check() {
  if [[ $PROXY == caddy ]]; then caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile; else nginx -t -q; fi
}
proxy_reload() { systemctl reload "$PROXY" 2>/dev/null || systemctl restart "$PROXY"; }

report() {  # report true|false "message"
  local msg=${2//\\/}
  msg=${msg//\"/\'}
  msg="$(tr -d '\000-\037' <<<"$msg")"
  printf '{"ok": %s, "message": "%s", "at": "%s"}\n' "$1" "$msg" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" | safe_write status.json 027
}

case "${1:-}" in
  sync) write_snippet; publish_current; exit 0 ;;
  proxy) write_proxy; write_snippet; publish_current; exit 0 ;;
  apply) ;;
  *) echo "usage : $0 apply|sync|proxy" >&2; exit 2 ;;
esac

[[ -f $REQ ]] || exit 0
req="$(take request.json)" || req=/dev/null
action="$(sed -n 's/.*"action": *"\([a-z]*\)".*/\1/p' "$req")"
backup="$(mktemp -d)"
[[ -d $CUSTOM ]] && cp -a "$CUSTOM" "$backup/custom"
finish() { rm -f "$REQ" "$STATE/fullchain.pem" "$STATE/privkey.pem" "$STATE/export.pass" "$STATE/export.p12.tmp"; rm -rf "$backup" "$CUSTOM.new" "$WORK"; }
restore() {
  rm -rf "$CUSTOM"
  if [[ -d $backup/custom ]]; then cp -a "$backup/custom" "$CUSTOM"; fi
  write_snippet
  proxy_reload || true
}
fail() { report false "$1"; finish; exit 0; }
trap 'report false "Erreur inattendue, voir journalctl -u mind-mapper-tls"; finish' ERR

# --- Changement du port HTTPS --------------------------------------------------------------
set_env() {
  local tmp; tmp="$(mktemp)"
  grep -v "^$1=" "$ENV_FILE" > "$tmp" || true
  printf '%s=%s\n' "$1" "$2" >> "$tmp"
  cat "$tmp" > "$ENV_FILE"; rm -f "$tmp"
}
port_user() {  # programme qui écoute déjà sur ce port TCP, vide si libre
  local line; line="$(ss -Hltnp "sport = :$1" 2>/dev/null | head -1)"
  [[ -z $line ]] && return 0
  sed -n 's/.*users:(("\([^"]*\)".*/\1/p' <<<"$line" | grep . || echo "un autre service"
}
url_for() { if [[ $1 == 443 ]]; then echo "https://$DOMAIN"; else echo "https://$DOMAIN:$1"; fi; }
selinux_on() { command -v selinuxenabled >/dev/null && selinuxenabled; }
firewall_on() { command -v firewall-cmd >/dev/null && firewall-cmd --state >/dev/null 2>&1; }
fw() {  # fw add|remove PORT : ouvre ou ferme le port (http et https pour 443)
  if [[ $2 == 443 ]]; then
    firewall-cmd -q --permanent "--$1-service=http" "--$1-service=https"
  else
    firewall-cmd -q --permanent "--$1-port=$2/tcp"
  fi
}
fw_open() { if [[ $1 == 443 ]]; then firewall-cmd -q --permanent --query-service=https; else firewall-cmd -q --permanent --query-port="$1/tcp"; fi; }
answers() {  # le proxy sert-il l'application sur ce port ?
  for _ in $(seq 1 15); do
    curl -fsk -o /dev/null --max-time 3 --resolve "$DOMAIN:$1:127.0.0.1" "$(url_for "$1")/api/health" && return 0
    sleep 1
  done
  return 1
}

change_port() {
  local old=$PORT new=$1 conf=/etc/nginx/conf.d/mind-mapper.conf labelled=0 opened=0
  [[ $PROXY == caddy ]] && conf=/etc/caddy/Caddyfile
  [[ $new =~ ^[0-9]+$ ]] && (( new >= 1 && new <= 65535 )) || fail "Port invalide : $new"
  [[ $new != "$old" ]] || fail "Mind Mapper écoute déjà sur le port $new"
  [[ $new != 80 ]] || fail "Le port 80 sert à la redirection HTTP, choisissez un autre port HTTPS"
  [[ $new != "$API_PORT" ]] || fail "Le port $new est celui de l'API locale"
  (( new == 443 || new >= 1024 )) || fail "Choisissez 443 ou un port entre 1024 et 65535"
  local who; who="$(port_user "$new")"
  [[ -z $who ]] || fail "Le port $new est déjà utilisé par $who"
  if [[ $new == 443 ]]; then
    who="$(port_user 80)"
    [[ -z $who || $who == "$PROXY" ]] || fail "Le port 80 (redirection vers HTTPS) est déjà utilisé par $who"
  fi

  cp -a "$ENV_FILE" "$backup/api.env"
  cp -a "$conf" "$backup/proxy.conf"
  undo() {
    cp -a "$backup/api.env" "$ENV_FILE"
    cp -a "$backup/proxy.conf" "$conf"
    PORT=$old
    proxy_reload || true
    if (( opened )); then fw remove "$new" || true; firewall-cmd -q --reload || true; fi
    if (( labelled )); then semanage port -d -t http_port_t -p tcp "$new" 2>/dev/null || true; fi
  }

  if selinux_on && [[ $new != 443 ]]; then
    if semanage port -a -t http_port_t -p tcp "$new" 2>/dev/null; then labelled=1
    else semanage port -m -t http_port_t -p tcp "$new" || fail "SELinux refuse le port $new"; fi
  fi
  if firewall_on && ! fw_open "$new"; then
    fw add "$new" && firewall-cmd -q --reload && opened=1 || { undo; fail "firewalld n'a pas pu ouvrir le port $new"; }
  fi

  set_env MM_PUBLIC_PORT "$new"
  set_env MM_ALLOWED_ORIGINS "'[\"$(url_for "$new")\"]'"
  PORT=$new
  write_proxy
  if ! proxy_check >/dev/null 2>&1; then undo; fail "Configuration refusée par $PROXY : le port $old est conservé"; fi
  if ! proxy_reload; then undo; fail "$PROXY n'a pas pu recharger : le port $old est conservé"; fi
  if ! answers "$new"; then undo; fail "Mind Mapper ne répond pas sur le port $new : retour au port $old"; fi

  # Le nouveau port fonctionne : l'ancien est refermé.
  if [[ $old != 443 ]]; then
    if firewall_on; then fw remove "$old" 2>/dev/null || true; firewall-cmd -q --reload || true; fi
    if selinux_on; then semanage port -d -t http_port_t -p tcp "$old" 2>/dev/null || true; fi
  fi
  report true "Mind Mapper répond maintenant sur $(url_for "$new")"
  finish
  # L'API relit sa configuration (port affiché, origine autorisée).
  systemctl restart --no-block mind-mapper-api.service || true
  exit 0
}

# --- Export de la clé privée -----------------------------------------------------------
# Le mot de passe du fichier est lu dans export.pass (droits 600, effacé aussitôt), jamais
# passé en argument : il n'apparaît ni dans la liste des processus ni dans les journaux.
export_key() {
  local pass
  [[ -f $CUSTOM/privkey.pem && -f $CUSTOM/fullchain.pem ]] || fail "Aucun certificat déposé : rien à exporter"
  [[ "$(stat -c %U "$STATE/export.pass" 2>/dev/null)" == mindmapper ]] || fail "Demande d'export refusée (fichier inattendu)"
  pass="$(take export.pass)" && [[ -s $pass ]] || fail "Mot de passe d'export manquant"
  rm -f "$STATE/export.p12"
  openssl pkcs12 -export -in "$CUSTOM/fullchain.pem" -inkey "$CUSTOM/privkey.pem" \
    -name "${DOMAIN:-mind-mapper}" -passout "file:$pass" \
    -keypbe AES-256-CBC -certpbe AES-256-CBC -macalg sha256 -iter 600000 -out "$WORK/export.p12" 2>/dev/null \
    || fail "openssl n'a pas pu fabriquer le fichier PFX"
  rm -f "$STATE/export.pass" "$pass"
  safe_write export.p12 077 < "$WORK/export.p12"
  report true "Clé privée exportée dans un fichier PFX chiffré, à télécharger dans les 5 minutes"
  finish
  exit 0
}

case "$action" in
  export) export_key ;;
  custom)
    # Copies privées : ce qui est vérifié est exactement ce qui est installé.
    c="$(take fullchain.pem)" || fail "Certificat illisible"
    k="$(take privkey.pem)" || fail "Clé privée illisible ou protégée par un mot de passe"
    openssl x509 -in "$c" -noout 2>/dev/null || fail "Certificat illisible"
    openssl pkey -in "$k" -noout -passin pass: 2>/dev/null || fail "Clé privée illisible ou protégée par un mot de passe"
    [[ "$(openssl x509 -in "$c" -noout -pubkey)" == "$(openssl pkey -in "$k" -pubout)" ]] \
      || fail "La clé privée ne correspond pas au certificat"
    openssl x509 -in "$c" -noout -checkend 0 >/dev/null || fail "Certificat expiré"
    if [[ -n $DOMAIN ]] && ! openssl x509 -in "$c" -noout -checkhost "$DOMAIN" | grep -q 'does match'; then
      fail "Le certificat ne couvre pas $DOMAIN"
    fi
    group=root
    [[ $PROXY == caddy ]] && group=caddy
    install -d -m 750 -o root -g "$group" "$CUSTOM.new"
    install -m 640 -o root -g "$group" "$c" "$CUSTOM.new/fullchain.pem"
    install -m 640 -o root -g "$group" "$k" "$CUSTOM.new/privkey.pem"
    rm -rf "$CUSTOM"
    mv "$CUSTOM.new" "$CUSTOM"
    msg="Certificat installé et pris en compte par $PROXY"
    ;;
  internal)
    rm -rf "$CUSTOM"
    msg="Retour au certificat interne"
    ;;
  port) change_port "$(sed -n 's/.*"port": *\([0-9]*\).*/\1/p' "$req")" ;;
  *) fail "Demande inconnue" ;;
esac
if command -v restorecon >/dev/null; then restorecon -R "$SSL" 2>/dev/null || true; fi
write_snippet
if ! proxy_check >/dev/null 2>&1; then restore; fail "Configuration refusée par $PROXY : certificat précédent conservé"; fi
if ! proxy_reload; then restore; fail "$PROXY n'a pas pu recharger : certificat précédent conservé"; fi
publish_current
report true "$msg"
finish
HELPER
sed -i "s|^PREFIX=@PREFIX@$|PREFIX=$PREFIX|" "$PREFIX/bin/mind-mapper-tls"
chmod 755 "$PREFIX/bin/mind-mapper-tls"

cat > /etc/systemd/system/mind-mapper-tls.path <<'EOF'
[Unit]
Description=Mind Mapper - surveillance des certificats déposés depuis l'interface

[Path]
PathExists=/var/lib/mind-mapper/tls/request.json

[Install]
WantedBy=paths.target
EOF

cat > /etc/systemd/system/mind-mapper-tls.service <<EOF
[Unit]
Description=Mind Mapper - certificat et port HTTPS demandés depuis l'interface
# Pas de limite de démarrages : plusieurs demandes d'affilée (import, export, port)
# déclencheraient sinon la limite par défaut de systemd (5 en 10 secondes) et la
# demande suivante resterait en attente indéfiniment.
StartLimitIntervalSec=0

[Service]
Type=oneshot
ExecStart=$PREFIX/bin/mind-mapper-tls apply
# Service root : il doit écrire la configuration du proxy, SELinux et le pare-feu, donc pas de
# ProtectSystem ni de ProtectKernelTunables. Le reste est fermé.
PrivateTmp=true
PrivateDevices=true
ProtectHome=true
NoNewPrivileges=true
ProtectKernelModules=true
ProtectKernelLogs=true
ProtectClock=true
ProtectHostname=true
RestrictRealtime=true
RestrictSUIDSGID=true
RestrictNamespaces=true
LockPersonality=true
SystemCallArchitectures=native
LimitCORE=0
EOF

# --- Journaux système ---------------------------------------------------------------------
# L'API n'a pas accès au journal du système. Pour l'onglet Journaux, elle dépose une demande
# dans /var/lib/mind-mapper/journaux ; mind-mapper-journaux.service (root) y répond avec les
# seules lignes des services de Mind Mapper, du proxy et de PostgreSQL, jamais le reste.
install -d -o mindmapper -g mindmapper -m 750 /var/lib/mind-mapper/journaux
cat > "$PREFIX/bin/mind-mapper-journaux" <<'HELPER'
#!/bin/bash
# Mind Mapper - lecture des journaux systemd demandée depuis l'onglet Journaux.
# Chaque demande (demande-<id>.json, déposée par l'API) contient source, lines, priority et
# since. Tout est vérifié ici : seules les unités listées ci-dessous peuvent être lues.
set -uo pipefail
umask 077
DIR=/var/lib/mind-mapper/journaux
ENV_FILE=/etc/mind-mapper/api.env
PROXY="$(sed -n 's/^MM_PROXY=//p' "$ENV_FILE" 2>/dev/null | tail -1 | tr -d "'\"")"
FIELDS=MESSAGE,PRIORITY,_SYSTEMD_UNIT,SYSLOG_IDENTIFIER

[[ -d $DIR && ! -L $DIR ]] || exit 1

answer() {  # answer ID : écrit la réponse (stdin) de façon atomique, lisible par l'API
  # Fichier neuf créé en exclusif (noclobber refuse aussi un lien), mode 600 dès la création,
  # donné à mindmapper sans suivre de lien : le dossier appartient au compte du service.
  local tmp
  tmp="$DIR/.reponse.$(od -An -N8 -tx8 /dev/urandom | tr -d ' ')"
  ( set -o noclobber; cat > "$tmp" ) || return 1
  chown -h mindmapper:mindmapper "$tmp"
  mv -f -T "$tmp" "$DIR/reponse-$1.json"
}

field() { dd if="$2" iflag=nofollow bs=4k count=1 status=none 2>/dev/null | sed -n "s/^$1=//p" | head -1; }

shopt -s nullglob
for req in "$DIR"/demande-*.json; do
  name="${req##*/}"; id="${name#demande-}"; id="${id%.json}"
  if [[ -L $req || ! -f $req || ! $id =~ ^[a-f0-9]{16}$ ]]; then rm -f "$req"; continue; fi
  source="$(field source "$req")"; lines="$(field lines "$req")"
  prio="$(field priority "$req")"; since="$(field since "$req")"
  rm -f "$req"
  [[ $lines =~ ^[0-9]{1,4}$ ]] || lines=500
  [[ $prio =~ ^[0-7]$ ]] || prio=6
  args=(--no-pager -o json "--output-fields=$FIELDS" -n "$lines" -p "$prio")
  [[ $since =~ ^@[0-9]{1,12}$ ]] && args+=(--since "$since")
  case "$source" in
    api) sel=(-u mind-mapper-api.service) ;;
    tls) sel=(-u mind-mapper-tls.service -u mind-mapper-journaux.service) ;;
    backup) sel=(-u mind-mapper-backup.service) ;;
    database) sel=(-u 'postgresql*') ;;
    proxy)
      if [[ $PROXY == caddy ]]; then sel=(-u caddy.service); else sel=(-u nginx.service); fi
      ;;
    *) echo '{"error": "Source inconnue"}' | answer "$id"; continue ;;
  esac
  {
    journalctl "${args[@]}" "${sel[@]}" 2>/dev/null
    # nginx : les requêtes de Mind Mapper arrivent au journal par syslog, avec leur étiquette
    if [[ $source == proxy && $PROXY != caddy ]]; then
      journalctl "${args[@]}" SYSLOG_IDENTIFIER=mind_mapper_proxy 2>/dev/null
    fi
  } | answer "$id"
done
# Réponses jamais relues (API arrêtée entre-temps) : effacées au bout d'une heure
find "$DIR" -maxdepth 1 -name 'reponse-*.json' -mmin +60 -delete 2>/dev/null
exit 0
HELPER
chmod 755 "$PREFIX/bin/mind-mapper-journaux"

cat > /etc/systemd/system/mind-mapper-journaux.path <<'EOF'
[Unit]
Description=Mind Mapper - demandes de lecture des journaux depuis l'interface

[Path]
PathExistsGlob=/var/lib/mind-mapper/journaux/demande-*.json

[Install]
WantedBy=paths.target
EOF

cat > /etc/systemd/system/mind-mapper-journaux.service <<EOF
[Unit]
Description=Mind Mapper - lecture des journaux systemd pour l'onglet Journaux
StartLimitIntervalSec=0

[Service]
Type=oneshot
ExecStart=$PREFIX/bin/mind-mapper-journaux
# Lecture seule du système : il n'écrit que dans le dossier d'échange.
ProtectSystem=strict
ReadWritePaths=/var/lib/mind-mapper/journaux
PrivateTmp=true
PrivateDevices=true
ProtectHome=true
NoNewPrivileges=true
PrivateNetwork=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
ProtectClock=true
ProtectHostname=true
RestrictRealtime=true
RestrictSUIDSGID=true
RestrictNamespaces=true
LockPersonality=true
SystemCallArchitectures=native
LimitCORE=0
EOF

cat > /etc/systemd/system/mind-mapper-backup.timer <<'EOF'
[Unit]
Description=Mind Mapper - sauvegarde quotidienne

[Timer]
OnCalendar=*-*-* 02:30:00
RandomizedDelaySec=15m
Persistent=true

[Install]
WantedBy=timers.target
EOF

# =============================================================================
# Reverse proxy HTTPS
# =============================================================================

custom_cert_warning() {  # après un changement de nom, le certificat déposé peut ne plus convenir
  local c=/etc/ssl/mind-mapper/custom/fullchain.pem
  if [[ -f $c ]] && ! openssl x509 -in "$c" -noout -checkhost "$DOMAIN" | grep -q 'does match'; then
    printf '\n  Attention : le certificat déposé dans l'"'"'interface ne couvre pas %s.\n' "$DOMAIN"
    printf '  Déposez-en un nouveau (onglet Serveur) ou revenez au certificat interne.\n'
  fi
}

# La configuration du proxy est écrite par mind-mapper-tls, qui sait aussi la refaire
# quand un administrateur change le port HTTPS depuis l'interface.
log "Configuration de $PROXY"
if [[ $PROXY == caddy ]]; then
  # Le Caddyfile d'origine est mis de côté pour être rendu à la désinstallation.
  if [[ -f /etc/caddy/Caddyfile && ! -f /etc/caddy/Caddyfile.avant-mind-mapper ]] \
     && ! grep -q "installation de Mind Mapper" /etc/caddy/Caddyfile; then
    cp -p /etc/caddy/Caddyfile /etc/caddy/Caddyfile.avant-mind-mapper
  fi
  "$PREFIX/bin/mind-mapper-tls" proxy
  custom_cert_warning
  caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1 \
    || { caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile; die "configuration Caddy invalide"; }
else
  if [[ -L /etc/nginx/sites-enabled/default ]]; then
    rm -f /etc/nginx/sites-enabled/default
    touch /etc/nginx/.mind-mapper-site-defaut-retire   # pour le remettre à la désinstallation
  fi
  "$PREFIX/bin/mind-mapper-tls" proxy
  custom_cert_warning
  nginx -t -q
fi

# =============================================================================
# SELinux et pare-feu
# =============================================================================

if command -v selinuxenabled >/dev/null && selinuxenabled; then
  log "SELinux"
  setsebool -P httpd_can_network_connect 1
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

# =============================================================================
# Démarrage
# =============================================================================

# En cas d'échec, les dernières lignes du journal du service sont affichées
# directement, pour ne pas avoir à les chercher.
service_failed() {
  printf '\n--- Dernières lignes du journal de %s ---\n' "$1" >&2
  journalctl -u "$1" -n 40 --no-pager -o cat >&2 || true
  [[ $1 == "$PROXY" ]] && command -v ss >/dev/null && { printf '\n--- Ports en écoute ---\n' >&2; ss -Hltnp >&2 || true; }
  die "le service $1 n'a pas démarré (détails ci-dessus)"
}
start_service() {
  systemctl enable -q "$1" || service_failed "$1"
  systemctl restart "$1" || service_failed "$1"
}

step 7 "Démarrage"
systemctl daemon-reload
systemctl enable -q --now mind-mapper-backup.timer mind-mapper-tls.path mind-mapper-journaux.path
start_service mind-mapper-api.service
# L'autre reverse proxy, s'il tourne (installation précédente ou poste déjà équipé),
# est arrêté pour libérer les ports.
OTHER_PROXY=caddy; [[ $PROXY == caddy ]] && OTHER_PROXY=nginx
if systemctl is-enabled -q "$OTHER_PROXY" 2>/dev/null || systemctl is-active -q "$OTHER_PROXY" 2>/dev/null; then
  systemctl disable -q --now "$OTHER_PROXY"
fi
start_service "$PROXY"

for _ in $(seq 1 30); do curl -fsS "http://127.0.0.1:$API_PORT/api/health" >/dev/null 2>&1 && break; sleep 1; done
curl -fsS "http://127.0.0.1:$API_PORT/api/health" >/dev/null || service_failed mind-mapper-api.service
ok "API démarrée"
# Dernier contrôle, de bout en bout : la page répond en HTTPS, par le nom choisi.
https_ok=0
for _ in $(seq 1 20); do
  curl -fsSk --resolve "$DOMAIN:$PORT:127.0.0.1" "$PUBLIC_URL/api/health" >/dev/null 2>&1 && { https_ok=1; break; }
  sleep 1
done
if [[ $https_ok == 1 ]]; then ok "$PUBLIC_URL répond"; else warn "$PUBLIC_URL ne répond pas encore en local : voir « journalctl -u $PROXY »"; fi

UPGRADE_STARTED=0
rm -rf "$ROLLBACK_DIR"

# =============================================================================
# Résumé
# =============================================================================

SCRIPT_NAME="$(basename "$SELF")"
# « hostname » manque sur certaines images minimales (Fedora) : on passe par ip, sans échouer.
SERVER_IP="$(ip -4 -o route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' || true)"
echo
rule
if [[ -n $OLD_VERSION ]]; then
  printf '  %s%sMise à jour terminée%s : %s → %s\n' "$B" "$G" "$N" "$OLD_VERSION" "$BUNDLE_VERSION"
  printf '  Données, comptes, réglages et certificat conservés.\n'
  printf '  Sauvegarde faite juste avant : %s\n' "$PRE_DUMP"
else
  printf '  %s%sMind Mapper %s est prêt.%s\n' "$B" "$G" "$BUNDLE_VERSION" "$N"
fi
rule
printf '  Adresse        %s%s%s\n' "$B" "$PUBLIC_URL" "$N"
if [[ -n $ADMIN_TEMP ]]; then
  printf '  Identifiant    %s\n' "$ADMIN_EMAIL"
  printf '  Mot de passe : %s%s%s   (provisoire, affiché une seule fois)\n' "$B" "$ADMIN_TEMP" "$N"
elif [[ -z $OLD_VERSION ]]; then
  printf '  Comptes        ceux de la base existante, avec leurs mots de passe habituels\n'
fi
rule
if [[ -n $ADMIN_TEMP ]]; then
  printf '  %sPour commencer%s\n' "$B" "$N"
  printf '   1. Ouvrez %s dans un navigateur.\n' "$PUBLIC_URL"
  if [[ $DOMAIN != localhost ]]; then
    printf "      Le nom %s doit mener à ce serveur%s : DNS interne, ou fichier hosts du poste.\n" "$DOMAIN" "${SERVER_IP:+ ($SERVER_IP)}"
  fi
  printf "      Le certificat est interne au serveur : acceptez-le une fois, ou déposez le vôtre\n"
  printf "      plus tard dans l'onglet Serveur.\n"
  printf "   2. Connectez-vous avec l'identifiant et le mot de passe provisoire ci-dessus.\n"
  printf "   3. Choisissez votre mot de passe, puis scannez le QR code avec une application\n"
  printf "      d'authentification (FreeOTP, Aegis, Google Authenticator, KeePassXC...).\n"
  printf "   4. Créez votre première intervention, ou partez d'un fichier Excel, Word ou PDF.\n"
  printf "      Les comptes de l'équipe se créent dans l'onglet Comptes.\n"
  if [[ $CLOCK_WARN == 1 ]]; then
    printf "   %s!%s Synchronisez l'horloge du serveur (timedatectl set-ntp true) avant l'étape 3.\n" "$Y" "$N"
  fi
  rule
fi
printf '  %sAu quotidien%s\n' "$B" "$N"
printf '   État             systemctl status mind-mapper-api\n'
printf '   Journaux         journalctl -u mind-mapper-api -f\n'
printf '   Mise à jour      sudo bash %s   (sauvegarde automatique avant)\n' "$SCRIPT_NAME"
printf '   Accès perdu      sudo mind-mapper-secours   (en root : mot de passe ou TOTP perdu, compte bloqué)\n'
printf '   Désinstallation  sudo bash %s --uninstall\n' "$SCRIPT_NAME"
printf '   Journal de cette installation : %s\n' "$INSTALL_LOG"
rule
exit 0
