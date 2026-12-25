import io
import os
import random
import string
from datetime import datetime, timedelta
from flask import Flask, jsonify, render_template, request, Response, session
from werkzeug.security import check_password_hash, generate_password_hash
import qrcode
import qrcode.image.svg

from db import get_db, init_db
from matching import (
    BULK_DISCOUNT_TIERS,
    COMMISSION_RATE,
    DELIVERY_SLABS,
    calculate_bulk_discount,
    calculate_delivery_fee,
    compute_profit_metrics,
    enrich_product,
    get_price_benchmark,
    smart_match_products,
)

app = Flask(__name__)
app.secret_key = os.environ.get("KISYNC_SECRET_KEY", "kisync-edi-dev-secret-2026")

# Ensure SQLite schema and sample data exist at startup
init_db()

CATEGORIES = ["All", "Vegetables", "Fruits", "Grains & Pulses", "Dairy", "Eggs", "Other Produce"]
RENTAL_CATEGORIES = [
    "All",
    "Tractor & Tillage",
    "Spraying & Irrigation",
    "Harvest & Processing",
    "Transport & Storage",
]


def _generate_order_code():
    suffix = "".join(random.choices(string.digits, k=4))
    return f"KS-{suffix}"


def _fetch_enriched_products(category=None, search=None, farmer_id=None, include_out_of_stock=False):
    conn = get_db()
    query = """
        SELECT p.*, f.name AS farmer_name, f.farm_name, f.village, f.city, f.distance_km, f.verified, f.phone AS farmer_phone
        FROM products p
        JOIN farmers f ON p.farmer_id = f.id
        WHERE 1=1
    """
    params = []
    if category and category != "All":
        query += " AND p.category = ?"
        params.append(category)
    if farmer_id is not None:
        query += " AND p.farmer_id = ?"
        params.append(farmer_id)
    if not include_out_of_stock:
        query += " AND p.stock_qty > 0"

    rows = conn.execute(query, params).fetchall()
    conn.close()

    enriched = [enrich_product(r) for r in rows]
    if search:
        q = search.strip().lower()
        enriched = [
            p
            for p in enriched
            if q in p["name"].lower()
            or q in p["category"].lower()
            or q in p["farm_name"].lower()
            or q in p["village"].lower()
            or q in p["description"].lower()
        ]
    # Prioritize freshness & wastage reduction by default
    enriched.sort(key=lambda x: (x["hours_left"] <= 0, x["urgency"] != "critical", -x["freshness_score"]))
    return enriched


def _get_current_farmer():
    farmer_id = session.get("farmer_id")
    if not farmer_id:
        return None
    conn = get_db()
    farmer = conn.execute(
        "SELECT id, name, farm_name, phone, email, village, city, distance_km, story, verified, created_at FROM farmers WHERE id = ?",
        (farmer_id,),
    ).fetchone()
    conn.close()
    return dict(farmer) if farmer else None


# ---------------------- HTML PAGE ROUTES ----------------------


@app.route("/")
def index():
    products = _fetch_enriched_products()
    conn = get_db()
    stats = {
        "farmers": conn.execute("SELECT COUNT(*) FROM farmers").fetchone()[0],
        "products": conn.execute("SELECT COUNT(*) FROM products WHERE stock_qty > 0").fetchone()[0],
        "orders": conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
        "jobs": conn.execute("SELECT COUNT(*) FROM employment_tasks WHERE status = 'Open'").fetchone()[0],
    }
    region_rows = conn.execute("SELECT DISTINCT village FROM farmers ORDER BY village ASC").fetchall()
    regions = ["All Regions"] + [r["village"] for r in region_rows]
    farmer_rows = conn.execute(
        "SELECT id, name, farm_name, village, city, distance_km, verified FROM farmers ORDER BY id ASC"
    ).fetchall()
    conn.close()
    return render_template(
        "index.html",
        products=products,
        farmers=[dict(f) for f in farmer_rows],
        categories=CATEGORIES,
        regions=regions,
        delivery_slabs=DELIVERY_SLABS,
        stats=stats,
        current_farmer=_get_current_farmer(),
        active_page="marketplace",
    )


@app.route("/smart-match")
def smart_match_page():
    conn = get_db()
    demands = conn.execute(
        """
        SELECT product_name, category, SUM(quantity_kg) AS total_qty, COUNT(*) AS customer_count,
               GROUP_CONCAT(DISTINCT customer_area) AS areas, AVG(max_price) AS avg_max_price
        FROM demand_requests
        WHERE status = 'Open'
        GROUP BY LOWER(product_name), category
        ORDER BY total_qty DESC
        """
    ).fetchall()
    recent_requests = conn.execute(
        "SELECT * FROM demand_requests ORDER BY id DESC LIMIT 12"
    ).fetchall()
    conn.close()
    return render_template(
        "smart_match.html",
        aggregated_demands=[dict(d) for d in demands],
        recent_requests=[dict(r) for r in recent_requests],
        categories=[c for c in CATEGORIES if c != "All"],
        current_farmer=_get_current_farmer(),
        active_page="smart_match",
    )


