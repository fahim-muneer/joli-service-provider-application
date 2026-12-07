from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!"


def make_user(role, phone, full_name="Test User"):
    return User.objects.create_user(
        phone=phone,
        password=PASSWORD,
        full_name=full_name,
        role=role,
    )


class AdminCustomerAPITests(APITestCase):
    def setUp(self):
        self.admin = make_user(User.Role.ADMIN, "+919111111111", "Admin")
        self.customer = make_user(
            User.Role.CUSTOMER, "+919222222222", "Customer One"
        )
        self.other_customer = make_user(
            User.Role.CUSTOMER, "+919333333333", "Customer Two"
        )
        self.provider = make_user(
            User.Role.PROVIDER, "+919444444444", "Provider One"
        )

        self.client = APIClient()
        self.list_url = reverse("admin-customer-list")

    def authenticate(self, user):
        self.client.force_authenticate(user=user)

    def test_list_requires_admin(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 401)

        self.authenticate(self.customer)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 403)

        self.authenticate(self.provider)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 403)

    def test_admin_list_contains_only_customers(self):
        self.authenticate(self.admin)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        returned_ids = {
            item["id"] for item in response.data["results"]
        }
        self.assertEqual(
            returned_ids,
            {self.customer.id, self.other_customer.id},
        )

    def test_search_by_name_and_phone(self):
        self.authenticate(self.admin)

        response = self.client.get(
            self.list_url, {"search": "Customer One"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], self.customer.id
        )

        response = self.client.get(
            self.list_url, {"search": "+919333333333"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["id"], self.other_customer.id
        )

    def test_invalid_status_filter_is_rejected(self):
        self.authenticate(self.admin)

        response = self.client.get(
            self.list_url, {"status": "provider"}
        )

        self.assertEqual(response.status_code, 400)

    def test_suspend_requires_a_reason(self):
        self.authenticate(self.admin)
        url = reverse(
            "admin-customer-suspend", args=[self.customer.id]
        )

        response = self.client.post(url, {"reason": "   "}, format="json")

        self.assertEqual(response.status_code, 400)
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.is_active)
        self.assertIsNone(self.customer.suspended_at)

    def test_admin_can_suspend_customer(self):
        self.authenticate(self.admin)
        url = reverse(
            "admin-customer-suspend", args=[self.customer.id]
        )

        response = self.client.post(
            url,
            {"reason": "Repeated policy violations"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.is_active)
        self.assertIsNotNone(self.customer.suspended_at)
        self.assertEqual(
            self.customer.suspension_reason,
            "Repeated policy violations",
        )

    def test_suspended_customer_appears_in_suspended_filter(self):
        self.customer.is_active = False
        from django.utils import timezone
        self.customer.suspended_at = timezone.now()
        self.customer.suspension_reason = "Test suspension"
        self.customer.save()

        self.authenticate(self.admin)
        response = self.client.get(
            self.list_url, {"status": "suspended"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["id"] for item in response.data["results"]],
            [self.customer.id],
        )

    def test_admin_can_reinstate_suspended_customer(self):
        from django.utils import timezone

        self.customer.is_active = False
        self.customer.suspended_at = timezone.now()
        self.customer.suspension_reason = "Test suspension"
        self.customer.save()

        self.authenticate(self.admin)
        url = reverse(
            "admin-customer-reinstate", args=[self.customer.id]
        )

        response = self.client.post(
            url, {"note": "Issue resolved"}, format="json"
        )

        self.assertEqual(response.status_code, 200)
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.is_active)
        self.assertIsNone(self.customer.suspended_at)
        self.assertEqual(self.customer.suspension_reason, "")

    def test_cannot_reinstate_customer_that_was_not_suspended(self):
        self.authenticate(self.admin)
        url = reverse(
            "admin-customer-reinstate", args=[self.customer.id]
        )

        response = self.client.post(url, {}, format="json")

        self.assertEqual(response.status_code, 400)
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.is_active)

    def test_customer_endpoints_cannot_target_provider_or_admin(self):
        self.authenticate(self.admin)

        for user in (self.provider, self.admin):
            detail_url = reverse(
                "admin-customer-detail", args=[user.id]
            )
            suspend_url = reverse(
                "admin-customer-suspend", args=[user.id]
            )

            self.assertEqual(
                self.client.get(detail_url).status_code, 404
            )
            self.assertEqual(
                self.client.post(
                    suspend_url,
                    {"reason": "Should not affect this account"},
                    format="json",
                ).status_code,
                404,
            )

        self.provider.refresh_from_db()
        self.admin.refresh_from_db()
        self.assertTrue(self.provider.is_active)
        self.assertTrue(self.admin.is_active)

    def test_detail_returns_customer_information_and_booking_count(self):
        self.authenticate(self.admin)
        url = reverse(
            "admin-customer-detail", args=[self.customer.id]
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.customer.id)
        self.assertEqual(response.data["full_name"], "Customer One")
        self.assertEqual(response.data["booking_count"], 0)
        self.assertEqual(response.data["bookings"], [])
