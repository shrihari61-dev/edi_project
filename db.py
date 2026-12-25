import os
import sqlite3
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("KISYNC_DB_PATH", os.path.join(BASE_DIR, "kisync.db"))


def get_db():
    """Return a SQLite connection with row access by column name."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _ensure_column(cur, table, col_name, col_def):
    cols = {row[1] for row in cur.execute(f"PRAGMA table_info({table})").fetchall()}
    if col_name not in cols:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")


def init_db():
    """Create tables if they do not exist, apply lightweight migrations, and seed sample data."""
    conn = get_db()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS farmers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            farm_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            village TEXT NOT NULL,
            city TEXT NOT NULL DEFAULT 'Pune',
            distance_km REAL NOT NULL DEFAULT 5.0,
            story TEXT NOT NULL DEFAULT '',
            verified INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            farmer_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            price REAL NOT NULL,
            mandi_price REAL,
            retail_price REAL,
            unit TEXT NOT NULL DEFAULT 'kg',
            stock_qty REAL NOT NULL DEFAULT 0,
            harvested_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            is_organic INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (farmer_id) REFERENCES farmers(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_code TEXT UNIQUE NOT NULL,
            customer_name TEXT NOT NULL,
            customer_phone TEXT NOT NULL,
            customer_address TEXT NOT NULL DEFAULT '',
            fulfilment_type TEXT NOT NULL, -- 'pickup' or 'delivery'
            pickup_slot TEXT NOT NULL DEFAULT 'Morning (7–10 AM)',
            distance_km REAL NOT NULL DEFAULT 0,
            payment_method TEXT NOT NULL, -- 'online' or 'cash'
            subtotal REAL NOT NULL,
            delivery_fee REAL NOT NULL,
            commission_amount REAL NOT NULL,
            bulk_discount REAL NOT NULL DEFAULT 0,
            is_bulk_order INTEGER NOT NULL DEFAULT 0,
            total_amount REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            farmer_id INTEGER NOT NULL,
            product_name TEXT NOT NULL,
            quantity REAL NOT NULL,
            unit_price REAL NOT NULL,
            line_total REAL NOT NULL,
            FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
            FOREIGN KEY (farmer_id) REFERENCES farmers(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS demand_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            customer_area TEXT NOT NULL,
            product_name TEXT NOT NULL,
            category TEXT NOT NULL,
            quantity_kg REAL NOT NULL,
            max_price REAL,
            fulfilment_pref TEXT NOT NULL DEFAULT 'delivery',
            status TEXT NOT NULL DEFAULT 'Open',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS employment_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            farmer_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            task_type TEXT NOT NULL,
            village TEXT NOT NULL,
            wage_per_day REAL NOT NULL,
            slots_total INTEGER NOT NULL DEFAULT 2,
            slots_filled INTEGER NOT NULL DEFAULT 0,
            work_date TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Open',
            created_at TEXT NOT NULL,
            FOREIGN KEY (farmer_id) REFERENCES farmers(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS job_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            applicant_name TEXT NOT NULL,
            applicant_phone TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (task_id) REFERENCES employment_tasks(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS machinery_rentals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_farmer_id INTEGER NOT NULL,
            machine_name TEXT NOT NULL,
            category TEXT NOT NULL,
            village TEXT NOT NULL,
            rate_per_hour REAL NOT NULL,
            rate_per_day REAL NOT NULL,
            operator_included INTEGER NOT NULL DEFAULT 0,
            security_deposit REAL NOT NULL DEFAULT 0,
            description TEXT NOT NULL DEFAULT '',
            available INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            FOREIGN KEY (owner_farmer_id) REFERENCES farmers(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS machinery_bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_code TEXT UNIQUE NOT NULL,
            machine_id INTEGER NOT NULL,
            renter_name TEXT NOT NULL,
            renter_phone TEXT NOT NULL,
            renter_village TEXT NOT NULL,
            rental_unit TEXT NOT NULL, -- 'hour' or 'day'
            duration REAL NOT NULL,
            start_date TEXT NOT NULL,
            total_rent REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'Confirmed',
            created_at TEXT NOT NULL,
            FOREIGN KEY (machine_id) REFERENCES machinery_rentals(id) ON DELETE CASCADE
        );
        """
    )

    _ensure_column(cur, "products", "mandi_price", "REAL")
    _ensure_column(cur, "products", "retail_price", "REAL")
    _ensure_column(cur, "orders", "pickup_slot", "TEXT NOT NULL DEFAULT 'Morning (7–10 AM)'")
    _ensure_column(cur, "orders", "bulk_discount", "REAL NOT NULL DEFAULT 0")
    _ensure_column(cur, "orders", "is_bulk_order", "INTEGER NOT NULL DEFAULT 0")

    farmer_count = cur.execute("SELECT COUNT(*) FROM farmers").fetchone()[0]
    if farmer_count == 0:
        _seed_demo_data(cur)

    rental_count = cur.execute("SELECT COUNT(*) FROM machinery_rentals").fetchone()[0]
    if rental_count == 0 and cur.execute("SELECT COUNT(*) FROM farmers").fetchone()[0] > 0:
        _seed_machinery_rentals(cur)

    conn.commit()
    conn.close()


