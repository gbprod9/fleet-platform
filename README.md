# Plateforme de gestion de flotte

Application web de gestion de flotte pour garages et entreprises de transport : suivi des véhicules,
des réparations et des entretiens, avec photos, coûts, inspections PEP et rôles avec permissions.
Conçue pour les flottes de 500 véhicules et plus. Flask + SQLite, installable en quelques minutes
sur Debian / Ubuntu (conteneur LXC, serveur ou Docker).

## Fonctionnalités

- **Véhicules** : fiche complète (unité, marque, modèle, année, VIN, kilométrage), photo de profil
  affichée sur la fiche et en miniature dans la liste, dépôts, statuts (actif, en réparation, retiré).
- **Interventions** : réparations, entretiens et inspections, avec titre, description, kilométrage,
  mécanicien, coûts de main-d'œuvre et de pièces, verrouillage après validation, photos jointes
  à la création comme en modification.
- **Inspections PEP** : listes de vérification du Guide de vérification mécanique de la SAAQ,
  remplissables dans l'application, adaptées à chaque catégorie (véhicule lourd, pick-up, auto,
  remorque, autre — génératrice, compresseur). Chaque point : Conforme / Non conforme / Sans objet,
  avec note ; résultat global automatique, photos jointes, impression.
- **Entretien préventif** : plans d'entretien par véhicule (tâches, intervalles en km et en jours),
  échéances à venir et en retard, saisie rapide de l'intervention depuis l'échéance.
- **Photos** : jointes aux interventions et aux inspections, ré-encodées (max 2560 px, JPEG qualité 85,
  miniature 360 px), métadonnées EXIF retirées, servies uniquement aux utilisateurs connectés.
- **Rôles et permissions** : 33 permissions granulaires, rôles administrateur, gérant, mécanicien et
  chauffeur (et rôles personnalisés), limitation par dépôt pour les gérants.
- **Sécurité** : mots de passe de 12 caractères minimum, verrouillage après 5 échecs, 2FA TOTP volontaire
  par défaut (obligatoire seulement pour les rôles choisis par l'administrateur), journal d'audit en ajout
  seulement, protection CSRF, en-têtes CSP stricts, aucune ressource externe (Leaflet hébergé localement).
- **Carte et kilométrage** : positions des véhicules sur carte, synchronisation Geotab
  (mode simulation et mode réel expérimental).
- **Imports CSV** : véhicules et employés, avec vérification complète avant l'importation (rien n'est
  enregistré si une ligne est invalide), modèles téléchargeables, format Excel français accepté.
- **Sauvegardes** : automatique chaque nuit (14 jours conservés), restauration complète (base + photos).

## Captures d'écran

Captures à venir — elles seront ajoutées ici.

## Télécharger

- **Code source** : ce dépôt (bouton vert **Code** → **Download ZIP** pour tout télécharger en zip).
- **Archive prête à installer** : `fleet-platform-v8.zip` à la racine du dépôt — dézipper, puis
  `sudo ./install.sh --http-direct`.

## Version Windows

La même application, en un seul fichier `fleet-platform.exe` : double-cliquer
dessus démarre l'app en local et ouvre le navigateur. Aucun internet requis,
aucun serveur à installer. Les données (base SQLite, photos) vivent dans un
dossier `data` à côté de l'exécutable ; remplacer l'exe par une nouvelle
version conserve les données.

