"""Modeles de listes de verification PEP (programme d'entretien preventif /
verification mecanique SAAQ).

Les modeles sont des donnees : ils vivent dans la table pep_templates (remplie
par sync_templates au demarrage, comme les roles et permissions) et le serveur
sert le modele de la categorie du vehicule. La liste n'est donc pas codee en
dur dans le JavaScript.

Section "b. Moteur en marche" : items transcrits du formulaire papier SAAQ
de l'utilisateur (24 points). Les autres sections reprennent les points de
controle standards du Guide de verification mecanique de la SAAQ, adaptes
a chaque categorie : une remorque n'a pas de moteur (aucun item "moteur en
marche"), un equipement de type generatrice / compresseur a ses propres
points (production electrique ou air comprime).
"""

CATEGORIES = {
    "lourd": "Vehicule lourd",
    "pickup": "Pick-up",
    "auto": "Auto",
    "remorque": "Remorque",
    "autre": "Autre (generatrice, compresseur)",
}

# Categorie PEP proposee par defaut selon le type du vehicule ; modifiable a
# la saisie (un pick-up peut etre enregistre comme "car" dans la flotte).
KIND_TO_CATEGORY = {
    "truck": "lourd",
    "trailer": "remorque",
    "heavy_equipment": "lourd",
    "car": "auto",
    "other": "autre",
}

ITEM_STATUSES = ("conforme", "non_conforme", "sans_objet")
RESULTS = ("conforme", "a_corriger")

# Section "b. Moteur en marche" : transcription du formulaire papier SAAQ.
ENGINE_RUNNING = [
    "volant (jeu)",
    "demarrage au neutre",
    "commande d'accelerateur",
    "commande d'embrayage",
    "commande de freins",
    "frein de service",
    "freins de stationnement",
    "course de la pedale de frein",
    "essuie-glaces (fonctionnement)",
    "lave-glace (fonctionnement)",
    "chauffage, degivrage",
    "indicateur de vitesse et totalisateur",
    "eclairage du tableau de bord",
    "avertisseur sonore (klaxon)",
    "feux de jour",
    "phares de route",
    "phares de croisement",
    "feux de direction",
    "feux d'arret",
    "feux de position",
    "feux de plaque",
    "feux de detresse",
    "feux de recul",
    "tous les reflecteurs",
]

ENGINE_OFF_ASSIST = ["fonctionnement du systeme d'assistance"]

