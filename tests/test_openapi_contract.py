import dataclasses
import re
from pathlib import Path

import yaml
from openapi_spec_validator import validate

from app.core.errors import ErrorCode
from app.domain.catalog import MOOD_TAGS, SLOW_TIMES, TARGET_CUSTOMERS
from app.domain.collab_request import CollabRequest, CollabType, RequestSource, RequestStatus

ROOT = Path(__file__).resolve().parent.parent
SPEC = yaml.safe_load((ROOT / "api" / "openapi.yaml").read_text(encoding="utf-8"))
HTTP_METHODS = {"get", "put", "post", "delete", "patch"}
SCHEMAS = SPEC["components"]["schemas"]


def _table_rows() -> dict[tuple[str, str], str]:
    """(METHOD, path) -> status, from docs/endpoints.md. Query strings are not part of the path."""
    rows = {}
    for line in (ROOT / "docs" / "endpoints.md").read_text(encoding="utf-8").splitlines():
        if re.match(r"\| F\d", line):
            cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
            rows[(cells[1], cells[2].split("?")[0])] = cells[5]
    return rows


def _operations() -> dict[tuple[str, str], dict]:
    return {
        (method.upper(), path): op
        for path, item in SPEC["paths"].items()
        for method, op in item.items()
        if method in HTTP_METHODS
    }


def test_valid_openapi_31():
    assert SPEC["openapi"].startswith("3.1")
    validate(SPEC)


def test_operations_match_endpoint_table():
    assert set(_operations()) == set(_table_rows())


def test_x_status_matches_table():
    rows = _table_rows()
    for key, op in _operations().items():
        assert op["x-status"] in {"draft", "tbd"}, key
        assert op["x-status"] == rows[key], key


def test_error_code_enum_matches_code():
    enum = SCHEMAS["ErrorResponse"]["properties"]["error"]["properties"]["code"]["enum"]
    assert set(enum) == {c.value for c in ErrorCode}


# M1-04: reshaped to contract v0.3.0 / DB values (D-11)
def test_collab_request_enums_match_domain():
    props = SCHEMAS["CollabRequest"]["properties"]
    assert set(props["status"]["enum"]) == {s.value for s in RequestStatus}
    assert set(props["source"]["enum"]) == {s.value for s in RequestSource}
    assert set(SCHEMAS["CollaborationType"]["enum"]) == {t.value for t in CollabType}


# M1-04: reshaped to contract v0.3.0 / DB values (D-11)
def test_collab_request_properties_match_domain():
    # the create body fields (contract) must all exist on the domain entity
    body = set(SCHEMAS["CollabRequestCreate"]["properties"])
    fields = {f.name for f in dataclasses.fields(CollabRequest)}
    assert body | {"id", "status", "responded_at"} == fields


def test_cancel_operation_declares_errors():
    op = _operations()[("POST", "/v1/collab-requests/{id}/cancel")]
    assert {"403", "404", "409"} <= set(op["responses"])


def test_no_auth_paths_and_public_security_empty():
    assert not any(path.startswith("/v1/auth") for path in SPEC["paths"])
    for (method, path), op in _operations().items():
        if path.startswith("/v1/public"):
            assert op["security"] == [], (method, path)


def test_business_scoped_paths_declare_business_id():
    assert not any(path.startswith("/v1/me/business") for path in SPEC["paths"])
    components = SPEC["components"]["parameters"]
    for path, item in SPEC["paths"].items():
        if "{business_id}" not in path:
            continue
        for method, op in item.items():
            if method not in HTTP_METHODS:
                continue
            params = [
                components[p["$ref"].rsplit("/", 1)[1]] if "$ref" in p else p
                for p in item.get("parameters", []) + op.get("parameters", [])
            ]
            match = [p for p in params if p["name"] == "business_id"]
            assert match, (method, path)
            assert match[0]["in"] == "path" and match[0]["required"] is True, (method, path)
            assert match[0]["schema"]["type"] == "integer", (method, path)


def _params(item, op):
    components = SPEC["components"]["parameters"]
    return [
        components[p["$ref"].rsplit("/", 1)[1]] if "$ref" in p else p
        for p in item.get("parameters", []) + op.get("parameters", [])
    ]


def test_path_id_parameters_are_integers():
    for path, item in SPEC["paths"].items():
        for method, op in item.items():
            if method in HTTP_METHODS:
                for p in _params(item, op):
                    if p["in"] == "path" and p["name"] == "id":
                        assert p["schema"]["type"] == "integer", (method, path)


