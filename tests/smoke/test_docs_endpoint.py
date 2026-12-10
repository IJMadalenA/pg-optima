"""Contract tests for the django-ninja docs viewer and OpenAPI schema."""

from django.test import Client, override_settings


def test_docs_endpoint_returns_200() -> None:
    client = Client(raise_request_exception=False)

    response = client.get("/api/v1/docs")

    assert response.status_code == 200, (
        f"GET /api/v1/docs returned {response.status_code}: "
        + response.content.decode(errors="replace")[-1000:]
    )
    assert b"cdn.jsdelivr.net" not in response.content, (
        "docs page fell back to the CDN swagger UI; "
        "the installed-apps template variant was expected"
    )
    assert b"ninja/swagger-ui-init.js" in response.content


def test_openapi_schema_returns_200_with_openapi_key() -> None:
    client = Client()

    response = client.get("/api/v1/openapi.json")

    assert response.status_code == 200
    assert "openapi" in response.json()


@override_settings(DEBUG=True)
def test_swagger_ui_assets_are_served_locally() -> None:
    client = Client()

    css = client.get("/static/ninja/swagger-ui.css")

    assert css.status_code == 200, (
        f"GET /static/ninja/swagger-ui.css returned {css.status_code}; "
        "the docs page needs a local static route to the installed app's assets"
    )
    assert "text/css" in css.headers["Content-Type"]

    for path in ("/static/ninja/swagger-ui-bundle.js", "/static/ninja/swagger-ui-init.js"):
        response = client.get(path)
        assert response.status_code == 200, (
            f"GET {path} returned {response.status_code}; "
            "the swagger UI bundle must be served locally, not from a CDN"
        )

    docs = client.get("/api/v1/docs")

    assert b"/static/ninja/swagger-ui.css" in docs.content, (
        "docs page references a relative asset path; "
        "STATIC_URL must be applied so the viewer loads from /static/"
    )
    assert b"/static/ninja/swagger-ui-bundle.js" in docs.content, (
        "docs page references a relative JS bundle path; "
        "STATIC_URL must be applied so the viewer loads from /static/"
    )
