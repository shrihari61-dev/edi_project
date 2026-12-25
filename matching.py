from datetime import datetime

COMMISSION_RATE = 0.05  # 5% platform commission on completed product subtotal

BULK_DISCOUNT_TIERS = [
    {"min_qty": 20.0, "rate": 0.10, "label": "20+ units (10% Bulk Discount)"},
    {"min_qty": 5.0, "rate": 0.05, "label": "5–19 units (5% Bulk Discount)"},
]

PRODUCT_IMAGE_MAP = [
    ({"tomato", "टोमॅटो", "टमाटर"}, "/static/images/products/tomatoes.jpg"),
    ({"spinach", "palak", "पालक"}, "/static/images/products/spinach.jpg"),
    ({"coriander", "kothimbir", "कोथिंबीर", "धनिया"}, "/static/images/products/coriander.jpg"),
    ({"peas", "matar", "मटार", "मटर"}, "/static/images/products/peas.jpg"),
    ({"onion", "kanda", "कांदा", "प्याज"}, "/static/images/products/onions.jpg"),
    ({"potato", "batata", "बटाटा", "आलू"}, "/static/images/products/potatoes.jpg"),
    ({"fig", "anjeer", "अंजीर"}, "/static/images/products/figs.jpg"),
    ({"banana", "केळी", "केला"}, "/static/images/products/bananas.jpg"),
]


def get_product_image_url(product_name):
    """Return a realistic local image URL for known fruits and vegetables, or None."""
    name_l = (product_name or "").strip().lower()
    for keywords, url in PRODUCT_IMAGE_MAP:
        if any(k in name_l for k in keywords):
            return url
    return None


def calculate_bulk_discount(qty, unit_price):
    """Return (discount_rate, discount_amount, final_line_total) for bulk order quantities."""
    q = max(0.0, float(qty or 0.0))
    p = max(0.0, float(unit_price or 0.0))
    gross = round(q * p, 2)
    rate = 0.0
    for tier in BULK_DISCOUNT_TIERS:
        if q >= tier["min_qty"]:
            rate = tier["rate"]
            break
    discount_amt = round(gross * rate, 2)
    return rate, discount_amt, round(gross - discount_amt, 2)

DELIVERY_SLABS = [
    {"max_km": 3.0, "fee": 20.0, "label": "0–3 km (Local Farm Run)"},
    {"max_km": 8.0, "fee": 40.0, "label": "3–8 km (City Zone)"},
    {"max_km": 15.0, "fee": 70.0, "label": "8–15 km (Hybrid Local Partner)"},
    {"max_km": 9999.0, "fee": 100.0, "label": "15+ km (Extended Village Route)"},
]

