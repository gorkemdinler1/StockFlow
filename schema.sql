CREATE TABLE IF NOT EXISTS products(
 id INTEGER PRIMARY KEY,
 sku TEXT NOT NULL UNIQUE, name TEXT NOT NULL, category TEXT NOT NULL,
 price INTEGER NOT NULL CHECK(price>0), minimum INTEGER NOT NULL CHECK(minimum>=0)
);
CREATE TABLE IF NOT EXISTS orders(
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
 id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES products(id),
 delta INTEGER NOT NULL CHECK(delta<>0), created TEXT NOT NULL, note TEXT NOT NULL,
 order_id INTEGER REFERENCES orders(id), UNIQUE(order_id,product_id)
);
CREATE INDEX IF NOT EXISTS ix_movements_product ON movements(product_id);
CREATE INDEX IF NOT EXISTS ix_orders_created ON orders(created);
CREATE VIEW IF NOT EXISTS inventory AS
WITH physical AS (
 SELECT product_id, SUM(delta) AS units FROM movements GROUP BY product_id
), pending AS (
 SELECT product_id, SUM(quantity) AS units FROM lines l JOIN orders o ON l.order_id=o.id
 WHERE o.status='open' GROUP BY product_id
)
SELECT p.*, coalesce(a.units,0) AS stock, coalesce(b.units,0) AS reserved,
 coalesce(a.units,0)-coalesce(b.units,0) AS available
FROM products p LEFT JOIN physical a ON a.product_id=p.id LEFT JOIN pending b ON b.product_id=p.id;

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
