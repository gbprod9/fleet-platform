#!/usr/bin/env bash
# Installeur de la plateforme de gestion de flotte (Debian / Ubuntu).
#
#   sudo ./install.sh                      installation guidée (3 questions, tout le reste est choisi pour vous)
#   sudo ./install.sh --yes                installation sans question (valeurs par défaut)
#   sudo ./install.sh --update             mise à jour depuis ce dossier (sauvegarde automatique avant)
#   sudo ./install.sh --cloudflare-tunnel  exposition via Cloudflare Tunnel (pas de Caddy, écoute sur 0.0.0.0)
#   sudo ./install.sh --nginx --port 8123    derrière votre propre Nginx (pas de Caddy, port au choix)
#   sudo ./install.sh --http-direct          accès direct en HTTP sur http://<IP-DU-CONTENEUR>/ (port 80, sans proxy)
#
# Options : --name "Ma Société"  --domain flotte.exemple.com  --admin-user admin  --no-proxy  --port 8000
#           --nginx  (votre Nginx sert de reverse proxy ; compatible avec --port et --bind)
#           --bind 0.0.0.0  (adresse d'écoute de gunicorn ; par défaut 127.0.0.1, 0.0.0.0 avec --cloudflare-tunnel)
#           --http-direct  (gunicorn écoute directement sur 0.0.0.0:80 ; compatible avec --port ;
#                           COOKIE_SECURE=0, HTTP non chiffré : réseau local seulement, ou derrière
#                           Cloudflare Tunnel — voir l'avertissement à la fin de l'installation)
#
# Ce que fait le script : installe Python, crée un utilisateur système dédié, installe l'application dans /opt/fleet,
# les données dans /var/lib/fleet, génère les secrets, crée le compte administrateur, installe un service systemd,
# configure HTTPS avec Caddy (certificat Let's Encrypt si vous donnez un domaine, certificat interne sinon) et
# programme une sauvegarde chaque nuit (14 jours conservés dans /var/backups/fleet).
# Avec --cloudflare-tunnel, aucun serveur HTTPS n'est installé : Cloudflare termine le TLS et le tunnel
# pointe vers l'adresse IP du conteneur, port 8000. Si les ports 80/443 sont déjà occupés, le script
# bascule automatiquement en mode sans proxy au lieu d'échouer.
set -euo pipefail

# --- emplacements (modifiables par variables d'environnement, surtout pour les essais) ---
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="${FLEET_INSTALL_DIR:-/opt/fleet}"
DATA_DIR="${FLEET_DATA_DIR_INSTALL:-/var/lib/fleet}"
ETC_DIR="${FLEET_ETC_DIR:-/etc/fleet}"
BACKUP_DIR="${FLEET_BACKUP_DIR:-/var/backups/fleet}"
BIN_DIR="${FLEET_BIN_DIR:-/usr/local/bin}"
SVC_USER="fleet"

NAME="" DOMAIN="" ADMIN_USER="" PORT="8000" PORT_GIVEN=0 BIND="127.0.0.1" BIND_GIVEN=0 ASSUME_YES=0 UPDATE=0 NO_PROXY=0 CLOUDFLARE_TUNNEL=0 NGINX=0 HTTP_DIRECT=0 NO_SYSTEM=0 SKIP_PIP=0