@app.route("/jobs")
def jobs_page():
    conn = get_db()
    tasks = conn.execute(
        """
        SELECT t.*, f.name AS farmer_name, f.farm_name, f.phone AS farmer_phone
        FROM employment_tasks t
        JOIN farmers f ON t.farmer_id = f.id
        ORDER BY t.id DESC
        """
    ).fetchall()
    conn.close()
    return render_template(
        "jobs.html",
        tasks=[dict(t) for t in tasks],
        current_farmer=_get_current_farmer(),
        active_page="jobs",
    )


@app.route("/bulk-order")
def bulk_order_page():
    products = _fetch_enriched_products()
    return render_template(
        "bulk_order.html",
        products=products,
        categories=CATEGORIES,
        bulk_tiers=BULK_DISCOUNT_TIERS,
        delivery_slabs=DELIVERY_SLABS,
        current_farmer=_get_current_farmer(),
        active_page="bulk_order",
    )


@app.route("/rentals")
def rentals_page():
    conn = get_db()
    machines = conn.execute(
        """
        SELECT m.*, f.name AS owner_name, f.farm_name, f.phone AS owner_phone, f.distance_km
        FROM machinery_rentals m
        JOIN farmers f ON m.owner_farmer_id = f.id
        ORDER BY m.available DESC, m.id DESC
        """
    ).fetchall()
    recent_bookings = conn.execute(
        """
        SELECT b.*, m.machine_name
        FROM machinery_bookings b
        JOIN machinery_rentals m ON b.machine_id = m.id
        ORDER BY b.id DESC LIMIT 6
        """
    ).fetchall()
    conn.close()
    return render_template(
        "rentals.html",
        machines=[dict(m) for m in machines],
        rental_categories=RENTAL_CATEGORIES,
        recent_bookings=[dict(b) for b in recent_bookings],
        current_farmer=_get_current_farmer(),
        active_page="rentals",
    )


@app.route("/farmer")
def farmer_portal():
    farmer = _get_current_farmer()
    products = []
    orders = []
    tasks = []
    rentals = []
    rental_bookings = []
    metrics = {
        "revenue": 0.0,
        "net_take_home": 0.0,
        "extra_profit_earned": 0.0,
        "order_count": 0,
        "active_products": 0,
        "expiring_soon": 0,
    }

    if farmer:
        products = _fetch_enriched_products(farmer_id=farmer["id"], include_out_of_stock=True)
        prod_by_id = {p["id"]: p for p in products}
        conn = get_db()
        order_rows = conn.execute(
            """
            SELECT DISTINCT o.*
            FROM orders o
            JOIN order_items oi ON o.id = oi.order_id
            WHERE oi.farmer_id = ?
            ORDER BY o.id DESC
            """,
            (farmer["id"],),
        ).fetchall()
        extra_profit_total = 0.0
        for o in order_rows:
            o_dict = dict(o)
            items = conn.execute(
                "SELECT * FROM order_items WHERE order_id = ? AND farmer_id = ?",
                (o["id"], farmer["id"]),
            ).fetchall()
            o_dict["order_items"] = [dict(i) for i in items]
            o_dict["farmer_subtotal"] = round(sum(i["line_total"] for i in items), 2)
            if o["status"] != "Cancelled":
                for it in items:
                    prod_info = prod_by_id.get(it["product_id"])
                    mandi_p = prod_info["mandi_price"] if prod_info else round(it["unit_price"] * 0.56, 2)
                    net_unit = it["unit_price"] * (1.0 - COMMISSION_RATE)
                    extra_profit_total += (net_unit - mandi_p) * it["quantity"]
            orders.append(o_dict)

        task_rows = conn.execute(
            "SELECT * FROM employment_tasks WHERE farmer_id = ? ORDER BY id DESC",
            (farmer["id"],),
        ).fetchall()
        tasks = [dict(t) for t in task_rows]

        rental_rows = conn.execute(
            "SELECT * FROM machinery_rentals WHERE owner_farmer_id = ? ORDER BY id DESC",
            (farmer["id"],),
        ).fetchall()
        rentals = [dict(r) for r in rental_rows]

        rbook_rows = conn.execute(
            """
            SELECT b.*, m.machine_name
            FROM machinery_bookings b
            JOIN machinery_rentals m ON b.machine_id = m.id
            WHERE m.owner_farmer_id = ?
            ORDER BY b.id DESC
            """,
            (farmer["id"],),
        ).fetchall()
        rental_bookings = [dict(rb) for rb in rbook_rows]
        conn.close()

        gross_rev = round(sum(o["farmer_subtotal"] for o in orders if o["status"] != "Cancelled"), 2)
        metrics = {
            "revenue": gross_rev,
            "net_take_home": round(gross_rev * (1.0 - COMMISSION_RATE), 2),
            "extra_profit_earned": round(max(0.0, extra_profit_total), 2),
            "order_count": len(orders),
            "active_products": sum(1 for p in products if p["stock_qty"] > 0),
            "expiring_soon": sum(1 for p in products if 0 < p["hours_left"] <= 24 and p["stock_qty"] > 0),
        }

    return render_template(
        "farmer_dashboard.html",
        farmer=farmer,
        current_farmer=farmer,
        products=products,
        orders=orders,
        tasks=tasks,
        rentals=rentals,
        rental_bookings=rental_bookings,
        rental_categories=[c for c in RENTAL_CATEGORIES if c != "All"],
        metrics=metrics,
        categories=[c for c in CATEGORIES if c != "All"],
        active_page="farmer",
    )


