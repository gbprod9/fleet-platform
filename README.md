# fleet-platform 

Voici les étapes, dans l'ordre :

**1. Prépare un LXC Debian neuf (pour le test)**
Juste un conteneur propre, avec accès internet. C'est là que tu testes avant ta prod.

**2. Envoie le zip dans le LXC et dézippe-le**

```bash
unzip fleet-platform-v5.zip
cd fleet-platform
```

**3. Lance l'installateur**

```bash
sudo ./install.sh --cloudflare-tunnel
```

Il va te poser 3 questions : nom de l'entreprise, ton domaine, et l'identifiant admin. Tout le reste est automatique (utilisateur dédié, venv, secrets, service systemd, sauvegarde de nuit).

À la fin, il affiche le mot de passe admin temporaire **une seule fois** — note-le tout de suite. Il affiche aussi ton bloc `config.yml` pour Cloudflare.

**4. Configure ton tunnel Cloudflare**
Dans ta config cloudflared, ajoute :

```yaml
- hostname: ton-domaine.com
  service: http://<IP-DE-TA-LXC>:8000
```

C'est l'IP de la LXC, pas 127.0.0.1 — comme tu me l'as dit.

**5. Connecte-toi**
Va sur ton domaine, logue-toi avec l'admin et le mot de passe temporaire. Première connexion : nouveau mot de passe obligatoire, puis configure la 2FA — tu peux maintenant scanner le code QR.

**6. Importe tes données**
Dans l'app : Utilisateurs > Importer (CSV), puis Véhicules > Importer (CSV). Fais un aperçu (`dry run`) avant l'import pour vrai.

Si tout roule dans le LXC de test, tu refais les mêmes étapes dans ton LXC de prod. Et si l'installateur bloque quelque part, copie-moi le message d'erreur — je regarde ça avec toi.
