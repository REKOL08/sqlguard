-- Migración que sigue buenas prácticas
CREATE TABLE pedidos (
    id BIGSERIAL PRIMARY KEY,
    cliente_id BIGINT NOT NULL REFERENCES clientes(id),
    nota TEXT DEFAULT 'sin nota; revisar -- luego'
);
CREATE INDEX CONCURRENTLY ix_pedidos_cliente ON pedidos (cliente_id);
ALTER TABLE clientes ADD COLUMN documento VARCHAR(20);
UPDATE clientes SET activo = true WHERE activo IS NULL;
CREATE FUNCTION f() RETURNS void AS $$
BEGIN
  DELETE FROM temporal;  -- dentro de una función, no es una sentencia aparte
END;
$$ LANGUAGE plpgsql;
