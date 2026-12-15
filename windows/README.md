# Version Windows

La même application que la version serveur (Linux), emballée en un seul
fichier `fleet-platform.exe` : double-cliquer dessus démarre l'app en local
et ouvre le navigateur. Aucun internet requis, aucune installation de
serveur. La base de données est SQLite, comme sur la version serveur.

## Obtenir l'exécutable

- **Le plus simple (GitHub Actions)** : sur le dépôt GitHub, onglet
  **Actions** → workflow **Build Windows** → dernier lancement réussi →
  **Artifacts** → `fleet-platform-windows` (télécharger le zip, puis
  extraire `fleet-platform.exe`).
- **Construire soi-même sur Windows** : Python 3.12 installé, puis
  double-cliquer sur `windows\build-windows.bat` depuis une copie du dépôt.
  L'exécutable est produit dans `dist\fleet-platform.exe`.
- **Depuis une Release** : quand une Release est publiée sur GitHub, le
  workflow y attache automatiquement `fleet-platform.exe`.

## Premier lancement

1. Double-cliquer sur `fleet-platform.exe`. Une fenêtre de console s'ouvre
   (c'est normal : c'est le serveur) et le navigateur s'ouvre sur
   http://127.0.0.1:8000/.
2. Au tout premier lancement, un compte admin est créé : l'identifiant
   (`admin`) et le mot de passe temporaire s'affichent dans la console et
   sont aussi écrits dans `premier-lancement-mot-de-passe.txt` à côté de
   l'exécutable. Le mot de passe doit être changé à la première connexion.
3. Pour arrêter l'application : Ctrl+C dans la fenêtre de console (ou
   fermer la fenêtre).

## Où sont les données

Dans le dossier `data` à côté de l'exécutable (`fleet.db`, photos dans
`uploads/`, clé secrète `.secret_key`). Si le dossier de l'exécutable
n'est pas inscriptible (ex. Program Files), les données vont dans
`%APPDATA%\FleetPlatform\data`. L'adresse et le dossier des données sont
affichés dans la console à chaque démarrage.

## Sauvegarde

Copier le dossier `data` ailleurs (clé USB, disque externe, dossier
réseau). Pour restaurer : remettre le dossier `data` à côté de
l'exécutable et relancer.

## Mise à jour

Remplacer simplement `fleet-platform.exe` par la nouvelle version. Les
données restent dans `data` et sont conservées ; les migrations de la base
s'appliquent automatiquement au démarrage.

## Options

- `fleet-platform.exe --port 8000` : changer le port (8000 par défaut ;
  si le port est occupé, le lanceur choisit le suivant automatiquement).
- `fleet-platform.exe --data-dir CHEMIN` : choisir le dossier des données.
- `fleet-platform.exe --no-browser` : ne pas ouvrir le navigateur.

## Notes

- L'application n'écoute que sur 127.0.0.1 (cet ordinateur seulement) :
  personne d'autre sur le réseau ne peut y accéder.
- La carte charge ses tuiles depuis OpenStreetMap : sans internet, la carte
  s'affiche sans fond, mais tout le reste fonctionne hors ligne.
- Certains antivirus signalent parfois les exécutables PyInstaller : c'est
  un faux positif connu de l'emballage, le code est celui de ce dépôt.
- Pour ajouter une icône à l'exécutable, ajouter un fichier `.ico` et
  l'option `icon=` dans `windows/fleet-platform.spec`.