@app.route("/farmer/<int:farmer_id>")
def farmer_public_profile(farmer_id):
    conn = get_db()
    farmer_row = conn.execute(
        "SELECT id, name, farm_name, phone, email, village, city, distance_km, story, verified, created_at FROM farmers WHERE id = ?",
        (farmer_id,),
    ).fetchone()
    if not farmer_row:
        conn.close()
        return render_template("not_found.html", message="Farmer profile not found."), 404
    tasks = conn.execute(
        "SELECT * FROM employment_tasks WHERE farmer_id = ? AND status = 'Open' ORDER BY id DESC",
        (farmer_id,),
    ).fetchall()
    conn.close()

    products = _fetch_enriched_products(farmer_id=farmer_id)
    return render_template(
        "farmer_profile.html",
        profile=dict(farmer_row),
        products=products,
        tasks=[dict(t) for t in tasks],
        current_farmer=_get_current_farmer(),
        active_page="marketplace",
    )


@app.route("/product/<int:product_id>")
def product_detail(product_id):
    conn = get_db()
    row = conn.execute(
        """
        SELECT p.*, f.name AS farmer_name, f.farm_name, f.village, f.city, f.distance_km, f.verified, f.phone AS farmer_phone, f.story AS farm_story
        FROM products p
        JOIN farmers f ON p.farmer_id = f.id
        WHERE p.id = ?
        """,
        (product_id,),
    ).fetchone()
    conn.close()
    if not row:
        return render_template("not_found.html", message="Product not found."), 404

    product = enrich_product(row)
    return render_template(
        "product_detail.html",
        product=product,
        delivery_slabs=DELIVERY_SLABS,
        current_farmer=_get_current_farmer(),
        active_page="marketplace",
    )


@app.route("/about")
def about_page():
    return render_template(
        "about.html",
        delivery_slabs=DELIVERY_SLABS,
        commission_pct=int(COMMISSION_RATE * 100),
        current_farmer=_get_current_farmer(),
        active_page="about",
    )


# ---------------------- QR CODE SVG ENDPOINTS ----------------------


