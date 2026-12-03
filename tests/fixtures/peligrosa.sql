-- Migración de ejemplo con varios problemas
CREATE TABLE pedidos (
    id BIGSERIAL PRIMARY KEY,
    cliente_id BIGINT NOT NULL REFERENCES clientes(id),
    total NUMERIC(12,2) NOT NULL DEFAULT 0
);

ALTER TABLE clientes ADD COLUMN documento VARCHAR(20) NOT NULL;
UPDATE clientes SET activo = true;
DELETE FROM sesiones;
DROP TABLE auditoria_vieja;
ALTER TABLE clientes DROP COLUMN fax;
ALTER TABLE clientes RENAME COLUMN nombre TO nombre_completo;
ALTER TABLE pedidos ALTER COLUMN total TYPE NUMERIC(14,2);
TRUNCATE logs;
CREATE INDEX ix_pedidos_total ON pedidos (total);