def test_create_requires_sender_business_id():
    assert "sender_business_id" in SCHEMAS["CollabRequestCreate"]["required"]


def test_business_id_query_only_on_recommendations_and_measurements():
    refs = {
        key
        for key, op in _operations().items()
        if any(p.get("$ref", "").endswith("/BusinessIdQuery") for p in op.get("parameters", []))
    }
    assert refs == {("GET", "/v1/recommendations"), ("GET", "/v1/me/measurements")}
    for key in refs:
        assert "403" in _operations()[key]["responses"], key


def test_recommendation_requires_match_id():
    assert any(
        "match_id" in part.get("required", []) for part in SCHEMAS["Recommendation"]["allOf"]
    )


def test_status_and_source_enums_are_database_values():
    props = SCHEMAS["CollabRequest"]["properties"]
    assert set(props["status"]["enum"]) == {"pending", "accepted", "rejected", "cancelled"}
    assert {s.value for s in RequestStatus} == set(props["status"]["enum"])
    assert set(props["source"]["enum"]) == {"ai_recommendation", "collab_post", "profile"}


def _resolve(node):
    while "$ref" in node:
        target = SPEC
        for part in node["$ref"].lstrip("#/").split("/"):
            target = target[part]
        node = target
    return node


def test_business_registration_operation_documents_responses():
    op = _operations()[("POST", "/v1/businesses")]
    assert op["security"]
    assert {"201", "401", "409", "422", "429"} <= set(op["responses"])


def test_business_registration_request_schema():
    schema = SCHEMAS["BusinessRegistrationCreate"]
    assert set(schema["required"]) == {"business_number", "representative_name"}
    assert set(schema["properties"]) == {
        "business_number",
        "representative_name",
        "business_name",
        "opening_date",
        "category",
    }
    assert re.fullmatch(schema["properties"]["business_number"]["pattern"], "0123456789")
    assert not re.fullmatch(schema["properties"]["business_number"]["pattern"], "012-34-56789")


def test_business_registered_response_schema():
    op = _operations()[("POST", "/v1/businesses")]
    data = _resolve(op["responses"]["201"]["content"]["application/json"]["schema"])["properties"][
        "data"
    ]
    registered = _resolve(data)
    assert {"business_id", "verification_status"} <= set(registered["required"])
    assert registered["properties"]["business_id"]["type"] == "integer"
    status = _resolve(registered["properties"]["verification_status"])
    assert set(status["enum"]) == {"pending", "verified", "rejected"}


def test_rate_limited_code_and_operations():
    enum = SCHEMAS["ErrorResponse"]["properties"]["error"]["properties"]["code"]["enum"]
    assert "RATE_LIMITED" in enum
    refs = {
        key
        for key, op in _operations().items()
        if op["responses"].get("429", {}).get("$ref", "").endswith("/RateLimited")
    }
    assert refs == {
        ("POST", "/v1/businesses"),
        ("POST", "/v1/businesses/{business_id}/verification"),
    }


def test_business_profile_option_enums_match_catalog():
    props = SCHEMAS["BusinessProfile"]["properties"]
    assert tuple(props["target_customers"]["items"]["enum"]) == TARGET_CUSTOMERS
    assert tuple(props["slow_times"]["items"]["enum"]) == SLOW_TIMES
    assert tuple(props["mood_tags"]["items"]["enum"]) == MOOD_TAGS


def test_business_profile_has_no_provisional_field_names():
    props = SCHEMAS["BusinessProfile"]["properties"]
    # names are split so the repo-wide leftover-name grep stays empty
    assert "indus" + "try" not in props
    assert "neighborhood" + "_id" not in props


# ---- demo contract (9 operations, pinned 2026-11-28) ----
DEMO_OPS = {
    "E-10": ("POST", "/v1/recommendations"),
    "E-11": ("GET", "/v1/recommendations"),
    "E-12": ("GET", "/v1/businesses/{id}/match-reasons"),
    "E-13": ("POST", "/v1/collab-requests"),
    "E-14": ("POST", "/v1/collab-requests/{id}/accept"),
    "E-18": ("POST", "/v1/ai/request-message"),
    "E-19": ("POST", "/v1/collab-requests/{id}/ideas"),
    "E-21": ("POST", "/v1/collab-requests/{id}/ideas/{idea_id}/select"),
    "E-22": ("POST", "/v1/collab-requests/{id}/contents"),
}