- **Obtenir l'exécutable** : onglet **Actions** du dépôt → workflow
  **Build Windows** → dernier lancement réussi → **Artifacts** →
  `fleet-platform-windows` (ou directement dans les **Releases** quand une
  Release est publiée, l'exe y est attaché automatiquement).
- **Construire soi-même** : sur Windows avec Python 3.12,
  double-cliquer sur `windows\build-windows.bat` (sortie :
  `dist\fleet-platform.exe`).
- **Premier lancement** : un compte admin est créé, l'identifiant (`admin`)
  et le mot de passe temporaire s'affichent dans la console et sont aussi
  écrits dans `premier-lancement-mot-de-passe.txt` ; le mot de passe doit
  être changé à la première connexion.
- **Détails** : voir `windows/README.md` (sauvegarde, mise à jour, options
  `--port`, `--data-dir`, `--no-browser`).

## Nouveautés

**2.4.1** — les photos iPhone au format HEIC sont désormais acceptées (interventions, photo de véhicule, PEP) : elles sont converties en JPEG comme les autres formats, avec les métadonnées EXIF retirées. Nouveautés 2.4.0 : photos dans le formulaire « Nouvelle intervention » (et en modification) pour
mécanicien, gérant et administrateur, avec téléversement après la création ; photo de profil sur la
fiche de chaque véhicule (affichée en haut de la fiche et en miniature dans la liste, remplaçable ou
retirable) ; inspections PEP remplissables dans l'application (listes de vérification SAAQ par
catégorie : véhicule lourd, pick-up, auto, remorque, autre — génératrice, compresseur — avec résultat
global Conforme / À corriger, photos jointes et impression) ; 2FA désormais optionnelle par défaut —
l'administrateur choisit dans « Sécurité » quels rôles doivent s'inscrire à la 2FA, l'activation
volontaire reste possible pour tous, et un administrateur peut désactiver la 2FA d'un compte
(« Utilisateurs » → « Réinitialiser la 2FA »). Nouveautés 2.3.0 : correction de la boucle de session au premier login : après un login réussi,
l'application vérifie désormais que le cookie de session a bien été enregistré par le navigateur
avant d'afficher l'écran de changement de mot de passe ; si le cookie n'a pas collé, un message
clair explique la cause probable (accès HTTP direct au lieu de HTTPS) au lieu de boucler vers le
login. Le formulaire de changement de mot de passe (et la configuration 2FA) garde l'erreur visible
sans renvoyer au login sans explication. Nouveau mode `--http-direct` : accès direct en HTTP sur
`http://<IP-DU-CONTENEUR>/` (port 80, sans proxy ; `COOKIE_SECURE=0` et capacité
`CAP_NET_BIND_SERVICE` pour écouter le port 80 sans tourner en root). Nouveautés 2.2.0 : option `--nginx` (votre propre Nginx comme reverse proxy,
port au choix avec `--port`, bloc de configuration affiché à la fin) ; correction de la cause
racine de l'échec d'installation « Permission denied » sur `manage.py` (les droits du code
installé sont désormais remis en ordre explicitement après la copie) ; le fichier unit systemd
est toujours écrit, même en mode `--no-system`. Nouveautés 2.1.0 : déploiement via Cloudflare
Tunnel (`install.sh --cloudflare-tunnel`, écoute sur `0.0.0.0:8000`, bloc `config.yml` affiché
à la fin) ; l'installation ne bloque plus jamais si les ports 80/443 sont occupés ; code QR
pour la 2FA ; Leaflet hébergé localement (plus de CDN) ; compteur anti-force-brute en base de
données (fonctionne avec plusieurs processus gunicorn) ; mode réel Geotab marqué expérimental,
avec confirmation explicite avant chaque synchronisation.

## Installation (serveur Debian ou Ubuntu)

    unzip fleet-platform.zip && cd fleet-platform
    sudo ./install.sh