def _svg_qr_response(target_url):
    factory = qrcode.image.svg.SvgPathImage
    img = qrcode.make(target_url, image_factory=factory, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return Response(buf.getvalue(), mimetype="image/svg+xml")


@app.route("/qr/farmer/<int:farmer_id>.svg")
def qr_farmer(farmer_id):
    target_url = f"{request.host_url.rstrip('/')}/farmer/{farmer_id}"
    return _svg_qr_response(target_url)


@app.route("/qr/product/<int:product_id>.svg")
def qr_product(product_id):
    target_url = f"{request.host_url.rstrip('/')}/product/{product_id}"
    return _svg_qr_response(target_url)


# ---------------------- CUSTOMER & MARKETPLACE APIS ----------------------


@app.route("/api/products", methods=["GET"])
def api_products():
    category = request.args.get("category", "All")
    search = request.args.get("q", "")
    products = _fetch_enriched_products(category=category, search=search)
    return jsonify({"products": products})


@app.route("/api/delivery-estimate", methods=["GET"])
def api_delivery_estimate():
    distance_km = float(request.args.get("distance_km", 5.0))
    fulfilment = request.args.get("fulfilment_type", "delivery")
    fee, slab = calculate_delivery_fee(distance_km, fulfilment)
    return jsonify({"delivery_fee": fee, "slab_label": slab, "slabs": DELIVERY_SLABS})


@app.route("/api/price-advisor", methods=["GET"])
def api_price_advisor():
    name = request.args.get("name", "")
    category = request.args.get("category", "Vegetables")
    price_arg = request.args.get("price")
    current_price = float(price_arg) if price_arg else None
    bench = get_price_benchmark(name, category, current_price)
    target_price = current_price if (current_price and current_price > 0) else bench["suggested"]
    profit = compute_profit_metrics(target_price, bench["mandi"], bench["retail"])
    profit["suggested_price"] = bench["suggested"]
    return jsonify(profit)


@app.route("/api/orders", methods=["POST"])
def api_create_order():
    data = request.get_json(silent=True) or {}
    customer_name = (data.get("customer_name") or "").strip()
    customer_phone = (data.get("customer_phone") or "").strip()
    customer_address = (data.get("customer_address") or "").strip()
    fulfilment_type = data.get("fulfilment_type", "pickup")
    pickup_slot = (data.get("pickup_slot") or "Morning (7–10 AM)").strip()
    payment_method = data.get("payment_method", "cash")
    items = data.get("items") or []

    if not customer_name or not customer_phone:
        return jsonify({"error": "Customer name and phone number are required."}), 400
    if fulfilment_type not in ("pickup", "delivery"):
        return jsonify({"error": "Invalid fulfilment type."}), 400
    if fulfilment_type == "delivery" and not customer_address:
        return jsonify({"error": "Delivery address is required for farmer-arranged delivery."}), 400
    if payment_method not in ("online", "cash"):
        return jsonify({"error": "Invalid payment method."}), 400
    if not items:
        return jsonify({"error": "Your cart is empty."}), 400

    conn = get_db()
    try:
        subtotal = 0.0
        bulk_discount = 0.0
        max_distance = 0.0
        resolved_items = []
        has_bulk_qty = False

        for entry in items:
            pid = int(entry.get("product_id"))
            qty = float(entry.get("quantity", 0))
            if qty <= 0:
                return jsonify({"error": "Item quantity must be positive."}), 400
            if qty >= 5:
                has_bulk_qty = True

            row = conn.execute(
                """
                SELECT p.*, f.distance_km
                FROM products p
                JOIN farmers f ON p.farmer_id = f.id
                WHERE p.id = ?
                """,
                (pid,),
            ).fetchone()
            if not row:
                return jsonify({"error": f"Product #{pid} not found."}), 404
            if row["stock_qty"] < qty:
                return (
                    jsonify(
                        {
                            "error": f"Only {row['stock_qty']:g} {row['unit']} left for {row['name']}."
                        }
                    ),
                    409,
                )

            _, item_discount, line_total = calculate_bulk_discount(qty, row["price"])
            bulk_discount = round(bulk_discount + item_discount, 2)
            subtotal = round(subtotal + line_total, 2)
            max_distance = max(max_distance, float(row["distance_km"]))
            resolved_items.append((row, qty, line_total))

        is_bulk_order = 1 if (data.get("is_bulk_order") or has_bulk_qty or bulk_discount > 0) else 0
        override_dist = data.get("distance_km")
        distance_km = float(override_dist) if override_dist is not None else max_distance
        delivery_fee, slab_label = calculate_delivery_fee(distance_km, fulfilment_type)
        commission_amount = round(subtotal * COMMISSION_RATE, 2)
        total_amount = round(subtotal + delivery_fee, 2)
        now_str = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        order_code = _generate_order_code()

        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO orders (
                order_code, customer_name, customer_phone, customer_address,
                fulfilment_type, pickup_slot, distance_km, payment_method,
                subtotal, delivery_fee, commission_amount, bulk_discount, is_bulk_order, total_amount, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Confirmed', ?)
            """,
            (
                order_code,
                customer_name,
                customer_phone,
                customer_address,
                fulfilment_type,
                pickup_slot,
                round(distance_km, 1),
                payment_method,
                subtotal,
                delivery_fee,
                commission_amount,
                bulk_discount,
                is_bulk_order,
                total_amount,
                now_str,
            ),
        )
        order_id = cur.lastrowid

        for row, qty, line_total in resolved_items:
            cur.execute(
                """
                INSERT INTO order_items (order_id, product_id, farmer_id, product_name, quantity, unit_price, line_total)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (order_id, row["id"], row["farmer_id"], row["name"], qty, row["price"], line_total),
            )
            # Reserve stock only upon customer confirmation
            cur.execute(
                "UPDATE products SET stock_qty = ROUND(stock_qty - ?, 2) WHERE id = ?",
                (qty, row["id"]),
            )

        conn.commit()
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": f"Could not place order: {exc}"}), 500
    finally:
        conn.close()

    return jsonify(
        {
            "order_code": order_code,
            "status": "Confirmed",
            "subtotal": subtotal,
            "bulk_discount": bulk_discount,
            "is_bulk_order": bool(is_bulk_order),
            "delivery_fee": delivery_fee,
            "slab_label": slab_label,
            "commission_amount": commission_amount,
            "total_amount": total_amount,
            "fulfilment_type": fulfilment_type,
            "pickup_slot": pickup_slot,
            "payment_method": payment_method,
        }
    ), 201


@app.route("/api/orders/<order_code>", methods=["GET"])
def api_get_order(order_code):
    conn = get_db()
    order = conn.execute(
        "SELECT * FROM orders WHERE order_code = ?", (order_code.strip(),)
    ).fetchone()
    if not order:
        conn.close()
        return jsonify({"error": "Order code not found."}), 404
    items = conn.execute(
        """
        SELECT oi.*, f.farm_name, f.village
        FROM order_items oi
        JOIN farmers f ON oi.farmer_id = f.id
        WHERE oi.order_id = ?
        """,
        (order["id"],),
    ).fetchall()
    conn.close()
    result = dict(order)
    result["items"] = [dict(i) for i in items]
    return jsonify(result)


# ---------------------- SMART MATCH & DEMAND AGGREGATION ----------------------


@app.route("/api/match", methods=["POST"])
def api_smart_match():
    data = request.get_json(silent=True) or {}
    query = data.get("query", "")
    required_qty = float(data.get("required_qty", 5.0))
    max_distance_km = float(data.get("max_distance_km", 25.0))
    priority = data.get("priority", "balanced")

    enriched = _fetch_enriched_products()
    result = smart_match_products(
        enriched,
        query=query,
        required_qty=required_qty,
        max_distance_km=max_distance_km,
        priority=priority,
    )
    return jsonify(result)


@app.route("/api/demand", methods=["GET", "POST"])
def api_demand():
    if request.method == "GET":
        conn = get_db()
        demands = conn.execute(
            """
            SELECT product_name, category, SUM(quantity_kg) AS total_qty, COUNT(*) AS customer_count,
                   GROUP_CONCAT(DISTINCT customer_area) AS areas, AVG(max_price) AS avg_max_price
            FROM demand_requests
            WHERE status = 'Open'
            GROUP BY LOWER(product_name), category
            ORDER BY total_qty DESC
            """
        ).fetchall()
        conn.close()
        return jsonify({"aggregated_demands": [dict(d) for d in demands]})

    data = request.get_json(silent=True) or {}
    customer_name = (data.get("customer_name") or "").strip()
    customer_area = (data.get("customer_area") or "").strip()
    product_name = (data.get("product_name") or "").strip()
    category = (data.get("category") or "Vegetables").strip()
    quantity_kg = float(data.get("quantity_kg") or 0)
    max_price = data.get("max_price")
    fulfilment_pref = data.get("fulfilment_pref", "delivery")

    if not customer_name or not customer_area or not product_name or quantity_kg <= 0:
        return jsonify({"error": "Please fill name, area, product name, and positive quantity."}), 400

    conn = get_db()
    conn.execute(
        """
        INSERT INTO demand_requests (customer_name, customer_area, product_name, category, quantity_kg, max_price, fulfilment_pref, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'Open', ?)
        """,
        (
            customer_name,
            customer_area,
            product_name,
            category,
            quantity_kg,
            float(max_price) if max_price else None,
            fulfilment_pref,
            datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        ),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "Demand request added to community aggregation board."}), 201