def _flat_props(node) -> dict:
    """Properties of a schema with $ref and allOf merged."""
    node = _resolve(node)
    props = dict(node.get("properties", {}))
    for part in node.get("allOf", []):
        props.update(_flat_props(part))
    return props


def _success(op, status) -> dict:
    schema = op["responses"][status]["content"]["application/json"]["schema"]
    return _flat_props(_flat_props(schema)["data"])


def _all_property_names(node) -> set[str]:
    node = _resolve(node)
    names = set(node.get("properties", {}))
    for child in [*node.get("properties", {}).values(), *node.get("allOf", [])]:
        names |= _all_property_names(child)
    if "items" in node:
        names |= _all_property_names(node["items"])
    return names


def test_demo_operations_exist_with_status_and_bearer():
    ops = _operations()
    for label, key in DEMO_OPS.items():
        assert key in ops, label
        assert "x-status" in ops[key], label
        assert {"bearerAuth": []} in ops[key]["security"], label


def test_recommendation_snapshot_shared_and_has_no_score():
    ops = _operations()
    post = ops[("POST", "/v1/recommendations")]["responses"]["200"]["content"]["application/json"]
    get = ops[("GET", "/v1/recommendations")]["responses"]["200"]["content"]["application/json"]
    assert post["schema"] == get["schema"]
    snapshot = post["schema"]["properties"]["data"]
    assert snapshot == {"$ref": "#/components/schemas/RecommendationSnapshot"}
    assert not [n for n in _all_property_names(snapshot) if "score" in n.lower()]
    reasons = _operations()[("GET", "/v1/businesses/{id}/match-reasons")]["responses"]["200"]
    reasons = reasons["content"]["application/json"]["schema"]["properties"]["data"]
    assert not [n for n in _all_property_names(reasons) if "score" in n.lower()]


def test_collab_request_create_uses_new_field_names():
    schema = SCHEMAS["CollabRequestCreate"]
    props = set(schema["properties"])
    assert {"collaboration_types", "preferred_period"} <= props
    assert not {"collab_type", "desired_timing"} & props
    assert schema["additionalProperties"] is False
    assert schema["properties"]["collaboration_types"]["minItems"] == 1
    item_ref = schema["properties"]["collaboration_types"]["items"]["$ref"]
    types_enum = SCHEMAS[item_ref.rsplit("/", 1)[-1]]["enum"]
    assert set(types_enum) == {
        "mutual_promotion",
        "joint_product",
        "pop_up",
        "joint_event",
        "other",
    }
    assert len(types_enum) == 5
    assert set(schema["properties"]["source"]["enum"]) == {
        "ai_recommendation",
        "collab_post",
        "profile",
    }
    op = _operations()[("POST", "/v1/collab-requests")]
    assert set(_success(op, "201")) == {"request_id", "status"}


def test_accept_response_includes_project_id():
    op = _operations()[("POST", "/v1/collab-requests/{id}/accept")]
    assert "project_id" in _success(op, "200")


def test_ai_responses_carry_disclosure():
    ops = _operations()
    for key, status in [
        (("POST", "/v1/ai/request-message"), "200"),
        (("POST", "/v1/collab-requests/{id}/ideas"), "201"),
        (("POST", "/v1/collab-requests/{id}/contents"), "201"),
    ]:
        assert {"ai_generated", "disclosure"} <= set(_success(ops[key], status)), key
        assert {"403", "429", "503", "504"} <= set(ops[key]["responses"]), key


def test_no_endpoint_not_implemented_wording():
    text = (ROOT / "api" / "openapi.yaml").read_text(encoding="utf-8")
    assert "No endpoint is implemented yet" not in text


def test_business_profile_category_enum_matches_code():
    from app.domain.recommendation_v12_rules import CATEGORIES

    enum = SCHEMAS["BusinessProfile"]["properties"]["category"]["enum"]
    assert enum == list(CATEGORIES)
    assert "x-provisional" not in SCHEMAS["BusinessProfile"]["properties"]["category"]


# v0.4 signup and business verification (E-03 to E-07, E-23)
ADMIN_OPS = [
    ("GET", "/v1/admin/business-verifications"),
    ("POST", "/v1/admin/business-verifications/{id}/approve"),
    ("POST", "/v1/admin/business-verifications/{id}/reject"),
]


def _data(op, code):
    body = op["responses"][code]["content"]["application/json"]["schema"]
    return _resolve(_resolve(body)["properties"]["data"])


def _codes(op):
    return set(op["responses"])