say()  { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[33mAttention : %s\033[0m\n' "$*" >&2; }
die()  { printf '\033[31mErreur : %s\033[0m\n' "$*" >&2; exit 1; }

port_open() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }  # bash seulement
ports_busy() {  # vrai si le port 80 ou 443 est déjà en écoute
  if command -v ss >/dev/null 2>&1; then
    ss -ltn 2>/dev/null | grep -qE ':(80|443)[[:space:]]'
  else
    port_open 80 || port_open 443
  fi
}

install_caddy() {
  # Installe et démarre Caddy. Retourne 0 en cas de succès, 1 sinon.
  # Jamais fatal : l'appelant bascule en mode sans proxy en cas d'échec.
  if ! command -v caddy >/dev/null 2>&1; then
    if ! apt-get install -y -qq caddy >/dev/null 2>&1; then
      apt-get install -y -qq debian-keyring debian-archive-keyring apt-transport-https gpg >/dev/null 2>&1 || return 1
      curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg || return 1
      curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list || return 1
      apt-get update -qq >/dev/null 2>&1 || return 1
      apt-get install -y -qq caddy >/dev/null 2>&1 || return 1
    fi
  fi
  local IP HOST SITE TLS
  IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
  HOST="$(hostname)"
  if [ -n "$DOMAIN" ]; then
    SITE="$DOMAIN"; TLS=""; URL="https://$DOMAIN"
  else
    SITE="https://$IP, https://$HOST"; TLS="tls internal"; URL="https://$IP"
  fi
  cat > /etc/caddy/Caddyfile <<EOF
$SITE {
	$TLS
	encode gzip
	request_body {
		max_size 25MB
	}
	reverse_proxy $BIND:$PORT
}
EOF
  systemctl enable caddy >/dev/null 2>&1
  systemctl restart caddy 2>/dev/null || return 1
  systemctl is-active --quiet caddy || return 1
  return 0
}

while [ $# -gt 0 ]; do
  case "$1" in
    --name) NAME="${2:-}"; shift 2 ;;
    --domain) DOMAIN="${2:-}"; shift 2 ;;
    --admin-user) ADMIN_USER="${2:-}"; shift 2 ;;
    --port) PORT="${2:-}"; PORT_GIVEN=1; shift 2 ;;
    --bind) BIND="${2:-}"; BIND_GIVEN=1; shift 2 ;;
    --nginx) NGINX=1; NO_PROXY=1; shift ;;
    --http-direct) HTTP_DIRECT=1; NO_PROXY=1; shift ;;
    --cloudflare-tunnel) CLOUDFLARE_TUNNEL=1; NO_PROXY=1; if [ "$BIND_GIVEN" = 0 ]; then BIND="0.0.0.0"; BIND_GIVEN=1; fi; shift ;;
    --yes|-y) ASSUME_YES=1; shift ;;
    --update) UPDATE=1; shift ;;
    --no-proxy) NO_PROXY=1; shift ;;
    --no-system) NO_SYSTEM=1; NO_PROXY=1; shift ;;   # essai : aucun service, aucun paquet système
    --skip-pip) SKIP_PIP=1; shift ;;
    -h|--help) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "Option inconnue : $1 (voir --help)" ;;
  esac
done

# Mode --http-direct : accès direct en HTTP sur http://<IP-DU-CONTENEUR>/.
# Port 80 et écoute sur toutes les interfaces par défaut (modifiable avec
# --port / --bind, quel que soit l'ordre des options sur la ligne de commande).
if [ "$HTTP_DIRECT" = 1 ]; then
  if [ "$PORT_GIVEN" = 0 ]; then PORT="80"; PORT_GIVEN=1; fi
  if [ "$BIND_GIVEN" = 0 ]; then BIND="0.0.0.0"; BIND_GIVEN=1; fi
fi

[[ "$PORT" =~ ^[0-9]{2,5}$ ]] || die "Port invalide."
[[ "$BIND" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "Adresse d'écoute invalide : $BIND (ex. 127.0.0.1 ou 0.0.0.0)."
if [ "$NO_SYSTEM" = 0 ]; then
  [ "$(id -u)" = 0 ] || die "Lancez ce script avec sudo : sudo ./install.sh"
  command -v apt-get >/dev/null || die "Ce script prend en charge Debian et Ubuntu (apt). Autre système : voir README, section Docker."
  command -v systemctl >/dev/null || die "systemd est requis."
fi

# --- mise à jour ou installation ---
[ -f "$ETC_DIR/fleet.env" ] && [ "$UPDATE" = 0 ] && { warn "Une installation existe déjà : passage en mode mise à jour (vos données et réglages sont conservés)."; UPDATE=1; }
[ "$UPDATE" = 1 ] && [ ! -f "$ETC_DIR/fleet.env" ] && die "Aucune installation trouvée dans $ETC_DIR : lancez sans --update."

# --- questions ---
ask() { # ask "question" "défaut" -> réponse
  local a=""
  if [ "$ASSUME_YES" = 0 ] && [ -t 0 ]; then read -r -p "$1 [$2] : " a || true; fi
  printf '%s' "${a:-$2}"
}
clean() { printf '%s' "$1" | tr -d '"\\$`\r\n' | cut -c1-80; }

if [ "$UPDATE" = 0 ]; then
  say "Configuration"
  [ -n "$NAME" ]       || NAME="$(ask "Nom de l'entreprise (affiché dans l'application)" "Gestion de flotte")"
  if [ "$CLOUDFLARE_TUNNEL" = 1 ]; then
    [ -n "$DOMAIN" ]   || DOMAIN="$(ask "Nom de domaine public (dans Cloudflare Tunnel, laisser vide si pas encore choisi)" "")"
  else
    [ -n "$DOMAIN" ]   || DOMAIN="$(ask "Nom de domaine public pour HTTPS (laisser vide pour un usage sur réseau local)" "")"
  fi
  [ -n "$ADMIN_USER" ] || ADMIN_USER="$(ask "Identifiant du compte administrateur" "admin")"
  NAME="$(clean "$NAME")"; [ -n "$NAME" ] || NAME="Gestion de flotte"
  [ -z "$DOMAIN" ] || [[ "$DOMAIN" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}$ ]] || die "Nom de domaine invalide : $DOMAIN"
  [ -n "$ADMIN_USER" ] || ADMIN_USER="admin"
  [[ "$ADMIN_USER" =~ ^[A-Za-z0-9_.@-]{3,60}$ ]] || die "Identifiant administrateur invalide (3 à 60 caractères : lettres, chiffres, . _ - @)."
