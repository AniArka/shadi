import json
import sys
import unittest
from pathlib import Path
from unittest import mock

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

import lambda_handler  # noqa: E402
from solver import solve_seating  # noqa: E402


class TestSeatingSolver(unittest.TestCase):
    def test_401_guests_overflow(self):
        guests = [
            {
                "id": f"G{i:03d}",
                "name": f"Guest {i}",
                "family": f"Fam{i % 10}",
                "diet": ["Veg", "Non-Veg", "Jain"][i % 3],
                "elderly": False,
                "wheelchair": False,
                "conflict_with": [],
            }
            for i in range(1, 402)
        ]
        result = solve_seating(guests)
        self.assertEqual(result["total_guests"], 401)
        self.assertEqual(len(result["assignments"]), 400)
        self.assertEqual(result["unplaced_count"], 1)
        self.assertFalse(result["all_hard_constraints_satisfied"])

    def test_elderly_hard_constraint_not_relaxed(self):
        guests = [
            {
                "id": f"E{i:03d}",
                "name": f"Elder {i}",
                "family": "F",
                "diet": "Veg",
                "elderly": True,
                "wheelchair": False,
                "conflict_with": [],
            }
            for i in range(1, 152)
        ]
        result = solve_seating(guests)
        self.assertEqual(len(result["assignments"]), 150)
        self.assertEqual(result["unplaced_count"], 1)
        self.assertEqual(result["insights"]["elderly_in_warm"], 150)
        self.assertFalse(result["all_hard_constraints_satisfied"])

    def test_wheelchair_hard_constraint_not_relaxed(self):
        guests = [
            {
                "id": f"W{i:03d}",
                "name": f"WC {i}",
                "family": "F",
                "diet": "Veg",
                "elderly": False,
                "wheelchair": True,
                "conflict_with": [],
            }
            for i in range(1, 152)
        ]
        result = solve_seating(guests)
        self.assertEqual(len(result["assignments"]), 150)
        self.assertEqual(result["unplaced_count"], 1)
        self.assertEqual(result["insights"]["wheelchair_ok"], 150)
        self.assertFalse(result["all_hard_constraints_satisfied"])

    def test_conflict_separation(self):
        guests = [
            {"id": "G001", "name": "Uncle A", "family": "Sharma", "diet": "Veg", "conflict_with": ["G002"]},
            {"id": "G002", "name": "Uncle B", "family": "Sharma", "diet": "Veg", "conflict_with": ["G001"]},
        ]
        result = solve_seating(guests)
        self.assertNotEqual(result["assignments"]["G001"], result["assignments"]["G002"])
        self.assertTrue(result["all_hard_constraints_satisfied"])


class TestLambdaHandler(unittest.TestCase):
    def test_invalid_json_returns_400(self):
        response = lambda_handler.handler({"requestContext": {}, "body": "{bad json"}, None)
        self.assertEqual(response["statusCode"], 400)

    def test_non_object_body_returns_400(self):
        response = lambda_handler.handler({"requestContext": {}, "body": json.dumps([1, 2, 3])}, None)
        self.assertEqual(response["statusCode"], 400)

    def test_smoke_request_without_table(self):
        event = {
            "requestContext": {},
            "body": json.dumps({
                "event_id": "smoke-test",
                "guests": [
                    {
                        "id": "G001",
                        "name": "Dada ji",
                        "family": "Sharma",
                        "diet": "Veg",
                        "elderly": True,
                        "wheelchair": False,
                        "conflict_with": [],
                    }
                ],
            }),
        }
        with mock.patch.object(lambda_handler, "TABLE_NAME", ""):
            response = lambda_handler.handler(event, None)
        self.assertEqual(response["statusCode"], 200)
        body = json.loads(response["body"])
        self.assertTrue(body["all_hard_constraints_satisfied"])
        self.assertEqual(body["unplaced_count"], 0)
        self.assertFalse(body["persisted"])

    def test_dynamodb_failure_returns_500(self):
        event = {"requestContext": {}, "body": json.dumps({"event_id": "smoke-test", "guests": []})}
        with mock.patch.object(lambda_handler, "TABLE_NAME", "fake-table"), mock.patch.object(
            lambda_handler, "_save_to_dynamodb", side_effect=RuntimeError("DynamoDB unreachable")
        ):
            response = lambda_handler.handler(event, None)
        self.assertEqual(response["statusCode"], 500)


if __name__ == "__main__":
    unittest.main()