# Regional Pune / Western Maharashtra benchmark prices (₹ per standard unit)
# mandi = typical APMC/middleman farmgate payout to farmer
# retail = typical city supermarket/retailer price paid by customer
# suggested = balanced KISYNC direct price (higher farmer net + lower customer cost)
REGIONAL_PRICE_BENCHMARKS = [
    ({"tomato", "टोमॅटो", "टमाटर"}, {"mandi": 18.0, "retail": 46.0, "suggested": 34.0}),
    ({"onion", "kanda", "कांदा", "प्याज"}, {"mandi": 19.0, "retail": 42.0, "suggested": 31.0}),
    ({"potato", "batata", "बटाटा", "आलू"}, {"mandi": 17.0, "retail": 38.0, "suggested": 28.0}),
    ({"spinach", "palak", "पालक"}, {"mandi": 10.0, "retail": 30.0, "suggested": 22.0}),
    ({"coriander", "kothimbir", "कोथिंबीर", "धनिया"}, {"mandi": 9.0, "retail": 28.0, "suggested": 20.0}),
    ({"peas", "matar", "मटार", "मटर"}, {"mandi": 36.0, "retail": 82.0, "suggested": 64.0}),
    ({"okra", "bhindi", "भेंडी", "भिंडी"}, {"mandi": 24.0, "retail": 58.0, "suggested": 44.0}),
    ({"milk", "दूध"}, {"mandi": 44.0, "retail": 85.0, "suggested": 70.0}),
    ({"curd", "dahi", "दही"}, {"mandi": 55.0, "retail": 105.0, "suggested": 85.0}),
    ({"egg", "अंडी", "अंडे"}, {"mandi": 54.0, "retail": 96.0, "suggested": 82.0}),
    ({"indrayani", "rice", "तांदूळ", "चावल"}, {"mandi": 48.0, "retail": 94.0, "suggested": 76.0}),
    ({"tur dal", "toor", "तूर डाळ", "तूर दाल"}, {"mandi": 92.0, "retail": 168.0, "suggested": 140.0}),
    ({"jowar", "ज्वारी", "ज्वार"}, {"mandi": 32.0, "retail": 64.0, "suggested": 52.0}),
    ({"fig", "anjeer", "अंजीर"}, {"mandi": 85.0, "retail": 210.0, "suggested": 155.0}),
    ({"mango", "आंबा", "आम"}, {"mandi": 105.0, "retail": 240.0, "suggested": 185.0}),
    ({"banana", "केळी", "केला"}, {"mandi": 24.0, "retail": 56.0, "suggested": 44.0}),
    ({"honey", "मध", "शहद"}, {"mandi": 185.0, "retail": 410.0, "suggested": 315.0}),
]


def get_price_benchmark(product_name, category="Vegetables", current_price=None):
    """Return Pune-region mandi, retail, and fair suggested direct price for a crop."""
    name_l = (product_name or "").strip().lower()
    for keywords, bench in REGIONAL_PRICE_BENCHMARKS:
        if any(k in name_l for k in keywords):
            return dict(bench)

    base = float(current_price) if current_price and float(current_price) > 0 else 45.0
    cat_margins = {
        "Vegetables": (0.52, 1.28),
        "Fruits": (0.54, 1.30),
        "Dairy": (0.60, 1.22),
        "Eggs": (0.64, 1.18),
        "Grains & Pulses": (0.62, 1.22),
        "Other Produce": (0.58, 1.26),
    }
    mandi_ratio, retail_ratio = cat_margins.get(category, (0.56, 1.25))
    return {
        "mandi": round(base * mandi_ratio, 1),
        "retail": round(base * retail_ratio, 1),
        "suggested": round(base, 1),
    }


def compute_profit_metrics(price, mandi_price, retail_price):
    """Compute farmer net take-home, extra profit vs middleman, and customer retail savings."""
    p = max(1.0, float(price or 0.0))
    mandi = max(1.0, float(mandi_price or round(p * 0.56, 1)))
    retail = max(p, float(retail_price or round(p * 1.25, 1)))

    commission_amt = round(p * COMMISSION_RATE, 2)
    farmer_net = round(p - commission_amt, 2)
    extra_profit = round(farmer_net - mandi, 2)
    profit_gain_pct = round((extra_profit / mandi) * 100.0, 1) if mandi > 0 else 0.0

    cust_savings = round(max(0.0, retail - p), 2)
    cust_savings_pct = round((cust_savings / retail) * 100.0, 1) if retail > 0 else 0.0

    return {
        "mandi_price": round(mandi, 2),
        "retail_price": round(retail, 2),
        "commission_per_unit": commission_amt,
        "farmer_net_price": farmer_net,
        "extra_profit_per_unit": extra_profit,
        "profit_gain_pct": profit_gain_pct,
        "customer_savings_per_unit": cust_savings,
        "customer_savings_pct": cust_savings_pct,
    }


def _parse_dt(value):
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt)
        except (ValueError, TypeError):
            continue
    return datetime.now()


