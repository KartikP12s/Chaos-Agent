CREATE TABLE products (sku TEXT PRIMARY KEY, name TEXT NOT NULL, size TEXT NOT NULL, price_cents INTEGER NOT NULL CHECK(price_cents>0), stock INTEGER NOT NULL CHECK(stock>=0));
CREATE TABLE orders (id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL, total_cents INTEGER NOT NULL, created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE order_items (order_id TEXT REFERENCES orders(id), sku TEXT REFERENCES products(sku), quantity INTEGER CHECK(quantity>0), unit_price_cents INTEGER NOT NULL, PRIMARY KEY(order_id,sku));
INSERT INTO products VALUES ('tee-m','Everyday cotton tee','M',2500,20),('hoodie-l','Studio hoodie','L',6500,8),('jacket-m','Utility jacket','M',12000,4);
