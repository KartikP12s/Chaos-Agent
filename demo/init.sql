CREATE TABLE IF NOT EXISTS products (id serial PRIMARY KEY, name text NOT NULL, price integer NOT NULL);
INSERT INTO products (name, price) VALUES ('Orbital lamp', 79), ('Lunar keyboard', 149), ('Gravity stand', 49);
