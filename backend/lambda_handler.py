"""
AWS Lambda handler for Shaadi Seating Solver.
Triggered directly by API Gateway HTTP API or AWS Step Functions.
Persists seating plans to Amazon DynamoDB when TABLE_NAME is configured.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from typing import Any

from solver import solve_seating

TABLE_NAME = os.environ.get("TABLE_NAME", "")


CORS_HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "POST,OPTIONS",
}


def _response(status_code: int, payload: dict[str, Any], is_http_event: bool) -> dict[str, Any]:
    if is_http_event:
        return {
            "statusCode": status_code,
            "headers": CORS_HEADERS,
            "body": json.dumps(payload),
        }
    return payload


def _save_to_dynamodb(plan: dict[str, Any], event_id: str) -> str:
    if not TABLE_NAME:
        return ""
    import boto3

    plan_id = uuid.uuid4().hex
    sk = f"PLAN#{time.time_ns()}#{plan_id}"
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(TABLE_NAME)
    table.put_item(
        Item={
            "pk": f"EVENT#{event_id}",
            "sk": sk,
            "plan_id": plan_id,
            "total_guests": plan["total_guests"],
            "total_tables": plan["total_tables"],
            "all_hard_constraints_satisfied": plan["all_hard_constraints_satisfied"],
            "unplaced_count": plan["unplaced_count"],
            "insights": json.dumps(plan["insights"]),
            "assignments": json.dumps(plan["assignments"]),
        }
    )
    return sk


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    is_http_event = isinstance(event, dict) and "requestContext" in event

    # Support both API Gateway HTTP API proxy event and direct Step Functions payload
    body: Any = event
    if isinstance(event, dict) and "body" in event and event["body"] is not None:
        try:
            body = json.loads(event["body"]) if isinstance(event["body"], str) else event["body"]
        except (TypeError, json.JSONDecodeError) as exc:
            return _response(400, {"error": f"Invalid JSON body: {exc}"}, is_http_event)

    if body is None:
        body = {}
    if not isinstance(body, dict):
        return _response(400, {"error": "Request body must be a JSON object."}, is_http_event)

    constraints = body.get("constraints")
    guests = body.get("guests")
    previous_assignments = body.get("previous_assignments")
    event_id = body.get("event_id") or "winter-shaadi-2026"

    result = solve_seating(
        guests=guests,
        constraints=constraints,
        previous_assignments=previous_assignments,
    )

    try:
        saved_sk = _save_to_dynamodb(result, event_id)
    except Exception as exc:
        print(f"[dynamodb] persistence failed: {exc}")
        if is_http_event:
            return _response(500, {"error": "Failed to persist seating plan to DynamoDB."}, True)
        raise

    if saved_sk:
        result["saved_sk"] = saved_sk
        result["persisted"] = True
    else:
        result["persisted"] = False

    return _response(200, result, is_http_event)