fi

# --- paquets système ---
if [ "$NO_SYSTEM" = 0 ]; then
  say "Paquets système"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq python3 python3-venv python3-pip curl ca-certificates sqlite3 >/dev/null
fi
command -v python3 >/dev/null || die "python3 est introuvable."
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' || die "Python 3.10 ou plus récent est requis."

# --- utilisateur et dossiers ---
if [ "$NO_SYSTEM" = 0 ]; then
  id "$SVC_USER" >/dev/null 2>&1 || useradd --system --home-dir "$DATA_DIR" --shell /usr/sbin/nologin "$SVC_USER"
fi
mkdir -p "$INSTALL_DIR" "$DATA_DIR" "$ETC_DIR" "$BACKUP_DIR" "$BIN_DIR"
chmod 700 "$DATA_DIR" "$BACKUP_DIR"

# --- sauvegarde avant mise à jour ---
if [ "$UPDATE" = 1 ] && [ -x "$BIN_DIR/fleet-backup" ]; then
  say "Sauvegarde avant mise à jour"
  "$BIN_DIR/fleet-backup" || die "La sauvegarde a échoué : mise à jour annulée par prudence."
fi

# --- code ---
say "Installation de l'application dans $INSTALL_DIR"
for f in fleet manage.py wsgi.py requirements.txt static; do
  [ -e "$SRC/$f" ] || die "Fichier manquant dans le dossier d'installation : $f"
done
rm -rf "$INSTALL_DIR/fleet" "$INSTALL_DIR/static"
cp -r "$SRC/fleet" "$SRC/static" "$INSTALL_DIR/"
cp "$SRC/manage.py" "$SRC/wsgi.py" "$SRC/requirements.txt" "$INSTALL_DIR/"
find "$INSTALL_DIR" -name __pycache__ -type d -prune -exec rm -rf {} +

# Droits explicites : les fichiers sources peuvent arriver avec des modes
# restrictifs (ex. 640 dans l'archive zip) et cp les conserve. L'utilisateur
# du service doit pouvoir lire le code, quel que soit le mode d'origine.
# Sans ceci, la création du compte admin échoue avec « Permission denied »
# sur manage.py. Corrige aussi les droits à chaque mise à jour.
# Le venv est exclu : ses binaires (pip, python, gunicorn) doivent rester exécutables.
find "$INSTALL_DIR" -path "$INSTALL_DIR/venv" -prune -o -type d -exec chmod 755 {} +
find "$INSTALL_DIR" -path "$INSTALL_DIR/venv" -prune -o -type f -exec chmod 644 {} +

say "Dépendances Python"
if [ "$SKIP_PIP" = 1 ]; then
  [ -d "$INSTALL_DIR/venv" ] || python3 -m venv --system-site-packages "$INSTALL_DIR/venv"
else
  [ -d "$INSTALL_DIR/venv" ] || python3 -m venv "$INSTALL_DIR/venv"
  "$INSTALL_DIR/venv/bin/pip" install --quiet --upgrade pip
  "$INSTALL_DIR/venv/bin/pip" install --quiet -r "$INSTALL_DIR/requirements.txt"
