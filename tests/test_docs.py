import re

DOC_ROUTES = {"/", "/docs", "/openapi.json", "/static/<path:filename>"}


def openapi_path(rule: str) -> str:
    "Flask `/x/<uuid:vessel_id>` → OpenAPI `/x/{vessel_id}`."
    return re.sub(r"<(?:[a-z]+:)?([a-z_]+)>", r"{\1}", rule)


def test_spec_lists_every_route_and_method(app, client):
    spec = client.get("/openapi.json").json

    for rule in app.url_map.iter_rules():
        if rule.rule in DOC_ROUTES:
            continue
        path = openapi_path(rule.rule)
        assert path in spec["paths"], path
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            assert method.lower() in spec["paths"][path], f"{method} {path}"


def test_every_schema_reference_resolves(client):
    spec = client.get("/openapi.json")
    names = set(spec.json["components"]["schemas"])

    references = re.findall(r'"#/components/schemas/([^"]+)"', spec.get_data(as_text=True))

    assert references
    assert set(references) <= names


def test_new_vessel_schema_has_no_vessel_id(client):
    schemas = client.get("/openapi.json").json["components"]["schemas"]

    assert "vessel_id" not in schemas["NewVessel"]["properties"]
    assert "vessel_id" not in schemas["NewVessel"]["required"]


def test_docs_page_and_index(client):
    assert "swagger-ui" in client.get("/docs").get_data(as_text=True)
    assert client.get("/").headers["Location"] == "/docs"
