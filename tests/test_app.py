import os
import tempfile
import unittest

# Configure isolated test DB before importing app
_tmp_dir = tempfile.TemporaryDirectory()
os.environ["KISYNC_DB_PATH"] = os.path.join(_tmp_dir.name, "test_kisync.db")

from app import app  # noqa: E402
from db import init_db  # noqa: E402


class KisyncTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        _tmp_dir.cleanup()

    def test_pages_render(self):
        for route in ["/", "/smart-match", "/jobs", "/rentals", "/farmer", "/farmer/1", "/product/1", "/about"]:
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 200, f"Route {route} failed")

        # Also test /farmer logged out
        self.client.post("/api/farmer/logout")
        resp_logged_out = self.client.get("/farmer")
        self.assertEqual(resp_logged_out.status_code, 200)

    def test_qr_svg_endpoints(self):
        r1 = self.client.get("/qr/farmer/1.svg")
        self.assertEqual(r1.status_code, 200)
        self.assertIn("image/svg+xml", r1.content_type)
        self.assertIn(b"<svg", r1.data)

        r2 = self.client.get("/qr/product/1.svg")
        self.assertEqual(r2.status_code, 200)
        self.assertIn(b"<svg", r2.data)

    def test_smart_match_multi_farmer_aggregation(self):
        resp = self.client.post(
            "/api/match",
            json={"query": "Tomatoes", "required_qty": 35, "max_distance_km": 25, "priority": "balanced"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["fully_fulfilled"])
        self.assertEqual(data["fulfilled_qty"], 35.0)
        self.assertGreaterEqual(len(data["aggregation_plan"]), 2)
        self.assertTrue(len(data["matches"][0]["reasons"]) >= 2)

    def test_order_creation_stock_reservation_and_cancel_restore(self):
        # Check initial stock of product 1 (Desi Vine Tomatoes = 28)
        prods = self.client.get("/api/products?q=Tomatoes").get_json()["products"]
        p1 = next(p for p in prods if p["id"] == 1)
        initial_stock = p1["stock_qty"]

        order_resp = self.client.post(
            "/api/orders",
            json={
                "customer_name": "Test Buyer",
                "customer_phone": "9988776655",
                "customer_address": "Kothrud, Pune",
                "fulfilment_type": "delivery",
                "distance_km": 6.5,
                "payment_method": "online",
                "items": [{"product_id": 1, "quantity": 3}],
            },
        )
        self.assertEqual(order_resp.status_code, 201)
        odata = order_resp.get_json()
        self.assertEqual(odata["delivery_fee"], 40.0)  # 3-8 km slab
        self.assertEqual(odata["subtotal"], p1["price"] * 3)
        self.assertEqual(odata["total_amount"], odata["subtotal"] + 40.0)
        self.assertIn("pickup_slot", odata)

        # Verify profit metrics & price advisor API
        self.assertGreater(p1["profit_gain_pct"], 0)
        adv = self.client.get("/api/price-advisor?name=Tomatoes&category=Vegetables&price=34")
        self.assertEqual(adv.status_code, 200)
        adv_data = adv.get_json()
        self.assertEqual(adv_data["mandi_price"], 18.0)
        self.assertGreater(adv_data["extra_profit_per_unit"], 0)

        # Verify stock decreased
        prods_after = self.client.get("/api/products?q=Tomatoes").get_json()["products"]
        p1_after = next(p for p in prods_after if p["id"] == 1)
        self.assertEqual(p1_after["stock_qty"], initial_stock - 3)

        # Lookup order by code
        track = self.client.get(f"/api/orders/{odata['order_code']}")
        self.assertEqual(track.status_code, 200)
        order_id = track.get_json()["id"]

        # Login as farmer 1 and cancel order -> stock restores
        self.client.post("/api/farmer/demo")
        cancel = self.client.patch(f"/api/farmer/orders/{order_id}/status", json={"status": "Cancelled"})
        self.assertEqual(cancel.status_code, 200)

        prods_restored = self.client.get("/api/products?q=Tomatoes").get_json()["products"]
        p1_restored = next(p for p in prods_restored if p["id"] == 1)
        self.assertEqual(p1_restored["stock_qty"], initial_stock)

    def test_demand_and_jobs_flows(self):
        d_resp = self.client.post(
            "/api/demand",
            json={
                "customer_name": "Kiran",
                "customer_area": "Aundh",
                "product_name": "Desi Vine Tomatoes",
                "category": "Vegetables",
                "quantity_kg": 8,
                "max_price": 40,
            },
        )
        self.assertEqual(d_resp.status_code, 201)

        self.client.post("/api/farmer/demo")
        j_resp = self.client.post(
            "/api/jobs",
            json={
                "title": "Test Sorting Task",
                "task_type": "Sorting & Packing",
                "wage_per_day": 500,
                "slots_total": 1,
                "work_date": "2026-12-12",
            },
        )
        self.assertEqual(j_resp.status_code, 201)
        job_id = j_resp.get_json()["id"]

        a_resp = self.client.post(
            f"/api/jobs/{job_id}/apply",
            json={"applicant_name": "Worker A", "applicant_phone": "9123456780"},
        )
        self.assertEqual(a_resp.status_code, 200)
        self.assertEqual(a_resp.get_json()["status"], "Filled")

    def test_machinery_rentals_flow(self):
        r_list = self.client.get("/api/rentals")
        self.assertEqual(r_list.status_code, 200)
        self.assertGreaterEqual(len(r_list.get_json()["machines"]), 5)

        self.client.post("/api/farmer/demo")
        create_resp = self.client.post(
            "/api/rentals",
            json={
                "machine_name": "Chaff Cutter",
                "category": "Harvest & Processing",
                "rate_per_hour": 150,
                "rate_per_day": 700,
                "security_deposit": 300,
                "operator_included": False,
                "description": "Electric chaff cutter for fodder",
            },
        )
        self.assertEqual(create_resp.status_code, 201)
        mid = create_resp.get_json()["id"]

        book_resp = self.client.post(
            f"/api/rentals/{mid}/book",
            json={
                "renter_name": "Suresh Kale",
                "renter_phone": "9811223344",
                "renter_village": "Mulshi",
                "rental_unit": "day",
                "duration": 2,
                "start_date": "2026-12-20",
            },
        )
        self.assertEqual(book_resp.status_code, 201)
        bdata = book_resp.get_json()
        self.assertEqual(bdata["total_rent"], 1400.0)
        self.assertTrue(bdata["booking_code"].startswith("KR-"))

        tog = self.client.patch(f"/api/rentals/{mid}/toggle")
        self.assertEqual(tog.status_code, 200)
        self.assertEqual(tog.get_json()["available"], 0)

    def test_bulk_order_images_and_jobs_i18n(self):
        # Bulk order page renders
        bulk_page = self.client.get("/bulk-order")
        self.assertEqual(bulk_page.status_code, 200)
        self.assertIn(b"bulk-item-card", bulk_page.data)

        # Jobs page includes i18n hooks for job cards
        jobs_page = self.client.get("/jobs")
        self.assertEqual(jobs_page.status_code, 200)
        self.assertIn(b"data-job-title", jobs_page.data)

        # Product images present for fruits & vegetables
        prods = self.client.get("/api/products?q=Tomatoes").get_json()["products"]
        p1 = next(p for p in prods if p["id"] == 1)
        self.assertEqual(p1["image_url"], "/static/images/products/tomatoes.jpg")

        # Bulk order (>= 5 units) applies 5% bulk discount
        bulk_resp = self.client.post(
            "/api/orders",
            json={
                "customer_name": "Hostel Mess",
                "customer_phone": "9876500001",
                "fulfilment_type": "pickup",
                "payment_method": "online",
                "is_bulk_order": True,
                "items": [{"product_id": 1, "quantity": 5}],
            },
        )
        self.assertEqual(bulk_resp.status_code, 201)
        bdata = bulk_resp.get_json()
        self.assertTrue(bdata["is_bulk_order"])
        expected_gross = round(p1["price"] * 5, 2)
        expected_disc = round(expected_gross * 0.05, 2)
        self.assertEqual(bdata["bulk_discount"], expected_disc)
        self.assertEqual(bdata["subtotal"], round(expected_gross - expected_disc, 2))


if __name__ == "__main__":
    unittest.main()