fi
PY="$INSTALL_DIR/venv/bin/python"

# --- réglages (créés une seule fois, jamais écrasés) ---
# Mode --http-direct : accès en HTTP sans TLS. Avec COOKIE_SECURE=1, le navigateur
# refuserait le cookie de session en HTTP et la boucle login -> changement de mot
# de passe -> « session expirée » reviendrait : il faut COOKIE_SECURE=0 dans ce mode.
COOKIE_SECURE_VAL=1
if [ "$HTTP_DIRECT" = 1 ]; then COOKIE_SECURE_VAL=0; fi
if [ ! -f "$ETC_DIR/fleet.env" ]; then
  say "Génération des réglages et des secrets"
  SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
  umask 027
  cat > "$ETC_DIR/fleet.env" <<EOF
FLEET_ENV=production
FLEET_DATA_DIR=$DATA_DIR
SECRET_KEY=$SECRET
APP_NAME="$NAME"
CURRENCY=CAD
COOKIE_SECURE=$COOKIE_SECURE_VAL
FLEET_PROXY_HOPS=1
# 2FA : volontaire par defaut. Pour l'exiger pour certains roles, reglez-le dans
# l'application (Administration > Securite (2FA)). La variable ci-dessous, si
# elle est decomentee, l'emporte sur ce reglage :
#REQUIRE_2FA_ROLES=admin,manager
# Geotab : décommentez et remplissez quand votre compte sera prêt, puis : systemctl restart fleet
#GEOTAB_MODE=live
#GEOTAB_DATABASE=
#GEOTAB_USER=
#GEOTAB_PASSWORD=
# Le mode réel Geotab est expérimental : pour l'activer sans confirmation à chaque
# synchronisation, décommentez la ligne suivante (validez d'abord sur quelques véhicules).
#GEOTAB_LIVE_CONFIRMED=1
EOF
  umask 022
  if [ "$CLOUDFLARE_TUNNEL" = 1 ]; then
    # Le tunnel Cloudflare pointe vers l'IP du conteneur : l'application doit
    # écouter sur toutes les interfaces (voir BIND dans le service systemd).
    printf '# Cloudflare Tunnel : pointez le tunnel vers http://<IP-DU-CONTENEUR>:%s\n' "$PORT" >> "$ETC_DIR/fleet.env"
  fi
  if [ "$HTTP_DIRECT" = 1 ]; then
    # HTTP sans TLS : le cookie de session ne doit pas être marqué Secure,
    # sinon le navigateur le refuse et la connexion devient impossible.
    printf '# HTTP direct (sans TLS) : COOKIE_SECURE=0. Si vous placez ensuite un tunnel\n# Cloudflare devant (le navigateur voit alors du HTTPS), remettez COOKIE_SECURE=1\n# puis : systemctl restart fleet\n' >> "$ETC_DIR/fleet.env"
  fi
fi
# Mise à jour vers le mode --http-direct : le fichier de réglages n'est
# normalement jamais écrasé, mais COOKIE_SECURE=1 rendrait l'application
# inutilisable en HTTP direct — on l'ajuste, en le signalant clairement.
if [ "$UPDATE" = 1 ] && [ "$HTTP_DIRECT" = 1 ] && grep -q '^COOKIE_SECURE=1' "$ETC_DIR/fleet.env" 2>/dev/null; then
  warn "Mode --http-direct : COOKIE_SECURE passe à 0 dans $ETC_DIR/fleet.env (HTTP sans TLS, sinon la session ne s'établit pas)."
  sed -i 's/^COOKIE_SECURE=1/COOKIE_SECURE=0/' "$ETC_DIR/fleet.env"
fi
[ "$NO_SYSTEM" = 0 ] && { chown root:"$SVC_USER" "$ETC_DIR/fleet.env"; chmod 640 "$ETC_DIR/fleet.env"; }
[ "$NO_SYSTEM" = 0 ] && chown -R "$SVC_USER":"$SVC_USER" "$DATA_DIR"

# Exécute une commande avec les réglages, sous l'utilisateur du service.
as_fleet() {
  if [ "$NO_SYSTEM" = 0 ]; then
    runuser -u "$SVC_USER" -- env -C "$INSTALL_DIR" bash -c 'set -a; . "$0"; set +a; exec "$@"' "$ETC_DIR/fleet.env" "$@"
  else
    ( cd "$INSTALL_DIR" && set -a && . "$ETC_DIR/fleet.env" && set +a && "$@" )
  fi
}