Le script pose trois questions (nom de l'entreprise, domaine public ou réseau local, identifiant admin), puis fait tout le reste :
Python, utilisateur système dédié, secrets générés, base de données, compte administrateur, service qui redémarre seul,
HTTPS (Caddy : certificat Let's Encrypt si vous donnez un domaine, certificat interne sur réseau local), sauvegarde chaque
nuit à 2 h 30 (14 jours conservés dans /var/backups/fleet). À la fin il affiche l'adresse et le mot de passe temporaire de l'admin.
Options : `--yes` (aucune question), `--name`, `--domain`, `--admin-user`, `--no-proxy` (vous avez déjà votre propre serveur HTTPS),
`--cloudflare-tunnel` (exposition via Cloudflare Tunnel, voir la section dédiée), `--nginx` (votre propre Nginx comme reverse proxy,
voir la section dédiée ; compatible avec `--port` et `--bind`), `--http-direct` (accès direct en HTTP sur le port 80,
voir la section dédiée ; compatible avec `--port` et `--bind`), `--port` (port d'écoute de gunicorn, par défaut 8000),
`--bind` (adresse d'écoute, par défaut 127.0.0.1, 0.0.0.0 avec `--cloudflare-tunnel`). Le port choisi est respecté dans tous
les modes (normal, `--cloudflare-tunnel`, `--nginx`, `--no-proxy`, `--update`). Si un serveur web occupe déjà les ports 80/443,
Caddy n'est pas installé et un exemple de configuration Nginx est affiché ; l'installation ne bloque jamais sur le proxy.
En mise à jour, l'adresse d'écoute et le port du service existant sont conservés sauf si `--bind` ou `--port` sont redonnés.

## Déploiement avec Cloudflare Tunnel

Pour exposer l'application depuis un conteneur LXC, sans Nginx ni Caddy devant :

    sudo ./install.sh --cloudflare-tunnel --domain flotte.example.com

Le script installe l'application comme d'habitude, mais n'installe pas Caddy : gunicorn écoute sur `0.0.0.0:8000`
(le tunnel pointe vers l'adresse IP du conteneur, pas vers 127.0.0.1). À la fin, il affiche le bloc `config.yml`
exact pour cloudflared :

    tunnel: <ID-DU-TUNNEL>
    credentials-file: /chemin/vers/credentials.json
    ingress:
      - hostname: flotte.example.com
        service: http://<IP-DU-CONTENEUR>:8000
      - service: http_status:404

Cloudflare termine le HTTPS côté navigateur : les cookies Secure fonctionnent, et `FLEET_PROXY_HOPS=1`
fait lire la vraie adresse IP et le vrai protocole depuis les en-têtes `X-Forwarded-For` et
`X-Forwarded-Proto` transmis par le tunnel. L'en-tête `CF-Connecting-IP` n'est pas utilisé comme source
de confiance (il peut être falsifié par un appelant direct).

**Important :** l'accès direct en HTTP à `http://<IP-DU-CONTENEUR>:8000` ne permet pas de se connecter :
les cookies de session sont marqués Secure et exigent HTTPS. Passez toujours par le tunnel.

## Déploiement derrière votre propre Nginx + Cloudflare Tunnel

Si vous avez déjà Nginx avec votre propre configuration (et un tunnel Cloudflare déjà en place) :

    sudo ./install.sh --nginx --port 8123 --domain flotte.example.com

Le script n'installe pas Caddy et ne touche pas aux ports 80/443 : gunicorn écoute sur `127.0.0.1:8123`
(le port est au choix ; `--bind` permet de changer l'adresse d'écoute si Nginx tourne ailleurs).
À la fin, il affiche un bloc de configuration Nginx complet, prêt à coller :

    server {
        listen 80;
        server_name flotte.example.com;

        location / {
            proxy_pass http://127.0.0.1:8123;
            proxy_set_header Host $host;
            proxy_set_header X-Forwarded-For $remote_addr;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_read_timeout 120s;
            client_max_body_size 25m;
        }
    }

Adaptez `server_name` et le TLS à votre configuration existante (si votre Nginx sert déjà en HTTPS,
ajoutez le même bloc `location` dans votre `server 443` existant). Cloudflare Tunnel pointe ensuite
vers Nginx (ou directement vers l'application sur `127.0.0.1:8123`, au choix — le tunnel est déjà
configuré de votre côté, il suffit que la cible réponde sur le port choisi).

## Déploiement en HTTP direct (port 80)

Pour ouvrir l'application directement avec `http://<IP-DU-CONTENEUR>/`, sans Nginx ni tunnel devant :

    sudo ./install.sh --http-direct

Gunicorn écoute alors sur `0.0.0.0:80` (port au choix avec `--port`, ex. `--http-direct --port 8080`).
Le service tourne sous l'utilisateur système `fleet` (pas en root) : le fichier unit ajoute
`AmbientCapabilities=CAP_NET_BIND_SERVICE` et `CapabilityBoundingSet=CAP_NET_BIND_SERVICE` quand
le port choisi est inférieur à 1024, ce qui autorise l'écoute d'un port privilégié.

**Point important — cookies et TLS :** le port 80, c'est du HTTP sans chiffrement. Avec
`COOKIE_SECURE=1`, le navigateur refuserait le cookie de session en HTTP et la boucle
login → changement de mot de passe → « session expirée » reviendrait. En mode `--http-direct`,
l'installateur met donc `COOKIE_SECURE=0` dans `/etc/fleet/fleet.env` et affiche un avertissement.

Deux cas à distinguer :
- **Réseau local seulement :** gardez `COOKIE_SECURE=0`. N'exposez jamais ce mode HTTP direct
  sur Internet sans tunnel ni proxy HTTPS.
- **Derrière Cloudflare Tunnel :** le tunnel termine le TLS côté navigateur, qui voit alors du
  HTTPS : remettez `COOKIE_SECURE=1` dans `/etc/fleet/fleet.env`, puis `sudo systemctl restart fleet`.
  Le tunnel pointe vers `http://<IP-DU-CONTENEUR>:80` (ou le port choisi).

Premiers pas : connexion, nouveau mot de passe, puis
**Utilisateurs > Importer des employés (CSV)** et **Véhicules > Importer (CSV)**. Un modèle de fichier est téléchargeable
dans chaque fenêtre. Le fichier est vérifié en entier avant l'importation : une seule ligne invalide et rien n'est enregistré.
La 2FA est volontaire par défaut ; pour l'exiger pour certains rôles : **Administration > Sécurité (2FA)**.

Mise à jour : dézipper la nouvelle version, puis `sudo ./install.sh --update` (sauvegarde automatique, données et réglages conservés).
Commandes : `sudo fleet-backup`, `sudo fleet-admin create-admin --username autre`, `sudo journalctl -u fleet -f`.
Réglages (Geotab, 2FA, durée de session...) : `/etc/fleet/fleet.env`, puis `sudo systemctl restart fleet`.

Autres modes : Docker (`docker build -t flotte .`, voir plus bas), ou à la main :

    pip install -r requirements.txt
    export FLEET_DATA_DIR=./data
    python manage.py create-admin --username admin --full-name "Votre nom"
    gunicorn -w 1 --threads 4 -b 127.0.0.1:8000 wsgi:app

Pour lancer à la main avec les réglages de l'installateur (et sur le port de votre choix), réutilisez
le fichier `/etc/fleet/fleet.env` généré par `install.sh` :

    set -a; . /etc/fleet/fleet.env; set +a
    /opt/fleet/venv/bin/gunicorn -w 1 --threads 4 -b 127.0.0.1:8123 wsgi:app

Remplacez `8123` par le port de votre choix ; l'application lit `FLEET_DATA_DIR` et `SECRET_KEY`
depuis le fichier de réglages, inutile de les redéfinir.

En production les cookies sont « Secure » : l'accès doit se faire en HTTPS (pour un essai local seulement :
`FLEET_ENV=development COOKIE_SECURE=0`).
Docker : `docker run -p 8000:8000 -v flotte-data:/data flotte`, derrière votre proxy HTTPS.

Données de démonstration (520 véhicules) : `FLEET_ENV=development COOKIE_SECURE=0 python manage.py seed-demo --vehicles 520`.
La commande est refusée en production; le mot de passe des comptes fictifs est généré au hasard et affiché une fois
(ou fixé par `FLEET_DEMO_PASSWORD`).

## Rôles et accès

Les permissions (33) sont stockées en base et modifiables dans « Rôles et permissions ». L'administrateur a toujours tout.

| Rôle | Peut faire |
|---|---|
| Mécanicien | Saisir des interventions, entretiens, photos; modifier les siennes tant qu'elles ne sont pas validées; voir ses propres coûts; saisir des inspections PEP. Ni carte, ni rapports, ni administration. |
| Gérant | Corriger les interventions, saisir les coûts, valider et verrouiller, gérer les plans d'entretien, rapports, exports, carte, inspections PEP. Limité à son dépôt si un dépôt lui est assigné. |
| Chauffeur | Voir son véhicule assigné et signaler un problème avec photos. |
| Administrateur | Tout : utilisateurs, rôles, dépôts, audit, déverrouillage d'interventions validées. |

Une intervention validée est verrouillée; seule la permission « repair.unlock » permet de la modifier ou de la rouvrir.
On peut créer des rôles personnalisés. Un non-administrateur ne peut accorder que des permissions qu'il possède.

## Photos et inspections PEP

- **Photos dans « Nouvelle intervention »** : le champ « Photos (facultatif) » (JPEG, PNG, WebP, PDF si
  autorisé) est présent à la création comme en modification, pour mécanicien, gérant et administrateur ;
  les fichiers sont téléversés juste après l'enregistrement, avec un message d'erreur par fichier en échec.
  Les photos restent aussi ajoutables depuis la fiche de l'intervention (« Ajouter des fichiers »).
- **Photo de profil du véhicule** : dans « Ajouter un véhicule » ou « Modifier la fiche », joignez une
  photo (JPEG, PNG ou WebP ; ré-encodée comme les photos d'intervention, métadonnées EXIF retirées).
  Elle s'affiche en haut de la fiche du véhicule et en miniature dans la liste ; elle se remplace en
  téléversant une nouvelle photo et se retire depuis « Modifier la fiche » → « Retirer la photo ».
- **Inspections PEP** : depuis la fiche d'un véhicule, « Nouvelle inspection PEP » ouvre la liste de
  vérification du Guide de vérification mécanique de la SAAQ, adaptée à la catégorie du véhicule :
  véhicule lourd, pick-up, auto, remorque (sans les points moteur), autre (génératrice, compresseur).
  Chaque point se coche Conforme / Non conforme / Sans objet, avec une note facultative ; le résultat
  global est « Conforme » sauf si un point est non conforme (« À corriger »). Kilométrage ou heures,
  mécanicien, notes générales et photos jointes à l'inspection. Les inspections sont listées sur la
  fiche du véhicule et dans « Inspections PEP » (liste globale) ; une inspection terminée se consulte
  en lecture, se modifie et s'imprime. Les modèles de listes vivent en base (`pep_templates`) et le
  serveur sert celui de la catégorie choisie.

## Sécurité

Mots de passe de 12 caractères minimum (3 types), mot de passe temporaire à changer à la première connexion,
verrouillage après 5 échecs (15 min), expiration après 30 min d'inactivité (12 h maximum), 2FA par application
(TOTP, avec code QR à scanner à la configuration) : volontaire par défaut, obligatoire seulement pour les rôles
choisis par l'administrateur dans « Sécurité (2FA) » (ou via la variable d'environnement `REQUIRE_2FA_ROLES`,
qui l'emporte si elle est définie),
limitation des tentatives par adresse IP en base de données (fonctionne avec plusieurs processus gunicorn),
protection CSRF, en-têtes CSP stricts (aucun CDN : Leaflet est hébergé localement),
journal d'audit en ajout seulement (déclencheurs SQL), photos ré-encodées (métadonnées EXIF retirées), fichiers
servis uniquement après authentification, exports CSV protégés contre l'injection de formules.

## Configuration (variables d'environnement)

FLEET_DATA_DIR, SECRET_KEY (sinon générée dans data/.secret_key; à conserver : elle chiffre les secrets 2FA),
APP_NAME, CURRENCY, COOKIE_SECURE, SESSION_IDLE_MINUTES, SESSION_MAX_HOURS, MAX_UPLOAD_MB, REQUIRE_2FA_ROLES,
PASSWORD_MIN_LENGTH, LOCKOUT_THRESHOLD, LOCKOUT_MINUTES, MAINT_SOON_KM, MAINT_SOON_DAYS, FLEET_PROXY_HOPS
(1 derrière un proxy, pour lire la vraie adresse IP).

## Geotab

Désactivé tant qu'aucun compte n'est configuré. Mode simulation : `GEOTAB_MODE=simulation`. Mode réel :
`GEOTAB_MODE=live GEOTAB_DATABASE=... GEOTAB_USER=... GEOTAB_PASSWORD=...` (idéalement un compte de service en
lecture seule), puis renseigner l'identifiant d'appareil Geotab sur chaque fiche véhicule et utiliser
« Synchroniser Geotab » sur la carte.

**Le mode réel est expérimental : il n'a jamais été testé contre un vrai compte.** La synchronisation réelle
exige une confirmation explicite : une case à cocher dans l'interface à chaque synchronisation, ou
`GEOTAB_LIVE_CONFIRMED=1` dans `/etc/fleet/fleet.env` (puis `systemctl restart fleet`). Validez-le sur un
petit groupe de véhicules avant le déploiement général.

## Sauvegardes

    python manage.py backup /chemin/sauvegarde.db      # copie cohérente à chaud
    # puis copier aussi le dossier data/uploads (photos)

Planifiez-le chaque nuit (cron) et conservez les copies hors du serveur. La sauvegarde installée
(`sudo fleet-backup`, automatique chaque nuit à 2 h 30) copie la base et les photos dans
`/var/backups/fleet` (14 jours conservés) et ne dépend d'aucun réseau.

Restauration (base + photos) dans un répertoire de données propre :

    mkdir /chemin/nouveau-data
    cp /var/backups/fleet/fleet-AAAA-MM-JJ-HHMMSS.db /chemin/nouveau-data/fleet.db
    tar -xzf /var/backups/fleet/uploads-AAAA-MM-JJ-HHMMSS.tar.gz -C /chemin/nouveau-data
    FLEET_DATA_DIR=/chemin/nouveau-data gunicorn -w 1 --threads 4 -b 127.0.0.1:8000 wsgi:app

L'application applique les migrations au démarrage et les données sont intactes : vérifiez le nombre
de véhicules et l'ouverture d'une photo après la restauration. Pour remettre le service en place,
restaurez plutôt `/var/lib/fleet` puis `sudo systemctl restart fleet`.

## Dépannage

### Boucle login → changement de mot de passe → « session expirée »

Symptôme : après un login réussi, l'écran de changement de mot de passe s'affiche, mais le
nouveau mot de passe n'est jamais enregistré et l'application revient au login avec
« Votre session a expiré. Veuillez vous reconnecter. », en boucle.

Cause : le cookie de session n'a pas été enregistré par le navigateur. En production, le cookie
est marqué `Secure` (`COOKIE_SECURE=1`) : le navigateur le refuse si l'application est ouverte
en **HTTP direct sur l'adresse IP** du conteneur, au lieu de **HTTPS via le domaine** (tunnel
Cloudflare ou proxy HTTPS). Le login semblait réussir parce que l'écran de changement de mot de
passe s'affichait à partir de la réponse du login, sans que la session soit vérifiée.

Solutions :
1. Ouvrez l'application via votre domaine en HTTPS (tunnel Cloudflare ou Nginx), pas via
   l'adresse IP en HTTP. Depuis la version 2.3.0, l'application vérifie la session juste après
   le login et affiche un message clair si le cookie n'a pas collé, au lieu de boucler.
2. Pour un essai local seulement : `COOKIE_SECURE=0` dans `/etc/fleet/fleet.env`, puis
   `sudo systemctl restart fleet`. Ne pas utiliser en production exposée.
3. Cas particulier — accès direct en HTTP sur le port 80 : utilisez le mode `--http-direct`
   (`sudo ./install.sh --http-direct`), qui met `COOKIE_SECURE=0` automatiquement et autorise
   l'écoute du port 80 sans tourner en root (voir la section « Déploiement en HTTP direct »).
   Si vous placez ensuite un tunnel Cloudflare devant, remettez `COOKIE_SECURE=1` puis redémarrez
   le service, puisque le navigateur voit alors du HTTPS.

Vérification rapide (le cookie doit être renvoyé par le navigateur) :

    curl -s -c cookies.txt -b cookies.txt -H 'X-Requested-With: fleet' \
      -H 'Content-Type: application/json' \
      -d '{"username":"admin","password":"<temporaire>"}' \
      https://votre-domaine/api/v1/auth/login
    curl -s -b cookies.txt -H 'X-Requested-With: fleet' https://votre-domaine/api/v1/auth/me
    curl -s -b cookies.txt -H 'X-Requested-With: fleet' -H 'Content-Type: application/json' \
      -d '{"current_password":"<temporaire>","new_password":"N0uveau!MotDePasse9"}' \
      -X POST https://votre-domaine/api/v1/auth/change-password
    curl -s -b cookies.txt -H 'X-Requested-With: fleet' https://votre-domaine/api/v1/auth/me

Le dernier appel doit montrer `"must_change_password": false`. Si `/auth/me` répond 401
sans cookie, c'est que le cookie n'a pas été enregistré : vérifiez l'accès en HTTPS.

## Évolution

Migrations SQL numérotées dans `fleet/migrations/`. Le moteur SQLite est isolé dans `fleet/db.py` : au-delà de
plusieurs dizaines d'utilisateurs simultanés ou pour plusieurs serveurs, migrer vers PostgreSQL. API versionnée sous `/api/v1`.

## Limites connues

- L'installeur est testé en mode `--no-system` (réglages, base, compte admin, sauvegarde, mise à jour).
  Les étapes qui touchent au système (apt, systemd, Caddy, cron) n'ont pas pu être exécutées là où il a été
  écrit : faites le premier essai sur un conteneur LXC neuf, avec `--cloudflare-tunnel` si vous exposez via
  Cloudflare Tunnel.
- L'importation crée un mot de passe temporaire par employé; il faut les transmettre de façon sécuritaire (la liste est téléchargeable une seule fois).
- La 2FA se configure par code QR ou par clé manuelle.
- La carte charge ses tuiles depuis OpenStreetMap (tile.openstreetmap.org) : la carte elle-même (Leaflet)
  est hébergée localement, mais les tuiles demandent un accès réseau.
- Géolocalisation en direct et alertes ne sont pas incluses (positions à la synchronisation).

## Tests

    python -m unittest discover -s tests -t .
