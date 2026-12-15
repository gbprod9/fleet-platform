"""Catalogue des permissions, rôles par défaut et périmètre de données.

Les permissions sont des codes granulaires. Les rôles sont stockés en base et modifiables
par un administrateur (role.manage). Le rôle « admin » possède toujours toutes les permissions.
Les nouvelles permissions ajoutées dans une version future sont accordées automatiquement
aux rôles par défaut concernés au démarrage (voir sync).
"""

CATALOG = [
    ("vehicle.view", "Véhicules", "Consulter les véhicules de son périmètre"),
    ("vehicle.view_assigned", "Véhicules", "Consulter uniquement son véhicule assigné"),
    ("vehicle.create", "Véhicules", "Créer un véhicule"),
    ("vehicle.edit", "Véhicules", "Modifier la fiche d'un véhicule"),
    ("vehicle.odometer", "Véhicules", "Corriger le kilométrage"),
    ("repair.view", "Interventions", "Consulter les interventions"),
    ("repair.create", "Interventions", "Saisir une intervention (réparation, entretien, inspection)"),
    ("repair.edit_own", "Interventions", "Modifier ses interventions non validées"),
    ("repair.edit_any", "Interventions", "Corriger toute intervention non validée"),
    ("repair.cost_enter", "Interventions", "Saisir les coûts"),
    ("repair.validate", "Interventions", "Valider (verrouiller) une intervention"),
    ("repair.unlock", "Interventions", "Modifier ou rouvrir une intervention validée"),
    ("repair.delete", "Interventions", "Supprimer une intervention"),
    ("repair.report", "Interventions", "Signaler un problème sur son véhicule"),
    ("cost.view_all", "Coûts", "Voir tous les coûts"),
    ("cost.view_own", "Coûts", "Voir les coûts de ses propres interventions"),
    ("attachment.view", "Photos et documents", "Consulter les photos et documents"),
    ("attachment.upload_photo", "Photos et documents", "Téléverser des photos"),
    ("attachment.upload_document", "Photos et documents", "Téléverser des documents (PDF)"),
    ("attachment.delete_own", "Photos et documents", "Supprimer ses propres fichiers"),
    ("attachment.delete_any", "Photos et documents", "Supprimer tout fichier"),
    ("maintenance.view", "Entretien", "Consulter les plans et les échéances d'entretien"),
    ("maintenance.plan", "Entretien", "Gérer les plans d'entretien"),
    ("pep.view", "Inspections PEP", "Consulter les inspections PEP"),
    ("pep.create", "Inspections PEP", "Saisir et modifier une inspection PEP"),
    ("report.view", "Rapports", "Consulter le tableau de bord et les rapports de coûts"),
    ("report.export", "Rapports", "Exporter les données (CSV)"),
    ("map.view", "Carte et Geotab", "Consulter la carte de la flotte"),
    ("geotab.sync", "Carte et Geotab", "Synchroniser les données Geotab"),
    ("user.manage", "Administration", "Gérer les utilisateurs"),
    ("role.manage", "Administration", "Gérer les rôles et les permissions"),
    ("depot.manage", "Administration", "Gérer les dépôts"),
    ("audit.view", "Administration", "Consulter le journal d'audit"),
]
ALL = [c for c, _, _ in CATALOG]

SYSTEM_ROLES = {
    "admin": "Administrateur",
    "manager": "Gérant",
    "mechanic": "Mécanicien",
    "driver": "Chauffeur",
}

DEFAULTS = {
    # Gérant : supervise et corrige, valide, voit les coûts ; ne gère ni utilisateurs ni audit.
    "manager": {
        "vehicle.view", "vehicle.create", "vehicle.edit", "vehicle.odometer",
        "repair.view", "repair.create", "repair.edit_own", "repair.edit_any",
        "repair.cost_enter", "repair.validate",
        "cost.view_all",
        "attachment.view", "attachment.upload_photo", "attachment.upload_document",
        "attachment.delete_own",
        "maintenance.view", "maintenance.plan",
        "pep.view", "pep.create",
        "report.view", "report.export", "map.view", "geotab.sync",
    },
    # Mécanicien : saisie seulement (interventions, entretien, photos) ; coûts de ses propres saisies.
    "mechanic": {
        "vehicle.view", "repair.view", "repair.create", "repair.edit_own", "repair.cost_enter",
        "cost.view_own",
        "attachment.view", "attachment.upload_photo", "attachment.delete_own",
        "maintenance.view",
        "pep.view", "pep.create",
    },
    # Chauffeur : son véhicule, signalement de problème avec photos.
    "driver": {
        "vehicle.view_assigned", "repair.report",
        "attachment.view", "attachment.upload_photo",
    },
}


def sync(conn):
    """Crée les rôles système et accorde les nouvelles permissions aux rôles par défaut."""
    for code, label in SYSTEM_ROLES.items():
        conn.execute("INSERT OR IGNORE INTO roles (code, label, is_system) VALUES (?, ?, 1)", (code, label))
    known = {r[0] for r in conn.execute("SELECT code FROM permissions_known")}
    for code in ALL:
        if code in known:
            continue
        conn.execute("INSERT INTO permissions_known (code) VALUES (?)", (code,))
        for role, perms in DEFAULTS.items():
            if code in perms:
                conn.execute(
                    "INSERT OR IGNORE INTO role_permissions (role, permission) VALUES (?, ?)", (role, code))
    conn.commit()


def user_permissions(db, user):
    if user["role"] == "admin":
        return frozenset(ALL)
    rows = db.execute("SELECT permission FROM role_permissions WHERE role = ?", (user["role"],))
    return frozenset(r[0] for r in rows)


# ------------------------------------------------------ périmètre de données
def vehicle_scope(user, perms, alias="v"):
    """Fragment SQL limitant les véhicules visibles par l'utilisateur.

    - vehicle.view : tous les véhicules, ou ceux de son dépôt s'il est rattaché à un dépôt
      (l'administrateur voit toujours tout) ;
    - vehicle.view_assigned : uniquement le véhicule qui lui est assigné.
    """
    if "vehicle.view" in perms:
        if user["role"] != "admin" and user.get("depot_id"):
            return f"{alias}.depot_id = ?", [user["depot_id"]]
        return "1 = 1", []
    if "vehicle.view_assigned" in perms and user.get("vehicle_id"):
        return f"{alias}.id = ?", [user["vehicle_id"]]
    return "1 = 0", []


def scoped_vehicle(db, user, perms, vehicle_id):
    clause, params = vehicle_scope(user, perms)
    return db.execute(f"SELECT v.* FROM vehicles v WHERE v.id = ? AND {clause}", [vehicle_id] + params).fetchone()