# --- outils d'exploitation ---
cat > "$BIN_DIR/fleet-admin" <<EOF
#!/usr/bin/env bash
set -euo pipefail
cd "$INSTALL_DIR"
if [ "\$(id -u)" = 0 ] && id "$SVC_USER" >/dev/null 2>&1 && [ "$NO_SYSTEM" = 0 ]; then
  exec runuser -u "$SVC_USER" -- env -C "$INSTALL_DIR" bash -c 'set -a; . "$ETC_DIR/fleet.env"; set +a; exec "\$0" manage.py "\$@"' "$PY" "\$@"
fi
set -a; . "$ETC_DIR/fleet.env"; set +a
exec "$PY" manage.py "\$@"
EOF
cat > "$BIN_DIR/fleet-backup" <<EOF
#!/usr/bin/env bash
# Sauvegarde cohérente à chaud : base de données + photos. Conserve 14 jours.
set -euo pipefail
D="$BACKUP_DIR"; STAMP="\$(date +%Y%m%d-%H%M%S)"
mkdir -p "\$D"; umask 077
TMP="$DATA_DIR/.backup-\$STAMP.db"
"$BIN_DIR/fleet-admin" backup "\$TMP" >/dev/null
mv "\$TMP" "\$D/fleet-\$STAMP.db"
if [ -d "$DATA_DIR/uploads" ]; then tar -C "$DATA_DIR" -czf "\$D/uploads-\$STAMP.tar.gz" uploads; fi
find "\$D" -type f \\( -name 'fleet-*.db' -o -name 'uploads-*.tar.gz' \\) -mtime +14 -delete
echo "Sauvegarde : \$D/fleet-\$STAMP.db"
EOF
chmod 755 "$BIN_DIR/fleet-admin" "$BIN_DIR/fleet-backup"
if [ "$NO_SYSTEM" = 0 ]; then
  echo '30 2 * * * root /usr/local/bin/fleet-backup >/dev/null 2>&1' > /etc/cron.d/fleet-backup
  chmod 644 /etc/cron.d/fleet-backup
fi

# --- compte administrateur (première installation seulement) ---
ADMIN_PW=""
if [ "$UPDATE" = 0 ]; then
  say "Création du compte administrateur"
  OUT="$(as_fleet "$PY" manage.py create-admin --username "$ADMIN_USER" --full-name "Administrateur")"
  ADMIN_PW="$(printf '%s\n' "$OUT" | sed -n 's/.*mot de passe temporaire : //p' | head -1)"
  [ -n "$ADMIN_PW" ] || { printf '%s\n' "$OUT" >&2; die "Impossible de créer le compte administrateur."; }
else
  say "Migration de la base de données"
  as_fleet "$PY" -c "from fleet import create_app; create_app(); print('Base à jour.')"
fi

# --- service ---
# Le fichier unit est toujours écrit (dans /etc/systemd en mode normal, dans
# $ETC_DIR en mode --no-system, pour inspection) ; les commandes systemctl et
# le test de démarrage ne tournent qu'en mode normal. Le port (--port) et
# l'adresse (--bind) sont respectés dans tous les modes.
if [ "$NO_SYSTEM" = 0 ]; then
  SVC_FILE="/etc/systemd/system/fleet.service"
else
  SVC_FILE="$ETC_DIR/fleet.service"
fi
# En mise à jour, conserver l'adresse et le port du service existant si
# l'utilisateur ne les a pas redonnés explicitement.
if [ "$UPDATE" = 1 ] && [ -f "$SVC_FILE" ]; then
  OLD_BIND_PORT="$(sed -n 's/.*-b \([0-9.]*\):\([0-9]*\).*/\1 \2/p' "$SVC_FILE" | head -1)"
  if [ -n "$OLD_BIND_PORT" ]; then
    [ "$BIND_GIVEN" = 0 ] && BIND="${OLD_BIND_PORT%% *}"
    [ "$PORT_GIVEN" = 0 ] && PORT="${OLD_BIND_PORT##* }"
  fi