def compute_freshness_metrics(harvested_at, expires_at, now=None):
    """Calculate freshness score, urgency badge, and human-friendly timings."""
    now = now or datetime.now()
    harvested_dt = _parse_dt(harvested_at)
    expires_dt = _parse_dt(expires_at)

    total_span_h = max((expires_dt - harvested_dt).total_seconds() / 3600.0, 1.0)
    elapsed_h = max((now - harvested_dt).total_seconds() / 3600.0, 0.0)
    hours_left = (expires_dt - now).total_seconds() / 3600.0

    remaining_ratio = max(0.0, min(1.0, hours_left / total_span_h))
    freshness_score = int(round(remaining_ratio * 100))

    if hours_left <= 0:
        urgency = "expired"
        badge = "Expired"
    elif hours_left <= 24:
        urgency = "critical"
        badge = "Consume Soon — Priority"
    elif elapsed_h <= 12:
        urgency = "ultra"
        badge = "Ultra Fresh"
    elif freshness_score >= 65:
        urgency = "fresh"
        badge = "Farm Fresh"
    else:
        urgency = "normal"
        badge = "Good Stock"

    if elapsed_h < 1:
        harvest_ago = "Harvested just now"
    elif elapsed_h < 24:
        harvest_ago = f"Harvested {int(round(elapsed_h))}h ago"
    else:
        harvest_ago = f"Harvested {int(round(elapsed_h / 24))}d ago"

    if hours_left <= 0:
        expiry_text = "Past shelf life"
    elif hours_left < 48:
        expiry_text = f"{int(round(hours_left))}h shelf life left"
    else:
        expiry_text = f"{int(round(hours_left / 24))}d shelf life left"

    return {
        "freshness_score": freshness_score,
        "hours_since_harvest": round(elapsed_h, 1),
        "hours_left": round(hours_left, 1),
        "urgency": urgency,
        "badge": badge,
        "harvest_ago": harvest_ago,
        "expiry_text": expiry_text,
    }


def calculate_delivery_fee(distance_km, fulfilment_type):
    """Return (fee, slab_label) based on fulfilment type and distance slabs."""
    if fulfilment_type == "pickup":
        return 0.0, "Farm / Collection Point Pickup (₹0)"

    dist = max(0.0, float(distance_km or 0.0))
    for slab in DELIVERY_SLABS:
        if dist <= slab["max_km"]:
            return slab["fee"], f"{slab['label']} — ₹{int(slab['fee'])}"
    return 100.0, "15+ km — ₹100"


def enrich_product(row, now=None):
    """Convert a sqlite3.Row joined product+farmer record into a rich dict."""
    item = dict(row)
    metrics = compute_freshness_metrics(item["harvested_at"], item["expires_at"], now=now)
    item.update(metrics)
    fee, slab = calculate_delivery_fee(item.get("distance_km", 5.0), "delivery")
    item["est_delivery_fee"] = fee
    item["delivery_slab"] = slab

    bench = get_price_benchmark(item["name"], item.get("category", "Vegetables"), item["price"])
    mandi = item.get("mandi_price") or bench["mandi"]
    retail = item.get("retail_price") or bench["retail"]
    item.update(compute_profit_metrics(item["price"], mandi, retail))
    item["image_url"] = get_product_image_url(item["name"])
    return item


