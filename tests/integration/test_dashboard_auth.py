"""Acceptance tests for the Phase 6 admin shell and dashboard authentication.

Task 1 ships the Unfold admin login, the staff-only dashboard placeholder and
the redirects that connect them. These tests exercise the behavior through the
public URLs with the Django test client and deliberately import no application
module, so they can go red before the feature exists.
"""

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.django_db]


def _login(client, *, username: str, is_staff: bool) -> None:
    # Imported lazily so the RED run fails on the login-page assertion below
    # instead of on the auth app not being installed yet.
    from django.contrib.auth import get_user_model

    get_user_model().objects.create_user(username=username, password="pw-test", is_staff=is_staff)
    assert client.login(username=username, password="pw-test")


def test_admin_login_page_renders_unfold_site_title(client):
    response = client.get("/admin/login/")

    assert response.status_code == 200
    assert b"pg-optima" in response.content


def test_anonymous_dashboard_redirects_to_admin_login(client):
    response = client.get("/dashboard/")

    assert response.status_code == 302
    location = response["Location"]
    assert "/admin/login/" in location
    assert "next=%2Fdashboard%2F" in location or "/dashboard/" in location


def test_anonymous_admin_redirects_to_admin_login(client):
    response = client.get("/admin/")

    assert response.status_code == 302
    assert "/admin/login/" in response["Location"]


def test_staff_can_open_admin_index(client):
    # The admin shell must be up before auth tables can exist for a user.
    assert client.get("/admin/login/").status_code == 200

    _login(client, username="staff@example.com", is_staff=True)

    response = client.get("/admin/")

    assert response.status_code == 200


def test_authenticated_non_staff_cannot_open_dashboard(client):
    # The admin shell must be up before auth tables can exist for a user.
    assert client.get("/admin/login/").status_code == 200

    _login(client, username="user@example.com", is_staff=False)

    response = client.get("/dashboard/")

    # Current plan uses staff_member_required, which redirects authenticated
    # non-staff users (302). A 403 is an equally valid "not authorized" answer.
    assert response.status_code in (302, 403)