# ---------------------- LOCAL EMPLOYMENT APIS ----------------------


@app.route("/api/jobs", methods=["GET", "POST"])
def api_jobs():
    if request.method == "GET":
        conn = get_db()
        tasks = conn.execute(
            """
            SELECT t.*, f.name AS farmer_name, f.farm_name, f.phone AS farmer_phone
            FROM employment_tasks t
            JOIN farmers f ON t.farmer_id = f.id
            ORDER BY t.id DESC
            """
        ).fetchall()
        conn.close()
        return jsonify({"tasks": [dict(t) for t in tasks]})

    farmer = _get_current_farmer()
    if not farmer:
        return jsonify({"error": "Farmer login required to post work opportunities."}), 401

    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    task_type = (data.get("task_type") or "Cleaning & Grading").strip()
    village = (data.get("village") or f"{farmer['village']}, {farmer['city']}").strip()
    wage_per_day = float(data.get("wage_per_day") or 0)
    slots_total = int(data.get("slots_total") or 1)
    work_date = (data.get("work_date") or (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")).strip()
    description = (data.get("description") or "").strip()

    if not title or wage_per_day <= 0 or slots_total <= 0:
        return jsonify({"error": "Valid title, daily wage, and slot count are required."}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO employment_tasks (farmer_id, title, task_type, village, wage_per_day, slots_total, slots_filled, work_date, description, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, 'Open', ?)
        """,
        (
            farmer["id"],
            title,
            task_type,
            village,
            wage_per_day,
            slots_total,
            work_date,
            description,
            datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        ),
    )
    task_id = cur.lastrowid
    conn.commit()
    conn.close()
    return jsonify({"id": task_id, "message": "Local farm job posted."}), 201


@app.route("/api/jobs/<int:task_id>/apply", methods=["POST"])
def api_apply_job(task_id):
    data = request.get_json(silent=True) or {}
    applicant_name = (data.get("applicant_name") or "").strip()
    applicant_phone = (data.get("applicant_phone") or "").strip()
    note = (data.get("note") or "").strip()

    if not applicant_name or not applicant_phone:
        return jsonify({"error": "Name and phone number are required to apply."}), 400

    conn = get_db()
    task = conn.execute("SELECT * FROM employment_tasks WHERE id = ?", (task_id,)).fetchone()
    if not task:
        conn.close()
        return jsonify({"error": "Task not found."}), 404
    if task["slots_filled"] >= task["slots_total"] or task["status"] != "Open":
        conn.close()
        return jsonify({"error": "All slots for this task are already filled."}), 409

    new_filled = task["slots_filled"] + 1
    new_status = "Filled" if new_filled >= task["slots_total"] else "Open"
    conn.execute(
        """
        INSERT INTO job_applications (task_id, applicant_name, applicant_phone, note, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (task_id, applicant_name, applicant_phone, note, datetime.now().strftime("%Y-%m-%dT%H:%M:%S")),
    )
    conn.execute(
        "UPDATE employment_tasks SET slots_filled = ?, status = ? WHERE id = ?",
        (new_filled, new_status, task_id),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "Application submitted! The farmer will contact you.", "slots_filled": new_filled, "status": new_status})


# ---------------------- FARM MACHINERY RENTAL APIS ----------------------


@app.route("/api/rentals", methods=["GET", "POST"])
def api_rentals():
    if request.method == "GET":
        category = request.args.get("category", "All")
        search = (request.args.get("q") or "").strip().lower()
        conn = get_db()
        sql = """
            SELECT m.*, f.name AS owner_name, f.farm_name, f.phone AS owner_phone, f.distance_km
            FROM machinery_rentals m
            JOIN farmers f ON m.owner_farmer_id = f.id
            WHERE 1=1
        """
        params = []
        if category and category != "All":
            sql += " AND m.category = ?"
            params.append(category)
        sql += " ORDER BY m.available DESC, m.id DESC"
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
        conn.close()
        if search:
            rows = [
                r
                for r in rows
                if search in r["machine_name"].lower()
                or search in r["category"].lower()
                or search in r["village"].lower()
                or search in r["description"].lower()
            ]
        return jsonify({"machines": rows})

    farmer = _get_current_farmer()
    if not farmer:
        return jsonify({"error": "Farmer login required to list machinery for rent."}), 401

    data = request.get_json(silent=True) or {}
    machine_name = (data.get("machine_name") or "").strip()
    category = (data.get("category") or "Tractor & Tillage").strip()
    village = (data.get("village") or farmer["village"]).strip()
    rate_per_hour = float(data.get("rate_per_hour") or 0)
    rate_per_day = float(data.get("rate_per_day") or 0)
    operator_included = 1 if data.get("operator_included") else 0
    security_deposit = float(data.get("security_deposit") or 0)
    description = (data.get("description") or "").strip()

    if not machine_name or rate_per_hour <= 0 or rate_per_day <= 0:
        return jsonify({"error": "Machine name and positive hourly/daily rates are required."}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO machinery_rentals (
            owner_farmer_id, machine_name, category, village,
            rate_per_hour, rate_per_day, operator_included, security_deposit,
            description, available, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
        """,
        (
            farmer["id"],
            machine_name,
            category,
            village,
            rate_per_hour,
            rate_per_day,
            operator_included,
            security_deposit,
            description,
            datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        ),
    )
    mid = cur.lastrowid
    conn.commit()
    conn.close()
    return jsonify({"id": mid, "message": "Farm machine listed for rent!"}), 201


@app.route("/api/rentals/<int:machine_id>/book", methods=["POST"])
def api_book_rental(machine_id):
    data = request.get_json(silent=True) or {}
    renter_name = (data.get("renter_name") or "").strip()
    renter_phone = (data.get("renter_phone") or "").strip()
    renter_village = (data.get("renter_village") or "").strip()
    rental_unit = data.get("rental_unit", "day")
    duration = float(data.get("duration") or 0)
    start_date = (data.get("start_date") or (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")).strip()

    if not renter_name or not renter_phone or not renter_village or duration <= 0:
        return jsonify({"error": "Name, phone, village, and positive duration are required."}), 400
    if rental_unit not in ("hour", "day"):
        return jsonify({"error": "Rental unit must be hour or day."}), 400

    conn = get_db()
    machine = conn.execute("SELECT * FROM machinery_rentals WHERE id = ?", (machine_id,)).fetchone()
    if not machine:
        conn.close()
        return jsonify({"error": "Machine not found."}), 404
    if not machine["available"]:
        conn.close()
        return jsonify({"error": "This machine is currently marked unavailable."}), 409

    unit_rate = machine["rate_per_hour"] if rental_unit == "hour" else machine["rate_per_day"]
    total_rent = round(unit_rate * duration, 2)
    booking_code = f"KR-{''.join(random.choices(string.digits, k=4))}"

    conn.execute(
        """
        INSERT INTO machinery_bookings (
            booking_code, machine_id, renter_name, renter_phone, renter_village,
            rental_unit, duration, start_date, total_rent, status, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Confirmed', ?)
        """,
        (
            booking_code,
            machine_id,
            renter_name,
            renter_phone,
            renter_village,
            rental_unit,
            duration,
            start_date,
            total_rent,
            datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        ),
    )
    conn.commit()
    conn.close()
    return jsonify(
        {
            "booking_code": booking_code,
            "machine_name": machine["machine_name"],
            "total_rent": total_rent,
            "security_deposit": machine["security_deposit"],
            "start_date": start_date,
            "rental_unit": rental_unit,
            "duration": duration,
            "status": "Confirmed",
        }
    ), 201


@app.route("/api/rentals/<int:machine_id>/toggle", methods=["PATCH"])
def api_toggle_rental(machine_id):
    farmer = _get_current_farmer()
    if not farmer:
        return jsonify({"error": "Farmer login required."}), 401

    conn = get_db()
    machine = conn.execute(
        "SELECT * FROM machinery_rentals WHERE id = ? AND owner_farmer_id = ?",
        (machine_id, farmer["id"]),
    ).fetchone()
    if not machine:
        conn.close()
        return jsonify({"error": "Machine not found for your farm."}), 404

    next_avail = 0 if machine["available"] else 1
    conn.execute("UPDATE machinery_rentals SET available = ? WHERE id = ?", (next_avail, machine_id))
    conn.commit()
    conn.close()
    return jsonify({"id": machine_id, "available": next_avail})


# ---------------------- FARMER AUTH & DASHBOARD APIS ----------------------


@app.route("/api/farmer/register", methods=["POST"])
def api_farmer_register():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    farm_name = (data.get("farm_name") or "").strip()
    phone = (data.get("phone") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    village = (data.get("village") or "").strip()
    city = (data.get("city") or "Pune").strip()
    distance_km = float(data.get("distance_km") or 5.0)
    story = (data.get("story") or "").strip()

    if not all([name, farm_name, phone, email, password, village]):
        return jsonify({"error": "All required fields must be filled."}), 400

    conn = get_db()
    existing = conn.execute("SELECT id FROM farmers WHERE email = ?", (email,)).fetchone()
    if existing:
        conn.close()
        return jsonify({"error": "An account with this email already exists."}), 409

    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO farmers (name, farm_name, phone, email, password_hash, village, city, distance_km, story, verified, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
        """,
        (
            name,
            farm_name,
            phone,
            email,
            generate_password_hash(password),
            village,
            city,
            distance_km,
            story or f"Local produce directly from {farm_name} in {village}.",
            datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        ),
    )
    farmer_id = cur.lastrowid
    conn.commit()
    conn.close()

    session["farmer_id"] = farmer_id
    return jsonify({"farmer_id": farmer_id, "message": "Farmer registered successfully."}), 201


@app.route("/api/farmer/login", methods=["POST"])
def api_farmer_login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    conn = get_db()
    farmer = conn.execute("SELECT * FROM farmers WHERE email = ?", (email,)).fetchone()
    conn.close()
    if not farmer or not check_password_hash(farmer["password_hash"], password):
        return jsonify({"error": "Invalid email or password."}), 401

    session["farmer_id"] = farmer["id"]
    return jsonify({"farmer_id": farmer["id"], "name": farmer["name"]})


@app.route("/api/farmer/demo", methods=["POST"])
def api_farmer_demo():
    conn = get_db()
    farmer = conn.execute("SELECT id, name FROM farmers ORDER BY id ASC LIMIT 1").fetchone()
    conn.close()
    if not farmer:
        return jsonify({"error": "No demo farmer available."}), 404
    session["farmer_id"] = farmer["id"]
    return jsonify({"farmer_id": farmer["id"], "name": farmer["name"]})


@app.route("/api/farmer/logout", methods=["POST"])
def api_farmer_logout():
    session.pop("farmer_id", None)
    return jsonify({"message": "Logged out."})


@app.route("/api/farmer/products", methods=["POST"])
def api_add_product():
    farmer = _get_current_farmer()
    if not farmer:
        return jsonify({"error": "Farmer login required."}), 401

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    category = (data.get("category") or "Vegetables").strip()
    price = float(data.get("price") or 0)
    unit = (data.get("unit") or "kg").strip()
    stock_qty = float(data.get("stock_qty") or 0)
    shelf_life_hours = float(data.get("shelf_life_hours") or 48)
    description = (data.get("description") or "").strip()
    is_organic = 1 if data.get("is_organic") else 0

    if not name or price <= 0 or stock_qty < 0:
        return jsonify({"error": "Valid product name, price, and stock are required."}), 400

    now = datetime.now()
    harvested_at = now.strftime("%Y-%m-%dT%H:%M:%S")
    expires_at = (now + timedelta(hours=max(4.0, shelf_life_hours))).strftime("%Y-%m-%dT%H:%M:%S")
    bench = get_price_benchmark(name, category, price)
    mandi_price = float(data.get("mandi_price") or bench["mandi"])
    retail_price = float(data.get("retail_price") or bench["retail"])

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO products (farmer_id, name, category, price, mandi_price, retail_price, unit, stock_qty, harvested_at, expires_at, description, is_organic, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            farmer["id"],
            name,
            category,
            price,
            mandi_price,
            retail_price,
            unit,
            stock_qty,
            harvested_at,
            expires_at,
            description,
            is_organic,
            harvested_at,
        ),
    )
    pid = cur.lastrowid
    conn.commit()
    conn.close()
    return jsonify({"id": pid, "message": "Product published to marketplace."}), 201


@app.route("/api/farmer/products/<int:product_id>", methods=["PUT", "DELETE"])
def api_manage_product(product_id):
    farmer = _get_current_farmer()
    if not farmer:
        return jsonify({"error": "Farmer login required."}), 401

    conn = get_db()
    prod = conn.execute(
        "SELECT * FROM products WHERE id = ? AND farmer_id = ?", (product_id, farmer["id"])
    ).fetchone()
    if not prod:
        conn.close()
        return jsonify({"error": "Product not found for your farm."}), 404

    if request.method == "DELETE":
        conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
        conn.commit()
        conn.close()
        return jsonify({"message": "Product removed."})

    data = request.get_json(silent=True) or {}
    new_price = float(data.get("price", prod["price"]))
    new_stock = float(data.get("stock_qty", prod["stock_qty"]))
    if new_price <= 0 or new_stock < 0:
        conn.close()
        return jsonify({"error": "Price must be > 0 and stock >= 0."}), 400

    conn.execute(
        "UPDATE products SET price = ?, stock_qty = ? WHERE id = ?",
        (new_price, new_stock, product_id),
    )
    conn.commit()
    conn.close()
    return jsonify({"message": "Product updated."})


@app.route("/api/farmer/orders/<int:order_id>/status", methods=["PATCH"])
def api_update_order_status(order_id):
    farmer = _get_current_farmer()
    if not farmer:
        return jsonify({"error": "Farmer login required."}), 401

    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip()
    allowed = {"Pending", "Confirmed", "Ready for Pickup", "Out for Delivery", "Completed", "Cancelled"}
    if new_status not in allowed:
        return jsonify({"error": "Invalid order status."}), 400

    conn = get_db()
    order = conn.execute(
        """
        SELECT DISTINCT o.*
        FROM orders o
        JOIN order_items oi ON o.id = oi.order_id
        WHERE o.id = ? AND oi.farmer_id = ?
        """,
        (order_id, farmer["id"]),
    ).fetchone()
    if not order:
        conn.close()
        return jsonify({"error": "Order not found for your farm."}), 404

    old_status = order["status"]
    if old_status != "Cancelled" and new_status == "Cancelled":
        items = conn.execute("SELECT product_id, quantity FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
        for item in items:
            conn.execute(
                "UPDATE products SET stock_qty = ROUND(stock_qty + ?, 2) WHERE id = ?",
                (item["quantity"], item["product_id"]),
            )

    conn.execute("UPDATE orders SET status = ? WHERE id = ?", (new_status, order_id))
    conn.commit()
    conn.close()
    return jsonify({"order_id": order_id, "status": new_status})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