fi
say "Service systemd"
# Ports < 1024 (ex. 80 en mode --http-direct) : gunicorn tourne sous
# l'utilisateur système « fleet », il faut la capacité CAP_NET_BIND_SERVICE
# pour écouter un port privilégié sans être root. Vérifié : les capacités
# ambiantes survivent à NoNewPrivileges=yes, qui reste donc activé.
CAP_LINES=""
if [ "$PORT" -lt 1024 ]; then
  CAP_LINES="AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE"
fi
cat > "$SVC_FILE" <<EOF
[Unit]
Description=Plateforme de gestion de flotte
After=network.target

[Service]
User=$SVC_USER
Group=$SVC_USER
WorkingDirectory=$INSTALL_DIR
EnvironmentFile=$ETC_DIR/fleet.env
ExecStart=$INSTALL_DIR/venv/bin/gunicorn -w 1 --threads 4 --timeout 120 -b $BIND:$PORT wsgi:app
Restart=always
RestartSec=3
NoNewPrivileges=yes
$CAP_LINES
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=$DATA_DIR
ProtectKernelTunables=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes

[Install]
WantedBy=multi-user.target
EOF
if [ "$NO_SYSTEM" = 0 ]; then
  systemctl daemon-reload
  systemctl enable fleet >/dev/null 2>&1
  systemctl restart fleet
  # Même avec BIND=0.0.0.0, le service répond sur 127.0.0.1.
  for i in $(seq 1 30); do curl -fsS "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1 && break; sleep 1; done
  curl -fsS "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1 || { journalctl -u fleet -n 30 --no-pager >&2; die "Le service ne démarre pas (voir ci-dessus)."; }
else
  echo "Mode --no-system : fichier unit écrit dans $SVC_FILE (service non installé, non démarré)."
fi

# --- HTTPS (Caddy) ---
# L'installation ne doit jamais échouer à cause du proxy : si les ports 80/443
# sont occupés ou si Caddy ne s'installe pas, on bascule en mode sans proxy
# et on affiche les instructions pour le serveur existant.
URL="http://$BIND:$PORT (accès local seulement)"
PROXY_NOTE=""
[ "$NGINX" = 1 ] && PROXY_NOTE="nginx"   # votre Nginx sert de reverse proxy : pas de Caddy
if [ "$NO_PROXY" = 0 ] && [ "$UPDATE" = 0 ]; then
  if ports_busy && ! systemctl is-active --quiet caddy 2>/dev/null; then
    warn "Un serveur web utilise déjà les ports 80/443 : Caddy n'est pas installé, bascule en mode sans proxy."
    PROXY_NOTE="nginx"
  else
    say "HTTPS avec Caddy"
    if install_caddy; then
      PROXY_NOTE="caddy"
    else
      warn "Caddy n'a pas pu être installé ou démarré : bascule en mode sans proxy."
      PROXY_NOTE="nginx"
    fi
  fi
fi

# --- résumé ---
print_http_direct_warning() {
cat <<EOF

ATTENTION — accès HTTP non chiffré : l'application est exposée directement en
HTTP, sans TLS. À utiliser en réseau local seulement.
  - Si vous placez ensuite un tunnel Cloudflare devant (le navigateur voit alors
    du HTTPS), remettez COOKIE_SECURE=1 dans $ETC_DIR/fleet.env, puis :
    sudo systemctl restart fleet
  - Ne jamais exposer ce mode HTTP direct sur Internet sans tunnel ni proxy HTTPS.
EOF
}

