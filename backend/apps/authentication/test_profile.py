from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

User = get_user_model()
PW = "Str0ng-Passw0rd!"


def make_user(role, phone, **extra):
    return User.objects.create_user(
        phone=phone,
        password=PW,
        full_name="Original Name",
        role=role,
        **extra,
    )


class ProfileUpdateTests(APITestCase):
    def setUp(self):
        self.url = reverse("profile")
        self.customer = make_user(
            User.Role.CUSTOMER,
            "+919300000001",
            email="customer@example.com",
        )
        self.provider = make_user(
            User.Role.PROVIDER,
            "+919300000002",
            email="prov@example.com",
        )
        self.client.force_authenticate(self.customer)

    def test_requires_login(self):
        client = APIClient()
        response = client.patch(
            self.url,
            {"full_name": "X"},
            format="json",
        )
        self.assertEqual(response.status_code, 401)

    def test_change_full_name(self):
        response = self.client.patch(
            self.url,
            {"full_name": "  New Name "},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["full_name"], "New Name")

        self.customer.refresh_from_db()
        self.assertEqual(self.customer.full_name, "New Name")
        self.assertEqual(self.customer.email, "customer@example.com")

    def test_partial_update_leaves_email_unchanged(self):
        response = self.client.patch(
            self.url,
            {"full_name": "Only Name"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["full_name"], "Only Name")
        self.assertEqual(response.data["email"], "customer@example.com")

    def test_email_cannot_be_changed_through_profile_endpoint(self):
        response = self.client.patch(
            self.url,
            {"email": "new@example.com"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.customer.refresh_from_db()
        self.assertEqual(self.customer.email, "customer@example.com")

    def test_email_cannot_be_removed_through_profile_endpoint(self):
        response = self.client.patch(
            self.url,
            {"email": ""},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.customer.refresh_from_db()
        self.assertEqual(self.customer.email, "customer@example.com")

    def test_phone_and_role_cannot_be_changed_through_profile_endpoint(self):
        response = self.client.patch(
            self.url,
            {
                "full_name": "Changed Name",
                "phone": "+919999999999",
                "role": "admin",
                "is_staff": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.customer.refresh_from_db()
        self.assertEqual(self.customer.phone, "+919300000001")
        self.assertEqual(self.customer.role, User.Role.CUSTOMER)
        self.assertFalse(self.customer.is_staff)
        self.assertEqual(self.customer.full_name, "Original Name")

    def test_invalid_input(self):
        invalid_payloads = (
            {},
            {"full_name": ""},
            {"full_name": "x" * 151},
        )

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.patch(
                    self.url,
                    payload,
                    format="json",
                )
                self.assertEqual(response.status_code, 400)

    def test_get_still_works(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["full_name"], "Original Name")
        self.assertEqual(response.data["email"], "customer@example.com")

    def test_provider_email_cannot_be_changed_through_profile_endpoint(self):
        self.client.force_authenticate(self.provider)

        response = self.client.patch(
            self.url,
            {"email": "another@example.com"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.provider.refresh_from_db()
        self.assertEqual(self.provider.email, "prov@example.com")
