CREATE TABLE IF NOT EXISTS products (sku text PRIMARY KEY, name text NOT NULL, price_cents integer NOT NULL CHECK(price_cents>=0), stock integer NOT NULL CHECK(stock>=0));
INSERT INTO products VALUES ('tee','Everyday cotton tee',2500,40),('jacket','Rain jacket',9900,12) ON CONFLICT DO NOTHING;