def test_e03_responses_and_duplicate_code():
    op = _operations()[("POST", "/v1/businesses")]
    assert {"201", "401", "409", "422", "429"} == _codes(op)
    ex = op["responses"]["201"]["content"]["application/json"]["example"]["data"]
    assert ex["verification_status"] == "pending"
    dup = SPEC["components"]["responses"]["BusinessNumberDuplicate"]
    assert dup["content"]["application/json"]["example"]["error"]["code"] == "BUSINESS_NUMBER_DUPLICATE"
    assert op["responses"]["409"]["$ref"].endswith("/BusinessNumberDuplicate")
    enum = SCHEMAS["ErrorResponse"]["properties"]["error"]["properties"]["code"]["enum"]
    assert "BUSINESS_NUMBER_DUPLICATE" in enum
    assert ErrorCode.BUSINESS_NUMBER_DUPLICATE.value == "BUSINESS_NUMBER_DUPLICATE"


def test_e04_reapply_contract():
    op = _operations()[("POST", "/v1/businesses/{business_id}/verification")]
    assert op["x-status"] == "draft"
    assert {"200", "401", "403", "404", "409", "422", "429"} == _codes(op)
    req = SCHEMAS["VerificationRequest"]
    assert set(req["required"]) == {"business_number", "representative_name"}
    assert set(req["properties"]) == {"business_number", "representative_name", "opening_date"}
    assert "registration_number" not in req["properties"]
    assert _data(op, "200")["required"] == ["verification_status"]


def test_e05_admin_list_contract():
    op = _operations()[ADMIN_OPS[0]]
    assert {"200", "401", "403"} == _codes(op)
    assert op["security"]
    schema = _resolve(op["responses"]["200"]["content"]["application/json"]["schema"])
    items = _resolve(_resolve(schema["properties"]["data"])["items"])
    assert set(items["required"]) == {
        "business_id",
        "business_name",
        "business_number",
        "representative_name",
        "applied_at",
        "attempt_count",
    }


def test_e06_approve_contract():
    op = _operations()[ADMIN_OPS[1]]
    assert "requestBody" not in op
    assert {"200", "401", "403", "404", "409"} == _codes(op)
    data = _data(op, "200")
    assert set(data["required"]) == {"verification_status", "verified_at"}
    assert data["properties"]["verification_status"]["enum"] == ["verified"]


def test_e07_reject_contract():
    op = _operations()[ADMIN_OPS[2]]
    assert {"200", "401", "403", "404", "409", "422"} == _codes(op)
    req = SCHEMAS["AdminRejectRequest"]
    assert req["required"] == ["reason"]
    assert req["properties"]["reason"]["minLength"] == 1
    ex = op["responses"]["200"]["content"]["application/json"]["example"]["data"]
    assert ex == {"verification_status": "rejected"}


def test_admin_paths_use_integer_id_and_bearer():
    for key in ADMIN_OPS:
        op = _operations()[key]
        assert op["security"] == [{"bearerAuth": []}], key
        assert op["x-status"] == "draft", key


def test_e23_consents_contract():
    op = _operations()[("POST", "/v1/me/consents")]
    assert {"200", "401", "422"} == _codes(op)
    req = SCHEMAS["ConsentRequest"]["properties"]["consents"]["items"]
    assert set(req["required"]) == {"type", "accepted"}
    example = op["requestBody"]["content"]["application/json"]["example"]
    assert example["consents"][0]["type"] == "ai_external_transfer"
    from app.api.deps import AI_CONSENT_ITEM

    assert AI_CONSENT_ITEM == "ai_external_transfer"
    item = _data(op, "200")["properties"]["consents"]["items"]
    assert set(item["required"]) == {"type", "accepted", "recorded_at"}


def _property_names(node, seen=None):
    seen = set() if seen is None else seen
    node = _resolve(node)
    if not isinstance(node, dict) or id(node) in seen:
        return set()
    seen.add(id(node))
    names = set(node.get("properties", {}))
    for child in [*node.get("properties", {}).values(), node.get("items"), *node.get("allOf", [])]:
        if child:
            names |= _property_names(child, seen)
    return names


def test_business_number_only_in_admin_response():
    for key, op in _operations().items():
        if key in ADMIN_OPS[:1]:
            continue
        for code, resp in op["responses"].items():
            body = _resolve(resp).get("content", {}).get("application/json", {}).get("schema")
            if body:
                assert "business_number" not in _property_names(body), (key, code)