TEMPLATES = {
    "lourd": [
        ("a. Avant le demarrage - moteur arrete", [
            "Niveau d'huile moteur",
            "Niveau de liquide de refroidissement",
            "Niveau de liquide de direction assistee",
            "Courroies (tension et etat)",
            "Fuites apparentes (huile, carburant, liquide de refroidissement)",
            "Etat general du compartiment moteur",
        ]),
        ("b. Moteur en marche", ENGINE_RUNNING),
        ("c. Moteur arrete - freins hydrauliques assistes", ENGINE_OFF_ASSIST),
        ("d. Roues et pneus", [
            "Pneus (usure, coupures, pression)",
            "Roues et jantes (fissures, deformation)",
            "Boulons et ecrous de roue (serrage, manquants)",
            "Roues jumelees (ecartement, corps etrangers)",
            "Valve et bouchon de valve",
            "Roue de secours et equipement",
        ]),
        ("e. Direction", [
            "Volant (jeu excessif)",
            "Boitier de direction (fuites, fixation)",
            "Timonerie et rotules (jeu)",
            "Colonne de direction",
            "Direction assistee (fonctionnement)",
        ]),
        ("f. Suspension", [
            "Amortisseurs (fuites, fixation)",
            "Ancrages de suspension",
            "Lames de ressort (bris, deplacement)",
            "Brides et boulons en U",
            "Pieces de suspension (jeu, usure)",
            "Joints et coussinets",
        ]),
        ("g. Freins", [
            "Freins de service (efficacite, desequilibre)",
            "Freins de stationnement (efficacite)",
            "Conduites et flexibles de frein (fuites, usure)",
            "Reservoir et maitre-cylindre",
            "Temoins de freins au tableau de bord",
            "Frein moteur / ralentisseur (si equipe)",
        ]),
        ("h. Chassis et cadre", [
            "Cadre (fissures, deformation)",
            "Traverses et longerons",
            "Fixations de la carrosserie / caisse",
            "Garde-boue et bavettes",
        ]),
        ("i. Dispositifs d'attelage", [
            "Sellette d'attelage (verrouillage, jeu)",
            "Crochet d'attelage et goupille de securite",
            "Cables et chaines de securite",
            "Prise electrique de remorque",
        ]),
        ("j. Carrosserie et equipement", [
            "Retroviseurs (etat, ajustement)",
            "Pare-brise et vitres (fissures, visibilite)",
            "Portes et mecanismes de verrouillage",
            "Extincteur et trousse de premiers soins",
            "Triangle de signalisation",
        ]),
    ],
    "pickup": [
        ("a. Avant le demarrage - moteur arrete", [
            "Niveau d'huile moteur",
            "Niveau de liquide de refroidissement",
            "Courroies (tension et etat)",
            "Fuites apparentes (huile, carburant, liquide de refroidissement)",
            "Etat general du compartiment moteur",
        ]),
        ("b. Moteur en marche", ENGINE_RUNNING),
        ("c. Moteur arrete - freins hydrauliques assistes", ENGINE_OFF_ASSIST),
        ("d. Roues et pneus", [
            "Pneus (usure, coupures, pression)",
            "Roues et jantes (fissures, deformation)",
            "Boulons et ecrous de roue (serrage, manquants)",
            "Valve et bouchon de valve",
            "Roue de secours et equipement",
        ]),
        ("e. Direction", [
            "Volant (jeu excessif)",
            "Boitier de direction (fuites, fixation)",
            "Timonerie et rotules (jeu)",
            "Direction assistee (fonctionnement)",
        ]),
        ("f. Suspension", [
            "Amortisseurs (fuites, fixation)",
            "Ancrages de suspension",
            "Lames de ressort (bris, deplacement)",
            "Brides et boulons en U",
            "Pieces de suspension (jeu, usure)",
        ]),
        ("g. Freins", [
            "Freins de service (efficacite, desequilibre)",
            "Freins de stationnement (efficacite)",
            "Conduites et flexibles de frein (fuites, usure)",
            "Reservoir et maitre-cylindre",
            "Temoins de freins au tableau de bord",
        ]),
        ("h. Chassis et cadre", [
            "Cadre (fissures, deformation)",
            "Traverses et longerons",
            "Fixations de la carrosserie / caisse",
        ]),
        ("i. Dispositif d'attelage (si equipe)", [
            "Attelage de remorque (verrouillage, jeu)",
            "Chaines de securite",
            "Prise electrique de remorque",
        ]),
        ("j. Carrosserie et equipement", [
            "Retroviseurs (etat, ajustement)",
            "Pare-brise et vitres (fissures, visibilite)",
            "Portes et mecanismes de verrouillage",
            "Extincteur et trousse de premiers soins",
        ]),
    ],
    "auto": [
        ("a. Avant le demarrage - moteur arrete", [
            "Niveau d'huile moteur",
            "Niveau de liquide de refroidissement",
            "Courroies (tension et etat)",
            "Fuites apparentes (huile, carburant, liquide de refroidissement)",
            "Etat general du compartiment moteur",
        ]),
        ("b. Moteur en marche", ENGINE_RUNNING),
        ("c. Moteur arrete - freins hydrauliques assistes", ENGINE_OFF_ASSIST),
        ("d. Roues et pneus", [
            "Pneus (usure, coupures, pression)",
            "Roues et jantes (fissures, deformation)",
            "Boulons et ecrous de roue (serrage, manquants)",
            "Valve et bouchon de valve",
            "Roue de secours et equipement",
        ]),
        ("e. Direction", [
            "Volant (jeu excessif)",
            "Boitier de direction (fuites, fixation)",
            "Timonerie et rotules (jeu)",
            "Direction assistee (fonctionnement)",
        ]),
        ("f. Suspension", [
            "Amortisseurs (fuites, fixation)",
            "Ancrages de suspension",
            "Lames de ressort (bris, deplacement)",
            "Brides et boulons en U",
            "Pieces de suspension (jeu, usure)",
        ]),
        ("g. Freins", [
            "Freins de service (efficacite, desequilibre)",
            "Freins de stationnement (efficacite)",
            "Conduites et flexibles de frein (fuites, usure)",
            "Reservoir et maitre-cylindre",
            "Temoins de freins au tableau de bord",
        ]),
        ("h. Chassis et cadre", [
            "Cadre (fissures, deformation)",
            "Traverses et longerons",
            "Fixations de la carrosserie / caisse",
        ]),
        ("j. Carrosserie et equipement", [
            "Retroviseurs (etat, ajustement)",
            "Pare-brise et vitres (fissures, visibilite)",
            "Portes et mecanismes de verrouillage",
            "Extincteur et trousse de premiers soins",
        ]),
    ],
    "remorque": [
        ("a. Roues et pneus", [
            "Pneus (usure, coupures, pression)",
            "Roues et jantes (fissures, deformation)",
            "Boulons et ecrous de roue (serrage, manquants)",
            "Roues jumelees (ecartement, corps etrangers)",
            "Valve et bouchon de valve",
            "Roue de secours et equipement",
        ]),
        ("b. Freins", [
            "Freins de service (efficacite, desequilibre)",
            "Freins de stationnement / de secours",
            "Conduites et flexibles (fuites, usure)",
            "Reglage des freins",
            "Frein de rupture (cable et batterie)",
        ]),
        ("c. Suspension", [
            "Amortisseurs (fuites, fixation)",
            "Ancrages de suspension",
            "Lames de ressort (bris, deplacement)",
            "Brides et boulons en U",
            "Pieces de suspension (jeu, usure)",
            "Joints et coussinets",
        ]),
        ("d. Chassis et cadre", [
            "Cadre et longerons (fissures, deformation)",
            "Traverses",
            "Plancher",
            "Garde-boue et bavettes",
        ]),
        ("e. Dispositif d'attelage", [
            "Sellette / timon et verrouillage",
            "Goupille de securite",
            "Chaines de securite",
            "Prise electrique",
            "Cric et bequilles",
        ]),
        ("f. Eclairage et signalisation", [
            "Feux de position",
            "Feux d'arret",
            "Feux de direction",
            "Feux de plaque",
            "Feux de detresse",
            "Feux de recul",
            "Tous les reflecteurs",
        ]),
        ("g. Carrosserie", [
            "Portes et mecanismes de verrouillage",
            "Toit et parois",
            "Extincteur",
            "Triangle de signalisation",
        ]),
    ],
    "autre": [
        ("a. Moteur (generatrice, compresseur)", [
            "Demarrage",
            "Regime stable sous charge",
            "Arret d'urgence",
            "Fuites (huile, carburant)",
            "Niveaux (huile, carburant, liquide de refroidissement)",
            "Courroies",
            "Echappement",
            "Filtre a air",
        ]),
        ("b. Production (electricite / air comprime)", [
            "Tension / frequence de sortie (generatrice)",
            "Pression de sortie (compresseur)",
            "Disjoncteurs et protections",
            "Soupape de surete",
            "Prises, cables et raccords",
            "Boyaux (etat, fuites d'air)",
            "Voyants et alarmes",
        ]),
        ("c. Chassis, roues et attelage", [
            "Roues et pneus",
            "Attelage et goupille de securite",
            "Chaines de securite",
            "Chassis (fissures, corrosion)",
        ]),
        ("d. Securite", [
            "Protecteurs et gardes en place",
            "Etiquettes et pictogrammes",
            "Extincteur",
            "Mise a la terre (generatrice)",
        ]),
    ],
}


def sync_templates(conn):
    """Insere les modeles manquants (idempotent, comme permissions.sync)."""
    for category, sections in TEMPLATES.items():
        for section, items in sections:
            for pos, label in enumerate(items, 1):
                conn.execute(
                    "INSERT OR IGNORE INTO pep_templates (category, section, position, label) "
                    "VALUES (?, ?, ?, ?)", (category, section, pos, label))
    conn.commit()


def template_rows(db, category):
    """Modele d'une categorie, groupe par section, dans l'ordre du formulaire."""
    rows = db.execute(
        "SELECT id, section, position, label FROM pep_templates WHERE category = ? "
        "ORDER BY section, position", (category,)).fetchall()
    sections, seen = [], {}
    for r in rows:
        if r["section"] not in seen:
            seen[r["section"]] = {"section": r["section"], "items": []}
            sections.append(seen[r["section"]])
        seen[r["section"]]["items"].append(
            {"id": r["id"], "label": r["label"], "position": r["position"]})
    return sections


def compute_result(items):
    """Conforme sauf si au moins un point est non conforme."""
    return "a_corriger" if any(i.get("status") == "non_conforme" for i in items) else "conforme"
