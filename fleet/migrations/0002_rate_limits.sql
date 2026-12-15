-- Compteur de tentatives par adresse IP (limitation de débit).
-- En base de données pour fonctionner avec plusieurs processus gunicorn
-- et survivre aux redémarrages (remplace le compteur en mémoire).

CREATE TABLE IF NOT EXISTS ip_rate_limits (
    key TEXT NOT NULL,
    ts  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ip_rate_limits_key_ts ON ip_rate_limits(key, ts);
