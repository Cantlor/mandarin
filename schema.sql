PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS game (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    day INTEGER NOT NULL CHECK (day >= 1),
    level INTEGER NOT NULL CHECK (level BETWEEN 1 AND 3),
    revision INTEGER NOT NULL CHECK (revision >= 0)
);
CREATE TABLE IF NOT EXISTS stores (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    cash INTEGER NOT NULL DEFAULT 0 CHECK (cash >= 0),
    earned INTEGER NOT NULL DEFAULT 0,
    wallet INTEGER NOT NULL DEFAULT 0 CHECK (wallet >= 0),
    debt INTEGER NOT NULL DEFAULT 0 CHECK (debt >= 0),
    opened INTEGER NOT NULL DEFAULT 1,
    served INTEGER NOT NULL DEFAULT 0,
    auto INTEGER NOT NULL DEFAULT 0 CHECK (auto IN (0,1)),
    low INTEGER NOT NULL DEFAULT 2 CHECK (low >= 0),
    target INTEGER NOT NULL DEFAULT 5 CHECK (target > low)
);
CREATE TABLE IF NOT EXISTS products (
    sku TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    cost INTEGER NOT NULL CHECK (cost > 0),
    price INTEGER NOT NULL CHECK (price > cost),
    tier INTEGER NOT NULL,
    weight INTEGER NOT NULL CHECK (weight > 0),
    pack INTEGER NOT NULL CHECK (pack > 0)
);
-- Цены за килограмм. Вес — доля в спросе, последнее число — больше скольких кг за раз не берут. Источники в README.md.
INSERT OR IGNORE INTO products VALUES
 ('orange','Мандарины',150,250,1,25,3), ('apple','Яблоки',90,150,1,30,3),
 ('pear','Груши',190,320,1,12,2), ('grape','Виноград',190,300,1,13,2),
 ('berry','Клубника',520,850,2,5,1), ('lemon','Лимоны',140,240,2,10,1);
CREATE TABLE IF NOT EXISTS stock (
    store INTEGER REFERENCES stores, sku TEXT REFERENCES products,
    qty INTEGER NOT NULL DEFAULT 0 CHECK(qty >= 0),
    forecast REAL NOT NULL DEFAULT 6 CHECK(forecast BETWEEN 1 AND 60),
    samples INTEGER NOT NULL DEFAULT 0,
    first_offered INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY(store,sku)
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY, store INTEGER NOT NULL REFERENCES stores,
    sku TEXT NOT NULL REFERENCES products, units INTEGER NOT NULL CHECK(units > 0),
    placed INTEGER NOT NULL, arrives INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS queue (
    store INTEGER REFERENCES stores, ticket INTEGER NOT NULL,
    buyer TEXT NOT NULL, avatar INTEGER NOT NULL, sku TEXT REFERENCES products,
    qty INTEGER NOT NULL CHECK(qty > 0),
    PRIMARY KEY(store,ticket)
);
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY, day INTEGER NOT NULL,
    store INTEGER NOT NULL REFERENCES stores, kind TEXT NOT NULL,
    sku TEXT REFERENCES products, units INTEGER NOT NULL, unit_price INTEGER NOT NULL,
    movement INTEGER NOT NULL, stock_after INTEGER, amount INTEGER NOT NULL,
    cash_after INTEGER NOT NULL CHECK (cash_after >= 0),
    profit INTEGER NOT NULL, note TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS by_store ON ledger(store, id DESC);
CREATE INDEX IF NOT EXISTS by_period ON ledger(store, day, kind);
CREATE INDEX IF NOT EXISTS by_product ON ledger(store, sku, id DESC);
CREATE TABLE IF NOT EXISTS observations (
    store INTEGER REFERENCES stores, sku TEXT REFERENCES products,
    day INTEGER NOT NULL, demand INTEGER NOT NULL, sold INTEGER NOT NULL,
    previous REAL NOT NULL, forecast REAL NOT NULL,
    PRIMARY KEY(store,sku,day)
);
