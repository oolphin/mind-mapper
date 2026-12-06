#!/bin/bash
# Fabrique la partie hors ligne d'une distribution : dépôt local des paquets système
# (avec toutes leurs dépendances) et wheels Python pour la version de Python de cette
# distribution. Lancé par la CI dans un conteneur de la distribution visée.
#   offline_part.sh /chemin/du/depot /dossier/de/sortie
set -euo pipefail
SRC=$1 OUT=$2
. /etc/os-release

if command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q
  apt-get install -y -q dpkg-dev
else
  if [[ ${VERSION_ID%%.*} == 9 && $ID != fedora ]]; then
    dnf -y -q module reset postgresql >/dev/null
    dnf -y -q module enable postgresql:16
  fi
  dnf -y -q install createrepo_c 'dnf-command(download)' 2>/dev/null || dnf -y -q install createrepo_c dnf-plugins-core
fi

LIST="$(bash "$SRC/install.sh" localhost --list-packages)"
KEY="$(sed -n 's/^KEY=//p' <<<"$LIST")"
PKGS="$(sed -n 's/^PKGS=//p' <<<"$LIST")"
[[ -n $KEY && -n $PKGS ]] || { echo "liste des paquets introuvable : $LIST" >&2; exit 1; }
echo "Distribution $KEY : $PKGS"
DEST="$OUT/$KEY"
rm -rf "$DEST"
mkdir -p "$DEST/repo" "$DEST/wheels"

if command -v apt-get >/dev/null; then
  # Statut dpkg vide : apt calcule la fermeture complète des dépendances, comme pour
  # un système nu, et ne fait que télécharger.
  : > /tmp/statut-vide
  mkdir -p "$DEST/repo/partial"
  # shellcheck disable=SC2086
  apt-get -q -y -o Dir::State::status=/tmp/statut-vide -o Dir::Cache::archives="$DEST/repo" \
    --download-only --no-install-recommends install $PKGS
  rm -rf "$DEST/repo/partial" "$DEST/repo/lock"
  (cd "$DEST/repo" && dpkg-scanpackages --multiversion . /dev/null > Packages && gzip -k9 Packages)
  apt-get install -y -q $(grep -o 'python3[^ ]*' <<<"$PKGS")
else
  # shellcheck disable=SC2086
  dnf -y -q download --resolve --alldeps --arch "$(uname -m)" --arch noarch --destdir "$DEST/repo" $PKGS curl
  createrepo_c -q "$DEST/repo"
  # shellcheck disable=SC2086
  dnf -y -q install $(grep -o 'python3[^ ]*' <<<"$PKGS")
fi

# Wheels Python pour la version de Python que l'installateur utilisera sur cette distribution
PY=""
for c in python3.14 python3.13 python3.12 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then PY=$c; break; fi
done
[[ -n $PY ]] || { echo "Python 3.12+ introuvable" >&2; exit 1; }
"$PY" -m venv /tmp/venv-wheels
/tmp/venv-wheels/bin/pip install -q --upgrade pip
/tmp/venv-wheels/bin/pip wheel -q -w "$DEST/wheels" "$SRC/api" setuptools wheel
rm -f "$DEST/wheels"/mind_mapper_api-*.whl
echo "$KEY : $(du -sh "$DEST/repo" | cut -f1) de paquets, $(ls "$DEST/wheels" | wc -l) wheels ($($PY --version))"
