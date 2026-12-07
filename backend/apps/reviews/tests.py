from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.locations.models import Area, City, CustomerAddress
from apps.providers.factories import make_provider
from apps.services.models import Category, Service

from apps.bookings.models import Booking
from .models import Review


User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!"


def make_user(role, phone):
    return User.objects.create_user(
        phone=phone,
        password=PASSWORD,
        full_name=f"Test {role.title()}",
        role=role,
        is_phone_verified=True,
    )


class ReviewAPITests(APITestCase):
    def setUp(self):
        self.city = City.objects.create(
            name="Bengaluru",
            state="Karnataka",
        )
        self.area = Area.objects.create(
            city=self.city,
            name="Indiranagar",
            pincode="560038",
        )

        self.service = Service.objects.create(
            category=Category.objects.create(name="Plumbing"),
            name="Tap repair",
            base_price=Decimal("500.00"),
            estimated_duration_minutes=60,
        )

        self.customer = make_user(
            User.Role.CUSTOMER,
            "+919820000001",
        )
        self.other_customer = make_user(
            User.Role.CUSTOMER,
            "+919820000002",
        )
        self.admin = make_user(
            User.Role.ADMIN,
            "+919820000099",
        )

        self.provider = make_provider(
            "+919830000001",
            business_name="Anita Services",
            email="anita@example.com",
            phone_verified=True,
        )
        self.other_provider = make_provider(
            "+919830000002",
            business_name="Bala Services",
            email="bala@example.com",
            phone_verified=True,
        )

        self.address = CustomerAddress.objects.create(
            user=self.customer,
            area=self.area,
            label="Home",
            address_line="12 Test Street",
            landmark="Near the park",
            is_default=True,
        )

        self.client.force_authenticate(self.customer)

    def as_user(self, user):
        self.client = APIClient()
        self.client.force_authenticate(user)

    def create_booking(self, *, customer=None, provider=None, status=None):
        status = status or Booking.Status.COMPLETED
        now = timezone.now()

        completed_at = (
            now if status == Booking.Status.COMPLETED else None
        )
        started_at = (
            now - timedelta(hours=1)
            if status in (
                Booking.Status.IN_PROGRESS,
                Booking.Status.COMPLETED,
            )
            else None
        )

        return Booking.objects.create(
            customer=customer or self.customer,
            service=self.service,
            address=self.address,
            area=self.area,
            assigned_provider=provider or self.provider,
            scheduled_at=now - timedelta(hours=2),
            duration_minutes=60,
            ends_at=now - timedelta(hours=1),
            payment_mode=Booking.PaymentMode.CASH,
            status=status,
            service_name=self.service.name,
            pricing_type=self.service.pricing_type,
            unit_price=Decimal("500.00"),
            estimated_total=Decimal("500.00"),
            address_snapshot={"address_line": "12 Test Street"},
            started_at=started_at,
            completed_at=completed_at,
        )

    def create_review(self,*,booking=None,provider=None,visible=True,rating=5,comment="Excellent service",):
        booking = booking or self.create_booking(provider=provider)

        return Review.objects.create(
            booking=booking,
            customer=booking.customer,
            provider=provider or booking.assigned_provider,
            service=booking.service,
            rating=rating,
            comment=comment,
            is_visible=visible,
        )

    # ---------------------------------------------------------
    # Customer review tests
    # ---------------------------------------------------------

    def test_customer_can_review_completed_booking(self):
        booking = self.create_booking()

        response = self.client.post(
            reverse("review-create"),
            {
                "booking_id": booking.pk,
                "rating": 5,
                "comment": "  Excellent service!  ",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)

        review = Review.objects.get(booking=booking)

        self.assertEqual(review.customer, self.customer)
        self.assertEqual(review.provider, self.provider)
        self.assertEqual(review.service, self.service)
        self.assertEqual(review.rating, 5)
        self.assertEqual(review.comment, "Excellent service!")

    def test_customer_cannot_review_another_customers_booking(self):
        booking = self.create_booking(customer=self.other_customer)

        response = self.client.post(
            reverse("review-create"),
            {
                "booking_id": booking.pk,
                "rating": 5,
                "comment": "Good",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Review.objects.filter(booking=booking).exists())

    def test_customer_cannot_review_in_progress_booking(self):
        booking = self.create_booking(
            status=Booking.Status.IN_PROGRESS,
        )

        response = self.client.post(
            reverse("review-create"),
            {
                "booking_id": booking.pk,
                "rating": 5,
                "comment": "Good",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Review.objects.filter(booking=booking).exists())

    def test_customer_cannot_review_twice(self):
        booking = self.create_booking()
        self.create_review(booking=booking)

        response = self.client.post(
            reverse("review-create"),
            {
                "booking_id": booking.pk,
                "rating": 4,
                "comment": "Another review",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Review.objects.filter(booking=booking).count(), 1)

    def test_invalid_ratings_are_rejected(self):
        booking = self.create_booking()

        for rating in (0, 6):
            response = self.client.post(
                reverse("review-create"),
                {
                    "booking_id": booking.pk,
                    "rating": rating,
                    "comment": "Test",
                },
                format="json",
            )

            self.assertEqual(response.status_code, 400, response.data)

        self.assertFalse(Review.objects.filter(booking=booking).exists())

    def test_customer_can_check_review_eligibility(self):
        booking = self.create_booking()

        response = self.client.get(
            reverse(
                "customer-booking-review",
                args=[booking.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["review"])
        self.assertTrue(response.data["can_review"])
        self.assertIsNone(response.data["reason"])

    def test_customer_sees_existing_review_in_eligibility_response(self):
        booking = self.create_booking()
        review = self.create_review(booking=booking)

        response = self.client.get(
            reverse(
                "customer-booking-review",
                args=[booking.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["can_review"])
        self.assertEqual(response.data["reason"], "already_reviewed")
        self.assertEqual(response.data["review"]["id"], review.pk)

    def test_customer_cannot_check_another_customers_booking(self):
        booking = self.create_booking(customer=self.other_customer)

        response = self.client.get(
            reverse(
                "customer-booking-review",
                args=[booking.pk],
            )
        )

        self.assertEqual(response.status_code, 404)

    # ---------------------------------------------------------
    # Provider review tests
    # ---------------------------------------------------------

    def test_provider_sees_only_own_visible_reviews(self):
        own_visible = self.create_review()
        self.create_review(visible=False)

        other_booking = self.create_booking(provider=self.other_provider)
        self.create_review(
            booking=other_booking,
            provider=self.other_provider,
        )

        self.as_user(self.provider.user)

        response = self.client.get(reverse("provider-review-list"))

        self.assertEqual(response.status_code, 200, response.data)

        results = response.data.get("results", response.data)
        returned_ids = [item["id"] for item in results]

        self.assertEqual(returned_ids, [own_visible.pk])

    def test_customer_cannot_access_provider_review_list(self):
        response = self.client.get(reverse("provider-review-list"))

        self.assertEqual(response.status_code, 403)

    # ---------------------------------------------------------
    # Admin review tests
    # ---------------------------------------------------------

    def test_admin_can_list_reviews(self):
        review = self.create_review()

        self.as_user(self.admin)

        response = self.client.get(reverse("admin-review-list"))

        self.assertEqual(response.status_code, 200, response.data)

        results = response.data.get("results", response.data)
        returned_ids = [item["id"] for item in results]

        self.assertIn(review.pk, returned_ids)

    def test_admin_can_hide_review(self):
        review = self.create_review()

        self.as_user(self.admin)

        response = self.client.post(
            reverse("admin-review-moderate", args=[review.pk]),
            {
                "is_visible": False,
                "moderation_note": "Contains inappropriate content.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)

        review.refresh_from_db()

        self.assertFalse(review.is_visible)
        self.assertEqual(review.moderated_by, self.admin)
        self.assertIsNotNone(review.moderated_at)
        self.assertEqual(
            review.moderation_note,
            "Contains inappropriate content.",
        )

    def test_admin_can_restore_hidden_review(self):
        review = self.create_review(visible=False)

        self.as_user(self.admin)

        response = self.client.post(
            reverse("admin-review-moderate", args=[review.pk]),
            {
                "is_visible": True,
                "moderation_note": "Reviewed and restored.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)

        review.refresh_from_db()
        self.assertTrue(review.is_visible)

    def test_provider_cannot_access_admin_review_list(self):
        self.as_user(self.provider.user)

        response = self.client.get(reverse("admin-review-list"))

        self.assertEqual(response.status_code, 403)

    def test_customer_cannot_moderate_reviews(self):
        review = self.create_review()

        response = self.client.post(
            reverse("admin-review-moderate", args=[review.pk]),
            {
                "is_visible": False,
                "moderation_note": "Attempted moderation",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        review.refresh_from_db()
        self.assertTrue(review.is_visible)

    # ---------------------------------------------------------
    # Authentication tests
    # ---------------------------------------------------------

    def test_unauthenticated_user_cannot_submit_review(self):
        booking = self.create_booking()
        self.client.force_authenticate(user=None)

        response = self.client.post(
            reverse("review-create"),
            {
                "booking_id": booking.pk,
                "rating": 5,
                "comment": "Good",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 401)


    # ---------------------------------------------------------
    # Public service review tests
    # ---------------------------------------------------------

    def test_anonymous_visitor_can_read_visible_reviews(self):
        review = self.create_review(rating=5)

        self.client.force_authenticate(user=None)

        response = self.client.get(
            reverse(
                "public-service-review-list",
                args=[self.service.pk],
            )
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["total_reviews"], 1)
        self.assertEqual(response.data["average_rating"], 5.0)
        self.assertEqual(response.data["results"][0]["id"], review.pk)
        self.assertEqual(
            response.data["results"][0]["customer_name"],
            self.customer.full_name.split()[0],
        )

    def test_hidden_reviews_never_appear_publicly(self):
        visible_review = self.create_review(
            rating=5,
            visible=True,
        )
        hidden_review = self.create_review(
            rating=1,
            visible=False,
        )

        self.client.force_authenticate(user=None)

        response = self.client.get(
            reverse(
                "public-service-review-list",
                args=[self.service.pk],
            )
        )

        self.assertEqual(response.status_code, 200, response.data)

        returned_ids = [
            item["id"]
            for item in response.data["results"]
        ]

        self.assertIn(visible_review.pk, returned_ids)
        self.assertNotIn(hidden_review.pk, returned_ids)

        self.assertEqual(response.data["total_reviews"], 1)
        self.assertEqual(response.data["average_rating"], 5.0)

    def test_rating_distribution_uses_visible_reviews_only(self):
        self.create_review(rating=5)
        self.create_review(rating=5)
        self.create_review(rating=4)
        self.create_review(rating=1, visible=False)

        self.client.force_authenticate(user=None)

        response = self.client.get(
            reverse(
                "public-service-review-list",
                args=[self.service.pk],
            )
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(response.data["total_reviews"], 3)
        self.assertEqual(response.data["average_rating"], 4.7)

        self.assertEqual(
            response.data["rating_distribution"],
            {
                "5": 2,
                "4": 1,
                "3": 0,
                "2": 0,
                "1": 0,
            },
        )

    def test_public_reviews_support_pagination(self):
        for _ in range(3):
            self.create_review()

        self.client.force_authenticate(user=None)

        response = self.client.get(
            reverse(
                "public-service-review-list",
                args=[self.service.pk],
            ),
            {"page": 1, "page_size": 2},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertIsNotNone(response.data["next"])
        self.assertIsNone(response.data["previous"])

    def test_public_reviews_return_404_for_unknown_service(self):
        self.client.force_authenticate(user=None)

        response = self.client.get(
            reverse(
                "public-service-review-list",
                args=[999999],
            )
        )

        self.assertEqual(response.status_code, 404)
