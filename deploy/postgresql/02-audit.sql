-- À lancer après la première migration Alembic, en tant que postgres.
-- Le journal d'audit devient en ajout seul : l'application peut écrire, pas modifier ni effacer.
\connect mindmapper
ALTER TABLE audit_log OWNER TO postgres;
GRANT SELECT, INSERT ON audit_log TO mindmapper;
GRANT USAGE ON SEQUENCE audit_log_id_seq TO mindmapper;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM mindmapper;
