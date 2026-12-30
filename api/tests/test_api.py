import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

# Use an isolated database and a copied CSV fixture for deterministic tests.
TEMP_DIR = tempfile.TemporaryDirectory()
os.environ["INVENTORY_DB_PATH"] = str(Path(TEMP_DIR.name) / "test.db")
os.environ["INVENTORY_CSV_PATH"] = str(Path(__file__).resolve().parents[1] / "data" / "practice-data.csv")
Path(os.environ["INVENTORY_DB_PATH"]).unlink(missing_ok=True)

from app.main import app  # noqa: E402

client_context = TestClient(app)
client_context.__enter__()
client = client_context


class InventoryAPITests(unittest.TestCase):
    def test_root_redirects_to_api_docs(self):
        response = client.get("/", follow_redirects=False)
        self.assertEqual(response.status_code, 307)
        self.assertEqual(response.headers["location"], "/docs")

    def test_00_seed_and_list_records(self):
        response = client.get("/products")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 24)

    def test_create_valid_product(self):
        response = client.post("/products", json={
            "sku": "SKU-TEST", "name": "Test Item", "quantity": 7,
            "reorder_level": 3, "role": "owner"
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["sku"], "SKU-TEST")

    def test_empty_body_rejected(self):
        response = client.post("/products", json={})
        self.assertEqual(response.status_code, 422)

    def test_negative_quantity_rejected(self):
        response = client.post("/products", json={
            "sku": "SKU-BAD", "name": "Bad Item", "quantity": -1,
            "reorder_level": 2, "role": "agent"
        })
        self.assertEqual(response.status_code, 422)

    def test_patch_updates_only_requested_field(self):
        created = client.post("/products", json={
            "sku": "SKU-PATCH", "name": "Patch Item", "quantity": 2,
            "reorder_level": 1, "role": "requester"
        }).json()
        response = client.patch(f"/products/{created['record_id']}", json={"quantity": 8})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["quantity"], 8)
        self.assertEqual(response.json()["name"], "Patch Item")

    def test_missing_record_returns_404(self):
        response = client.get("/products/999999")
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