print_nginx_block() {
cat <<EOF

Configuration Nginx (à adapter : server_name et TLS selon votre configuration existante) :
  server {
      listen 80;
      server_name ${DOMAIN:-flotte.example.com};

      location / {
          proxy_pass http://$BIND:$PORT;
          proxy_set_header Host \$host;
          proxy_set_header X-Forwarded-For \$remote_addr;
          proxy_set_header X-Forwarded-Proto \$scheme;
          proxy_read_timeout 120s;
          client_max_body_size 25m;
      }
  }

Si votre Nginx sert déjà en HTTPS, ajoutez le même bloc location dans votre
server 443 existant (avec vos certificats). Cloudflare Tunnel pointe ensuite
vers Nginx (ou directement vers l'application sur $BIND:$PORT, au choix).
EOF
}

say "Terminé"
if [ "$UPDATE" = 1 ]; then
  echo "Mise à jour terminée. Vos données et vos réglages sont intacts."
  echo "Une sauvegarde faite juste avant se trouve dans $BACKUP_DIR."
  [ "$NGINX" = 1 ] && print_nginx_block
  [ "$HTTP_DIRECT" = 1 ] && print_http_direct_warning
  exit 0
fi
LXC_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
if [ "$HTTP_DIRECT" = 1 ]; then
  if [ "$PORT" = 80 ]; then URL="http://$LXC_IP"; else URL="http://$LXC_IP:$PORT"; fi
fi
if [ "$CLOUDFLARE_TUNNEL" = 1 ]; then
  if [ -n "$DOMAIN" ]; then URL="https://$DOMAIN"; else URL="https://<votre-domaine> (voir le bloc Cloudflare ci-dessous)"; fi
fi
if [ "$NGINX" = 1 ] && [ -n "$DOMAIN" ]; then URL="https://$DOMAIN"; fi
cat <<EOF

  Adresse            : $URL
  Identifiant admin  : $ADMIN_USER
  Mot de passe       : $ADMIN_PW      <- affiché UNE SEULE FOIS, notez-le maintenant

À la première connexion : choix d'un nouveau mot de passe. La 2FA (application
d'authentification) est volontaire par défaut ; pour l'exiger pour certains rôles :
Administration > Sécurité (2FA).

Ensuite : Utilisateurs > Importer des employés (CSV), et Véhicules > Importer (CSV).

Commandes utiles
  Sauvegarde manuelle   : sudo fleet-backup        (automatique chaque nuit à 2 h 30, 14 jours conservés)
  Journaux              : sudo journalctl -u fleet -f
  Autre administrateur  : sudo fleet-admin create-admin --username autre
  Mise à jour           : dézipper la nouvelle version puis  sudo ./install.sh --update
  Réglages (Geotab...)  : $ETC_DIR/fleet.env  puis  sudo systemctl restart fleet
EOF
if [ -z "$DOMAIN" ] && [ "$PROXY_NOTE" = "caddy" ]; then
cat <<EOF

Certificat : sur réseau local, le certificat est signé par votre propre serveur. Le navigateur affichera un
avertissement la première fois : choisissez « Avancé » puis « Continuer ». Pour l'éviter sur tous les postes,
installez le certificat racine : /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt
EOF
fi
if [ "$PROXY_NOTE" = "nginx" ]; then
  if [ "$NGINX" = 1 ]; then
    print_nginx_block
  else
cat <<EOF

Votre serveur web existant doit servir HTTPS et transmettre vers http://$BIND:$PORT. Exemple Nginx :
  location / { proxy_pass http://$BIND:$PORT; proxy_set_header Host \$host;
               proxy_set_header X-Forwarded-For \$remote_addr; proxy_set_header X-Forwarded-Proto https;
               client_max_body_size 25m; }
EOF
  fi
fi
if [ "$CLOUDFLARE_TUNNEL" = 1 ]; then
cat <<EOF

Cloudflare Tunnel : pointez votre tunnel vers l'application, qui écoute sur $BIND:$PORT.
Exemple de config.yml pour cloudflared (remplacez l'IP par celle du conteneur si elle diffère) :
  tunnel: <ID-DU-TUNNEL>
  credentials-file: /chemin/vers/credentials.json
  ingress:
    - hostname: ${DOMAIN:-flotte.example.com}
      service: http://${LXC_IP:-<IP-DU-CONTENEUR>}:$PORT
    - service: http_status:404

Cloudflare termine le HTTPS côté navigateur : les cookies Secure fonctionnent.
L'accès direct en HTTP à http://${LXC_IP:-<IP-DU-CONTENEUR>}:$PORT ne permet pas de se connecter
(les cookies Secure exigent HTTPS) : passez toujours par le tunnel.
EOF
fi
[ "$NO_PROXY" = 1 ] && [ "$CLOUDFLARE_TUNNEL" = 0 ] && [ "$NGINX" = 0 ] && [ "$HTTP_DIRECT" = 0 ] && [ "$NO_SYSTEM" = 0 ] && echo "
Option --no-proxy : l'application écoute sur $BIND:$PORT. Placez-y votre propre serveur HTTPS (les cookies exigent HTTPS)."
[ "$HTTP_DIRECT" = 1 ] && print_http_direct_warning
exit 0