def smart_match_products(enriched_products, query="", required_qty=1.0, max_distance_km=25.0, priority="balanced"):
    """
    Match customer demand against multi-farmer supply.
    Prioritizes freshness & wastage reduction, proximity, price, and stock coverage,
    and explains every recommendation transparently.
    """
    q = (query or "").strip().lower()
    req_qty = max(0.5, float(required_qty or 1.0))
    max_dist = max(1.0, float(max_distance_km or 25.0))

    candidates = []
    for p in enriched_products:
        if p["stock_qty"] <= 0 or p["hours_left"] <= 0:
            continue
        if p["distance_km"] > max_dist:
            continue
        searchable = " ".join(
            [p["name"], p["category"], p["description"], p["farm_name"], p["farmer_name"], p["village"]]
        ).lower()
        if q and q not in searchable:
            continue
        candidates.append(dict(p))

    if not candidates:
        return {
            "matches": [],
            "aggregation_plan": [],
            "total_available_qty": 0.0,
            "fulfilled_qty": 0.0,
            "fully_fulfilled": False,
            "shortfall_qty": req_qty,
        }

    prices = [c["price"] for c in candidates]
    min_price = min(prices)
    max_price = max(prices)

    weights = {
        "balanced": {"fresh": 0.35, "urgency": 0.25, "dist": 0.25, "price": 0.15},
        "freshness": {"fresh": 0.50, "urgency": 0.30, "dist": 0.10, "price": 0.10},
        "nearest": {"fresh": 0.20, "urgency": 0.15, "dist": 0.55, "price": 0.10},
        "lowest_price": {"fresh": 0.20, "urgency": 0.15, "dist": 0.15, "price": 0.50},
    }.get(priority, {"fresh": 0.35, "urgency": 0.25, "dist": 0.25, "price": 0.15})

    for c in candidates:
        fresh_norm = c["freshness_score"] / 100.0
        urgency_norm = 1.0 if c["hours_left"] <= 24 else (0.7 if c["hours_left"] <= 48 else 0.35)
        dist_norm = max(0.0, 1.0 - (c["distance_km"] / max(max_dist, 1.0)))
        if max_price > min_price:
            price_norm = 1.0 - ((c["price"] - min_price) / (max_price - min_price))
        else:
            price_norm = 1.0

        score = (
            weights["fresh"] * fresh_norm
            + weights["urgency"] * urgency_norm
            + weights["dist"] * dist_norm
            + weights["price"] * price_norm
        ) * 100.0

        reasons = [
            f"{c['harvest_ago']} ({c['freshness_score']}% freshness score)",
            f"{c['distance_km']} km away in {c['village']}",
            f"Farmer earns +{c['profit_gain_pct']}% more than mandi rate (you save ₹{c['customer_savings_per_unit']:g}/{c['unit']} vs retail)",
        ]
        if c["hours_left"] <= 24:
            reasons.append("Priority match to prevent farm wastage (expiring within 24h)")
        if c["stock_qty"] >= req_qty:
            reasons.append(f"Single farm fulfills full {req_qty:g} {c['unit']} demand")
        else:
            reasons.append(f"Contributes {c['stock_qty']:g} {c['unit']} toward aggregated supply")
        if c.get("is_organic"):
            reasons.append("Naturally grown / organic produce")

        c["match_score"] = round(score, 1)
        c["reasons"] = reasons

    candidates.sort(key=lambda x: x["match_score"], reverse=True)

    remaining = req_qty
    aggregation_plan = []
    for c in candidates:
        if remaining <= 0:
            break
        take_qty = round(min(c["stock_qty"], remaining), 2)
        if take_qty <= 0:
            continue
        aggregation_plan.append(
            {
                "product_id": c["id"],
                "product_name": c["name"],
                "farmer_id": c["farmer_id"],
                "farmer_name": c["farmer_name"],
                "farm_name": c["farm_name"],
                "village": c["village"],
                "distance_km": c["distance_km"],
                "allocated_qty": take_qty,
                "unit": c["unit"],
                "unit_price": c["price"],
                "line_subtotal": round(take_qty * c["price"], 2),
                "extra_farmer_profit": round(take_qty * c["extra_profit_per_unit"], 2),
                "freshness_score": c["freshness_score"],
                "badge": c["badge"],
                "match_score": c["match_score"],
                "reasons": c["reasons"],
            }
        )
        remaining = round(remaining - take_qty, 2)

    total_available = round(sum(c["stock_qty"] for c in candidates), 2)
    fulfilled_qty = round(req_qty - max(0.0, remaining), 2)

    return {
        "matches": candidates,
        "aggregation_plan": aggregation_plan,
        "total_available_qty": total_available,
        "fulfilled_qty": fulfilled_qty,
        "fully_fulfilled": remaining <= 0,
        "shortfall_qty": max(0.0, remaining),
    }
