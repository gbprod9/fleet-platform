-- Schéma initial. Les valeurs de statut sont des codes stables (anglais) ;
-- les libellés français sont dans l'interface. Les montants sont en cents (entiers).

CREATE TABLE roles (
    code       TEXT PRIMARY KEY,
    label      TEXT NOT NULL,
    is_system  INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE permissions_known (
    code TEXT PRIMARY KEY
);

CREATE TABLE role_permissions (
    role       TEXT NOT NULL REFERENCES roles(code) ON DELETE CASCADE,
    permission TEXT NOT NULL,
    PRIMARY KEY (role, permission)
);

CREATE TABLE depots (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    active     INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE vehicles (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    unit             TEXT NOT NULL UNIQUE COLLATE NOCASE,
    kind             TEXT NOT NULL DEFAULT 'truck'
                     CHECK (kind IN ('truck','trailer','heavy_equipment','car','other')),
    make             TEXT,
    model            TEXT,
    year             INTEGER,
    plate            TEXT,
    vin              TEXT,
    depot_id         INTEGER REFERENCES depots(id),
    status           TEXT NOT NULL DEFAULT 'active'
                     CHECK (status IN ('active','in_repair','retired')),
    odometer_km      REAL NOT NULL DEFAULT 0 CHECK (odometer_km >= 0),
    geotab_device_id TEXT,
    last_lat         REAL,
    last_lon         REAL,
    last_speed       REAL,
    last_seen        TEXT,
    notes            TEXT,
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE UNIQUE INDEX ux_vehicles_geotab ON vehicles(geotab_device_id) WHERE geotab_device_id IS NOT NULL;
CREATE INDEX ix_vehicles_depot_status ON vehicles(depot_id, status);
CREATE INDEX ix_vehicles_plate ON vehicles(plate);

CREATE TABLE users (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    username             TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name            TEXT NOT NULL,
    email                TEXT,
    role                 TEXT NOT NULL REFERENCES roles(code),
    password_hash        TEXT NOT NULL,
    depot_id             INTEGER REFERENCES depots(id),
    vehicle_id           INTEGER REFERENCES vehicles(id),
    active               INTEGER NOT NULL DEFAULT 1,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    failed_attempts      INTEGER NOT NULL DEFAULT 0,
    locked_until         TEXT,
    session_version      INTEGER NOT NULL DEFAULT 1,
    totp_secret          TEXT,
    totp_enabled         INTEGER NOT NULL DEFAULT 0,
    totp_last_step       INTEGER,
    last_login_at        TEXT,
    password_changed_at  TEXT,
    created_at           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX ix_users_role ON users(role);

CREATE TABLE maintenance_plans (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id     INTEGER NOT NULL REFERENCES vehicles(id),
    task           TEXT NOT NULL,
    interval_km    REAL CHECK (interval_km IS NULL OR interval_km > 0),
    interval_days  INTEGER CHECK (interval_days IS NULL OR interval_days > 0),
    last_done_km   REAL,
    last_done_date TEXT,
    active         INTEGER NOT NULL DEFAULT 1,
    created_by     INTEGER REFERENCES users(id),
    created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    CHECK (interval_km IS NOT NULL OR interval_days IS NOT NULL)
);
CREATE INDEX ix_plans_vehicle ON maintenance_plans(vehicle_id, active);

CREATE TABLE repairs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id   INTEGER NOT NULL REFERENCES vehicles(id),
    kind         TEXT NOT NULL DEFAULT 'repair' CHECK (kind IN ('repair','maintenance','inspection')),
    title        TEXT NOT NULL,
    description  TEXT,
    status       TEXT NOT NULL DEFAULT 'planned'
                 CHECK (status IN ('reported','planned','in_progress','done','validated')),
    repair_date  TEXT NOT NULL,
    odometer_km  REAL CHECK (odometer_km IS NULL OR odometer_km >= 0),
    mechanic_id  INTEGER REFERENCES users(id),
    vendor       TEXT,
    labor_cents  INTEGER NOT NULL DEFAULT 0 CHECK (labor_cents >= 0),
    parts_cents  INTEGER NOT NULL DEFAULT 0 CHECK (parts_cents >= 0),
    plan_id      INTEGER REFERENCES maintenance_plans(id),
    created_by   INTEGER REFERENCES users(id),
    validated_by INTEGER REFERENCES users(id),
    validated_at TEXT,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX ix_repairs_vehicle_date ON repairs(vehicle_id, repair_date);
CREATE INDEX ix_repairs_status ON repairs(status);
CREATE INDEX ix_repairs_mechanic ON repairs(mechanic_id);
CREATE INDEX ix_repairs_date ON repairs(repair_date);

CREATE TABLE attachments (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id    INTEGER NOT NULL REFERENCES vehicles(id),
    repair_id     INTEGER REFERENCES repairs(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL CHECK (kind IN ('photo','document')),
    stored_name   TEXT NOT NULL,
    thumb_name    TEXT,
    original_name TEXT,
    mime          TEXT NOT NULL,
    size_bytes    INTEGER NOT NULL,
    sha256        TEXT NOT NULL,
    uploaded_by   INTEGER REFERENCES users(id),
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX ix_attachments_repair ON attachments(repair_id);
CREATE INDEX ix_attachments_vehicle ON attachments(vehicle_id);

-- Journal d'audit : en ajout seulement (modification et suppression interdites par déclencheur).
CREATE TABLE audit_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    user_id   INTEGER,
    username  TEXT,
    action    TEXT NOT NULL,
    entity    TEXT,
    entity_id TEXT,
    detail    TEXT,
    ip        TEXT
);
CREATE INDEX ix_audit_ts ON audit_log(ts);
CREATE INDEX ix_audit_entity ON audit_log(entity, entity_id);
CREATE INDEX ix_audit_user ON audit_log(user_id);

CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log est en ajout seulement'); END;
CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log est en ajout seulement'); END;