def _seed_demo_data(cur):
    now = datetime.now()
    fmt = "%Y-%m-%dT%H:%M:%S"

    farmers_data = [
        (
            "Ramesh Patil",
            "Sahyadri Organic Farm",
            "9822011223",
            "ramesh@kisync.local",
            generate_password_hash("demo123"),
            "Mulshi",
            "Pune",
            4.2,
            "Three-generation family farm growing pesticide-free tomatoes, leafy greens, onions, and pulses near Mulshi lake.",
            1,
            now.strftime(fmt),
        ),
        (
            "Sunita Deshmukh",
            "Krishi Anand Dairy & Produce",
            "9823044556",
            "sunita@kisync.local",
            generate_password_hash("demo123"),
            "Velhe",
            "Pune",
            7.8,
            "Women-led dairy and orchard collective supplying A2 milk, fresh curd, free-range eggs, and vegetables directly to families.",
            1,
            now.strftime(fmt),
        ),
        (
            "Mahesh Kulkarni",
            "Kulkarni Grain & Pulse Collective",
            "9765099881",
            "mahesh@kisync.local",
            generate_password_hash("demo123"),
            "Baramati Road",
            "Pune",
            12.4,
            "Specializing in sun-dried jowar, tur dal, indrayani rice, and stone-milled staples cleaned and graded on-farm.",
            1,
            now.strftime(fmt),
        ),
        (
            "Anita Jadhav",
            "Purandar Fresh Orchards",
            "9850122334",
            "anita@kisync.local",
            generate_password_hash("demo123"),
            "Saswad",
            "Pune",
            14.5,
            "GI-tagged Purandar figs, custard apples, bananas, and early-morning vegetables harvested for same-day pickup.",
            0,
            now.strftime(fmt),
        ),
    ]

    cur.executemany(
        """
        INSERT INTO farmers (name, farm_name, phone, email, password_hash, village, city, distance_km, story, verified, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        farmers_data,
    )

    # (farmer_id, name, category, price, mandi_price, retail_price, unit, stock_qty, harvested_at, expires_at, description, is_organic, created_at)
    products_data = [
        (
            1,
            "Desi Vine Tomatoes (टोमॅटो)",
            "Vegetables",
            34.0,
            18.0,
            46.0,
            "kg",
            28.0,
            (now - timedelta(hours=5)).strftime(fmt),
            (now + timedelta(hours=54)).strftime(fmt),
            "Juicy red tomatoes picked at dawn without artificial ripening.",
            1,
            now.strftime(fmt),
        ),
        (
            1,
            "Fresh Spinach / Palak (पालक)",
            "Vegetables",
            22.0,
            10.0,
            30.0,
            "bunch",
            18.0,
            (now - timedelta(hours=8)).strftime(fmt),
            (now + timedelta(hours=16)).strftime(fmt),
            "Crisp tender spinach bundles; prioritized today for peak freshness.",
            1,
            now.strftime(fmt),
        ),
        (
            1,
            "Fresh Coriander / Kothimbir (कोथिंबीर)",
            "Vegetables",
            20.0,
            9.0,
            28.0,
            "bunch",
            22.0,
            (now - timedelta(hours=4)).strftime(fmt),
            (now + timedelta(hours=20)).strftime(fmt),
            "Aromatic desi kothimbir harvested early morning from Mulshi beds.",
            1,
            now.strftime(fmt),
        ),
        (
            1,
            "Green Peas / Matar (मटार)",
            "Vegetables",
            64.0,
            36.0,
            82.0,
            "kg",
            14.0,
            (now - timedelta(hours=6)).strftime(fmt),
            (now + timedelta(hours=42)).strftime(fmt),
            "Sweet farm-fresh green peas harvested from cool Mulshi slopes.",
            1,
            now.strftime(fmt),
        ),
        (
            2,
            "Desi Cow A2 Milk (देशी गाईचे दूध)",
            "Dairy",
            70.0,
            44.0,
            85.0,
            "litre",
            24.0,
            (now - timedelta(hours=3)).strftime(fmt),
            (now + timedelta(hours=18)).strftime(fmt),
            "Morning-milked, chilled and packed in reusable glass bottles.",
            1,
            now.strftime(fmt),
        ),
        (
            2,
            "Farm Fresh Malai Curd (दही)",
            "Dairy",
            85.0,
            55.0,
            105.0,
            "kg",
            12.0,
            (now - timedelta(hours=5)).strftime(fmt),
            (now + timedelta(hours=30)).strftime(fmt),
            "Cultured overnight in earthen pots from A2 cow milk.",
            1,
            now.strftime(fmt),
        ),
        (
            2,
            "Free-Range Farm Eggs (गावरान अंडी)",
            "Eggs",
            82.0,
            54.0,
            96.0,
            "dozen",
            16.0,
            (now - timedelta(hours=12)).strftime(fmt),
            (now + timedelta(hours=140)).strftime(fmt),
            "Pasture-raised hen eggs with rich golden yolks.",
            0,
            now.strftime(fmt),
        ),
        (
            2,
            "Desi Vine Tomatoes (टोमॅटो)",
            "Vegetables",
            32.0,
            18.0,
            46.0,
            "kg",
            20.0,
            (now - timedelta(hours=14)).strftime(fmt),
            (now + timedelta(hours=28)).strftime(fmt),
            "Fresh local tomatoes; ideal for bulk household or kitchen orders.",
            0,
            now.strftime(fmt),
        ),
        (
            3,
            "Pune Red Onions / Kanda (कांदा)",
            "Vegetables",
            31.0,
            19.0,
            42.0,
            "kg",
            80.0,
            (now - timedelta(days=2)).strftime(fmt),
            (now + timedelta(days=45)).strftime(fmt),
            "Sun-cured firm red onions directly from Baramati Road storage sheds.",
            0,
            now.strftime(fmt),
        ),
        (
            3,
            "Talegaon Potatoes / Batata (बटाटा)",
            "Vegetables",
            28.0,
            17.0,
            38.0,
            "kg",
            65.0,
            (now - timedelta(days=2)).strftime(fmt),
            (now + timedelta(days=40)).strftime(fmt),
            "Clean, soil-brushed local potatoes ideal for daily cooking.",
            0,
            now.strftime(fmt),
        ),
        (
            3,
            "Indrayani Fragrant Rice (इंद्रायणी तांदूळ)",
            "Grains & Pulses",
            76.0,
            48.0,
            94.0,
            "kg",
            95.0,
            (now - timedelta(days=4)).strftime(fmt),
            (now + timedelta(days=180)).strftime(fmt),
            "Aromatic Maval-style Indrayani rice, naturally aged and stone-cleaned.",
            0,
            now.strftime(fmt),
        ),
        (
            3,
            "Unpolished Tur Dal (तूर डाळ)",
            "Grains & Pulses",
            140.0,
            92.0,
            168.0,
            "kg",
            60.0,
            (now - timedelta(days=5)).strftime(fmt),
            (now + timedelta(days=210)).strftime(fmt),
            "Zero oil-polish, farm-milled pigeon pea lentils rich in protein.",
            1,
            now.strftime(fmt),
        ),
        (
            3,
            "Stone-Milled Jowar Flour (ज्वारी पीठ)",
            "Grains & Pulses",
            52.0,
            32.0,
            64.0,
            "kg",
            45.0,
            (now - timedelta(days=1)).strftime(fmt),
            (now + timedelta(days=60)).strftime(fmt),
            "Freshly milled rabi jowar flour for soft Maharashtra bhakri.",
            1,
            now.strftime(fmt),
        ),
        (
            4,
            "Purandar Fresh Figs / Anjeer (पुरंदर अंजीर)",
            "Fruits",
            155.0,
            85.0,
            210.0,
            "kg",
            12.0,
            (now - timedelta(hours=7)).strftime(fmt),
            (now + timedelta(hours=22)).strftime(fmt),
            "Sweet Purandar orchard figs; delicate fruit prioritized for quick delivery.",
            1,
            now.strftime(fmt),
        ),
        (
            4,
            "Naturally Ripened Bananas (केळी)",
            "Fruits",
            44.0,
            24.0,
            56.0,
            "dozen",
            30.0,
            (now - timedelta(hours=10)).strftime(fmt),
            (now + timedelta(hours=72)).strftime(fmt),
            "Carbide-free, sweet orchard bananas harvested ripe on the bunch.",
            1,
            now.strftime(fmt),
        ),
        (
            4,
            "Raw Multiflora Forest Honey (वन मध)",
            "Other Produce",
            315.0,
            185.0,
            410.0,
            "500g jar",
            15.0,
            (now - timedelta(days=3)).strftime(fmt),
            (now + timedelta(days=365)).strftime(fmt),
            "Unheated, ethically harvested hill honey from Sahyadri foothills.",
            1,
            now.strftime(fmt),
        ),
    ]

    cur.executemany(
        """
        INSERT INTO products (farmer_id, name, category, price, mandi_price, retail_price, unit, stock_qty, harvested_at, expires_at, description, is_organic, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        products_data,
    )

    demand_data = [
        ("Priya Kulkarni", "Kothrud", "Desi Vine Tomatoes (टोमॅटो)", "Vegetables", 12.0, 38.0, "delivery", "Open", now.strftime(fmt)),
        ("Aarav Joshi", "Kothrud", "Desi Vine Tomatoes (टोमॅटो)", "Vegetables", 18.0, 36.0, "pickup", "Open", now.strftime(fmt)),
        ("Neha Sharma", "Baner", "Indrayani Fragrant Rice (इंद्रायणी तांदूळ)", "Grains & Pulses", 25.0, 80.0, "delivery", "Open", now.strftime(fmt)),
        ("Rohan Patil", "Wakad", "Pune Red Onions / Kanda (कांदा)", "Vegetables", 20.0, 34.0, "delivery", "Open", now.strftime(fmt)),
    ]
    cur.executemany(
        """
        INSERT INTO demand_requests (customer_name, customer_area, product_name, category, quantity_kg, max_price, fulfilment_pref, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        demand_data,
    )

    jobs_data = [
        (
            3,
            "Tur Dal & Jowar Grain Cleaning & Grading",
            "Cleaning & Grading",
            "Baramati Road, Pune",
            550.0,
            4,
            1,
            (now + timedelta(days=2)).strftime("%Y-%m-%d"),
            "Hands-on sieving, stone removal, and 5kg/10kg eco-bagging of newly harvested pulses.",
            "Open",
            now.strftime(fmt),
        ),
        (
            1,
            "Morning Vegetable Sorting & Crate Packing",
            "Sorting & Packing",
            "Mulshi, Pune",
            500.0,
            3,
            0,
            (now + timedelta(days=1)).strftime("%Y-%m-%d"),
            "Early-morning harvest sorting for tomatoes, spinach, and coriander before pickup slots.",
            "Open",
            now.strftime(fmt),
        ),
        (
            4,
            "Purandar Fig Delicate Box Processing",
            "Processing",
            "Saswad, Pune",
            600.0,
            2,
            0,
            (now + timedelta(days=1)).strftime("%Y-%m-%d"),
            "Quality grading and cushioned punnet packing for perishable orchard figs.",
            "Open",
            now.strftime(fmt),
        ),
    ]
    cur.executemany(
        """
        INSERT INTO employment_tasks (farmer_id, title, task_type, village, wage_per_day, slots_total, slots_filled, work_date, description, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        jobs_data,
    )

    cur.execute(
        """
        INSERT INTO orders (order_code, customer_name, customer_phone, customer_address, fulfilment_type, pickup_slot, distance_km, payment_method, subtotal, delivery_fee, commission_amount, total_amount, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "KS-1001",
            "Meera Deshpande",
            "9890112233",
            "Paud Road, Kothrud, Pune",
            "delivery",
            "Morning (7–10 AM)",
            4.2,
            "online",
            170.0,
            40.0,
            8.5,
            210.0,
            "Confirmed",
            (now - timedelta(hours=2)).strftime(fmt),
        ),
    )
    order_id = cur.lastrowid
    cur.execute(
        """
        INSERT INTO order_items (order_id, product_id, farmer_id, product_name, quantity, unit_price, line_total)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (order_id, 1, 1, "Desi Vine Tomatoes (टोमॅटो)", 5.0, 34.0, 170.0),
    )


def _seed_machinery_rentals(cur):
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    machines = [
        (
            1,
            "Mahindra 45HP Tractor + Rotavator (ट्रॅक्टर व रोटाव्हेटर)",
            "Tractor & Tillage",
            "Mulshi",
            650.0,
            3200.0,
            1,
            1000.0,
            "Ideal for quick soil tilling, bed preparation, and inter-row cultivation; skilled operator included.",
            1,
            now,
        ),
        (
            3,
            "Mini Power Tiller & Weeder (पॉवर टिलर / तणनाशक)",
            "Tractor & Tillage",
            "Baramati Road",
            280.0,
            1400.0,
            0,
            500.0,
            "Compact fuel-efficient tiller for vegetable beds, orchards, and small terraced plots.",
            1,
            now,
        ),
        (
            4,
            "Solar / Battery Knapsack Sprayer (बॅटरी फवारणी पंप)",
            "Spraying & Irrigation",
            "Saswad",
            90.0,
            350.0,
            0,
            200.0,
            "16L high-pressure battery sprayer for uniform organic neem/bio-spray application.",
            1,
            now,
        ),
        (
            3,
            "Portable Grain Cleaner & Grader (धान्य स्वच्छता व प्रतवारी यंत्र)",
            "Harvest & Processing",
            "Baramati Road",
            220.0,
            1100.0,
            1,
            500.0,
            "Motorized sieve grader for tur dal, jowar, wheat, and pulses; boosts farmgate grade value.",
            1,
            now,
        ),
        (
            2,
            "Insulated Milk & Produce Chiller Cart (थंड वाहतूक गाडी)",
            "Transport & Storage",
            "Velhe",
            180.0,
            900.0,
            0,
            400.0,
            "Food-grade insulated transport crates & electric e-cart for morning village-to-city delivery.",
            1,
            now,
        ),
    ]
    cur.executemany(
        """
        INSERT INTO machinery_rentals (
            owner_farmer_id, machine_name, category, village,
            rate_per_hour, rate_per_day, operator_included, security_deposit,
            description, available, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        machines,
    )
