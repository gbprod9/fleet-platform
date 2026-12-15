-- v8 : réglages, photo de véhicule, inspections PEP.
-- Les modèles de listes PEP sont des données : la table pep_templates est créée
-- ici et remplie par fleet.pep_templates.sync_templates() au démarrage (comme
-- les rôles et permissions dans permissions.sync).

CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

ALTER TABLE vehicles ADD COLUMN photo_name TEXT;
ALTER TABLE vehicles ADD COLUMN photo_thumb_name TEXT;

CREATE TABLE pep_templates (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL CHECK (category IN ('lourd', 'pickup', 'auto', 'remorque', 'autre')),
    section  TEXT NOT NULL,
    position INTEGER NOT NULL,
    label    TEXT NOT NULL,
    UNIQUE (category, section, position)
);

CREATE TABLE pep_inspections (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id      INTEGER NOT NULL REFERENCES vehicles(id),
    category        TEXT NOT NULL CHECK (category IN ('lourd', 'pickup', 'auto', 'remorque', 'autre')),
    inspection_date TEXT NOT NULL,
    odometer_km     REAL CHECK (odometer_km IS NULL OR odometer_km >= 0),
    hours           REAL CHECK (hours IS NULL OR hours >= 0),
    mechanic_id     INTEGER REFERENCES users(id),
    result          TEXT NOT NULL DEFAULT 'conforme' CHECK (result IN ('conforme', 'a_corriger')),
    notes           TEXT,
    created_by      INTEGER REFERENCES users(id),
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX ix_pep_vehicle ON pep_inspections(vehicle_id, inspection_date);
CREATE INDEX ix_pep_date ON pep_inspections(inspection_date);

CREATE TABLE pep_items (
    inspection_id INTEGER NOT NULL REFERENCES pep_inspections(id) ON DELETE CASCADE,
    template_id   INTEGER NOT NULL REFERENCES pep_templates(id),
    status        TEXT NOT NULL DEFAULT 'conforme'
                  CHECK (status IN ('conforme', 'non_conforme', 'sans_objet')),
    note          TEXT,
    PRIMARY KEY (inspection_id, template_id)
);

-- Photos jointes à une inspection : même table et même pipeline que les photos
-- d'intervention (réencodage JPEG, miniature, EXIF retiré).
ALTER TABLE attachments ADD COLUMN inspection_id INTEGER REFERENCES pep_inspections(id) ON DELETE CASCADE;
CREATE INDEX ix_attachments_inspection ON attachments(inspection_id);
