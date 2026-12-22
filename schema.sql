CREATE TABLE IF NOT EXISTS warehouses(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE
);
INSERT INTO warehouses SELECT 1,'Merkez depo','merkez depo' WHERE NOT EXISTS(SELECT 1 FROM warehouses WHERE id=1);
CREATE TABLE IF NOT EXISTS products(
 id INTEGER PRIMARY KEY,
 sku TEXT NOT NULL UNIQUE, name TEXT NOT NULL, category TEXT NOT NULL,
 price INTEGER NOT NULL CHECK(price>0), minimum INTEGER NOT NULL CHECK(minimum>=0)
);
CREATE TABLE IF NOT EXISTS orders(
 warehouse_id INTEGER NOT NULL DEFAULT 1 REFERENCES warehouses(id),
 id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
 customer TEXT NOT NULL, created TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('open','shipped','cancelled'))
);
CREATE TABLE IF NOT EXISTS lines(
 order_id INTEGER NOT NULL REFERENCES orders(id),
 product_id INTEGER NOT NULL REFERENCES products(id),
 quantity INTEGER NOT NULL CHECK(quantity>0),
 price INTEGER NOT NULL CHECK(price>0),
 PRIMARY KEY(order_id,product_id)
);
CREATE TABLE IF NOT EXISTS movements(
 warehouse_id INTEGER NOT NULL DEFAULT 1 REFERENCES warehouses(id),
 transfer_id INTEGER REFERENCES transfers(id),
 id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES products(id),
 delta INTEGER NOT NULL CHECK(delta<>0), created TEXT NOT NULL, note TEXT NOT NULL,
 order_id INTEGER REFERENCES orders(id), UNIQUE(order_id,product_id)
);
CREATE INDEX IF NOT EXISTS ix_movements_product ON movements(product_id);
CREATE INDEX IF NOT EXISTS ix_orders_created ON orders(created);
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY,
 username TEXT NOT NULL COLLATE NOCASE UNIQUE,
 password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('admin','warehouse','sales','viewer')),
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1))
);
CREATE TABLE IF NOT EXISTS sessions(
 digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS setup_code(digest TEXT PRIMARY KEY, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS failures(host TEXT NOT NULL, at INTEGER NOT NULL);

CREATE TABLE IF NOT EXISTS transfers(
 id INTEGER PRIMARY KEY, reference TEXT NOT NULL UNIQUE,
 source INTEGER NOT NULL REFERENCES warehouses(id),
 destination INTEGER NOT NULL REFERENCES warehouses(id),
 product_id INTEGER NOT NULL REFERENCES products(id),
 quantity INTEGER NOT NULL CHECK(quantity>0),
 actor INTEGER NOT NULL REFERENCES users(id), created TEXT NOT NULL,
 note TEXT NOT NULL, CHECK(source<>destination)
);
-- Warehouse indexes and views
CREATE INDEX IF NOT EXISTS ix_orders_site ON orders(warehouse_id,created);
CREATE INDEX IF NOT EXISTS ix_moves_site ON movements(warehouse_id,created);
CREATE UNIQUE INDEX IF NOT EXISTS ix_transfer_leg ON movements(transfer_id,warehouse_id);
DROP VIEW IF EXISTS inventory;
CREATE VIEW inventory AS
WITH physical AS (
 SELECT warehouse_id,product_id,SUM(delta) AS units FROM movements GROUP BY warehouse_id,product_id
), pending AS (
 SELECT o.warehouse_id,l.product_id,SUM(l.quantity) AS units FROM lines l JOIN orders o ON l.order_id=o.id
 WHERE o.status='open' GROUP BY o.warehouse_id,l.product_id
)
SELECT w.id AS warehouse_id,p.*, coalesce(a.units,0) AS stock, coalesce(b.units,0) AS reserved,
 coalesce(a.units,0)-coalesce(b.units,0) AS available
FROM warehouses w CROSS JOIN products p
LEFT JOIN physical a ON a.product_id=p.id AND a.warehouse_id=w.id
LEFT JOIN pending b ON b.product_id=p.id AND b.warehouse_id=w.id;

CREATE TABLE IF NOT EXISTS suppliers(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_key TEXT UNIQUE NOT NULL,
 contact TEXT NOT NULL, active INTEGER NOT NULL CHECK(active IN (0,1))
);
CREATE TABLE IF NOT EXISTS purchases(
 id INTEGER PRIMARY KEY, reference TEXT UNIQUE NOT NULL,
 supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
 warehouse_id INTEGER NOT NULL REFERENCES warehouses(id),
 actor INTEGER NOT NULL REFERENCES users(id), created TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('open','received','cancelled')),
 closed TEXT, closed_by INTEGER REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS purchase_lines(
 purchase_id INTEGER NOT NULL REFERENCES purchases(id),
 product_id INTEGER NOT NULL REFERENCES products(id),
 quantity INTEGER NOT NULL CHECK(quantity>0),
 unit_cost INTEGER NOT NULL CHECK(unit_cost>0),
 PRIMARY KEY(purchase_id,product_id)
);
CREATE TABLE IF NOT EXISTS receipt_costs(
 movement_id INTEGER PRIMARY KEY REFERENCES movements(id),
 unit_cost INTEGER NOT NULL CHECK(unit_cost>=0),
 purchase_id INTEGER REFERENCES purchases(id),
 actor INTEGER REFERENCES users(id), recorded TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_purchase_wh ON purchases(warehouse_id,id);

CREATE TABLE IF NOT EXISTS product_barcodes(
 product_id INTEGER PRIMARY KEY REFERENCES products(id),
 code TEXT NOT NULL UNIQUE COLLATE NOCASE
);

CREATE TABLE IF NOT EXISTS customers(
 id INTEGER PRIMARY KEY,
 name TEXT NOT NULL, contact TEXT NOT NULL, address TEXT NOT NULL,
 active INTEGER NOT NULL CHECK(active IN (0,1))
);
CREATE TABLE IF NOT EXISTS order_customers(
 order_id INTEGER PRIMARY KEY REFERENCES orders(id),
 customer_id INTEGER NOT NULL REFERENCES customers(id)
);
CREATE TABLE IF NOT EXISTS customer_entries(
 id INTEGER PRIMARY KEY,
 customer_id INTEGER NOT NULL REFERENCES customers(id),
 created TEXT NOT NULL, actor INTEGER NOT NULL REFERENCES users(id),
 kind TEXT NOT NULL CHECK(kind IN ('invoice','debit','credit','payment')),
 amount INTEGER NOT NULL CHECK(amount>0), note TEXT NOT NULL,
 reference TEXT UNIQUE, order_id INTEGER UNIQUE REFERENCES orders(id),
 snapshot TEXT,
 CHECK((kind='invoice' AND order_id IS NOT NULL AND snapshot IS NOT NULL AND reference IS NULL)
    OR (kind<>'invoice' AND order_id IS NULL AND snapshot IS NULL AND reference IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS ix_customer_entries ON customer_entries(customer_id,id);
CREATE VIEW IF NOT EXISTS customer_ledger AS
 SELECT id,customer_id,created,actor,kind,amount,note,order_id,
 CASE WHEN kind IN ('debit','invoice') THEN amount ELSE -amount END AS delta
 FROM customer_entries;
