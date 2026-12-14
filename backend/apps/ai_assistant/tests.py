from datetime import time, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.locations.models import Area, City
from apps.providers.factories import cover, make_provider, offer
from apps.providers.models import ProviderAvailability
from apps.services.models import Category, Service

from .models import Conversation, Message
from .services import AssistantUnavailable, generate_assistant_reply

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!"


def make_user(role, phone):
    return User.objects.create_user(
        phone=phone,
        password=PASSWORD,
        full_name=f"Test {role}",
        role=role,
    )


class AiConversationApiTests(APITestCase):
    def setUp(self):
        self.customer = make_user(User.Role.CUSTOMER, "+919811000001")
        self.other_customer = make_user(User.Role.CUSTOMER, "+919811000002")
        self.provider = make_user(User.Role.PROVIDER, "+919811000003")
        self.admin = make_user(User.Role.ADMIN, "+919811000004")

        self.conversation = Conversation.objects.create(
            customer=self.customer,
            title="My plumbing request",
        )
        self.other_conversation = Conversation.objects.create(
            customer=self.other_customer,
            title="Private conversation",
        )

        self.list_url = reverse("ai-conversation-list")
        self.detail_url = reverse(
            "ai-conversation-detail", args=[self.conversation.pk]
        )
        self.messages_url = reverse(
            "ai-conversation-messages", args=[self.conversation.pk]
        )

    def test_anonymous_user_cannot_access_conversations(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 401)

    def test_customer_can_list_only_their_own_conversations(self):
        self.client.force_authenticate(self.customer)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.data], [self.conversation.pk])
        self.assertNotIn(self.other_conversation.pk, [item["id"] for item in response.data])

    def test_customer_can_create_conversation(self):
        self.client.force_authenticate(self.customer)

        response = self.client.post(self.list_url, {}, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["title"], "New conversation")
        self.assertTrue(
            Conversation.objects.filter(
                pk=response.data["id"], customer=self.customer
            ).exists()
        )

    def test_customer_can_read_their_own_conversation(self):
        self.client.force_authenticate(self.customer)

        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.conversation.pk)

    def test_customer_cannot_read_another_customers_conversation(self):
        self.client.force_authenticate(self.customer)

        response = self.client.get(
            reverse("ai-conversation-detail", args=[self.other_conversation.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_customer_cannot_send_message_to_another_customers_conversation(self):
        self.client.force_authenticate(self.customer)
        url = reverse(
            "ai-conversation-messages", args=[self.other_conversation.pk]
        )

        with patch("apps.ai_assistant.views.generate_assistant_reply") as generate:
            response = self.client.post(
                url, {"content": "Hello"}, format="json"
            )

        self.assertEqual(response.status_code, 404)
        generate.assert_not_called()

    def test_provider_and_admin_cannot_use_customer_assistant(self):
        for user in (self.provider, self.admin):
            with self.subTest(role=user.role):
                self.client.force_authenticate(user)
                response = self.client.get(self.list_url)
                self.assertEqual(response.status_code, 403)

    def test_message_is_validated_before_calling_ai(self):
        self.client.force_authenticate(self.customer)

        with patch("apps.ai_assistant.views.generate_assistant_reply") as generate:
            blank_response = self.client.post(
                self.messages_url, {"content": "   "}, format="json"
            )
            long_response = self.client.post(
                self.messages_url,
                {"content": "x" * 4001},
                format="json",
            )

        self.assertEqual(blank_response.status_code, 400)
        self.assertEqual(long_response.status_code, 400)
        generate.assert_not_called()

    def test_successful_message_saves_customer_and_assistant_atomically(self):
        self.conversation.title = "New conversation"
        self.conversation.save(update_fields=["title"])
        self.client.force_authenticate(self.customer)
        reply = {
            "message": "I can help with tap repair.",
            "service": {"id": 7, "name": "Tap repair"},
            "location": None,
            "scheduled_at": None,
            "providers": [],
        }

        with patch(
            "apps.ai_assistant.views.generate_assistant_reply",
            return_value=reply,
        ):
            response = self.client.post(
                self.messages_url,
                {"content": "I need a tap repaired"},
                format="json",
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            list(
                self.conversation.messages.values_list("role", "content")
            ),
            [
                (Message.Role.CUSTOMER, "I need a tap repaired"),
                (Message.Role.ASSISTANT, "I can help with tap repair."),
            ],
        )
        self.conversation.refresh_from_db()
        self.assertEqual(self.conversation.title, "I need a tap repaired")
        self.assertEqual(
            response.data["assistant_message"]["metadata"]["service"]["name"],
            "Tap repair",
        )

    def test_ai_unavailable_does_not_save_a_partial_exchange(self):
        self.client.force_authenticate(self.customer)

        with patch(
            "apps.ai_assistant.views.generate_assistant_reply",
            side_effect=AssistantUnavailable("Temporarily unavailable"),
        ):
            response = self.client.post(
                self.messages_url,
                {"content": "I need plumbing"},
                format="json",
            )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.conversation.messages.count(), 0)


class AiAssistantServiceTests(APITestCase):
    def setUp(self):
        self.city = City.objects.create(name="Bengaluru", state="Karnataka")
        self.area = Area.objects.create(
            city=self.city,
            name="Indiranagar",
            pincode="560038",
        )
        self.category = Category.objects.create(name="Plumbing")
        self.service = Service.objects.create(
            category=self.category,
            name="Tap repair",
            description="Repair leaking or damaged taps.",
            base_price=Decimal("300.00"),
        )
        self.conversation = Conversation.objects.create(
            customer=make_user(User.Role.CUSTOMER, "+919822000001")
        )

        self.provider = make_provider(
            "+919822000002",
            business_name="Approved Plumbing Services",
        )
        offer(self.provider, self.service, price=Decimal("350.00"))
        cover(self.provider, self.area)

    @patch("apps.ai_assistant.services._call_openai")
    def test_uses_real_catalogue_and_provider_selector(self, call_ai):
        scheduled_at = timezone.localtime(
            timezone.now() + timedelta(days=2)
        ).replace(hour=10, minute=0, second=0, microsecond=0)

        ProviderAvailability.objects.create(
            provider=self.provider,
            available_date=scheduled_at.date(),
            start_time=time(9, 0),
            end_time=time(18, 0),
            is_available=True,
        )

        call_ai.return_value = {
            "message": "I found the tap repair service.",
            "service_id": self.service.pk,
            "city_name": "Bengaluru",
            "area_name": "Indiranagar",
            "scheduled_at": scheduled_at.isoformat(),
        }

        result = generate_assistant_reply(
            self.conversation,
            "I need a tap repaired in Indiranagar, Bengaluru, "
            "the day after tomorrow at 10 AM.",
        )

        self.assertEqual(result["service"]["id"], self.service.pk)
        self.assertEqual(result["location"]["area_id"], self.area.pk)
        self.assertIsNotNone(result["scheduled_at"])
        self.assertEqual(len(result["providers"]), 1)
        self.assertEqual(
            result["providers"][0]["display_name"],
            "Approved Plumbing Services",
        )
        self.assertEqual(result["providers"][0]["price"], "350.00")

    @patch("apps.ai_assistant.services._call_openai")
    def test_does_not_return_providers_without_scheduled_time(self, call_ai):
        call_ai.return_value = {
            "message": "I found the tap repair service.",
            "service_id": self.service.pk,
            "city_name": "Bengaluru",
            "area_name": "Indiranagar",
            "scheduled_at": None,
        }

        result = generate_assistant_reply(
            self.conversation,
            "I need a tap repaired in Indiranagar, Bengaluru.",
        )

        self.assertEqual(result["service"]["id"], self.service.pk)
        self.assertEqual(result["location"]["area_id"], self.area.pk)
        self.assertIsNone(result["scheduled_at"])
        self.assertEqual(result["providers"], [])

    @patch("apps.ai_assistant.services._call_openai")
    def test_unknown_or_inactive_service_is_not_returned(self, call_ai):
        self.service.is_active = False
        self.service.save(update_fields=["is_active"])

        # Keep another active catalogue entry so the AI call is reached.
        Service.objects.create(
            category=self.category,
            name="Pipe repair",
            base_price=Decimal("450.00"),
        )

        call_ai.return_value = {
            "message": "I found a service.",
            "service_id": self.service.pk,
            "city_name": "Bengaluru",
            "area_name": "Indiranagar",
            "scheduled_at": None,
        }

        result = generate_assistant_reply(
            self.conversation,
            "I need a tap repaired.",
        )

        self.assertIsNone(result["service"])
        self.assertEqual(result["providers"], [])
        self.assertIn("couldn't match", result["message"])

    @patch("apps.ai_assistant.services._call_openai")
    def test_unmatched_location_does_not_return_providers(self, call_ai):
        call_ai.return_value = {
            "message": "I found the tap repair service.",
            "service_id": self.service.pk,
            "city_name": "Unknown City",
            "area_name": "Unknown Area",
            "scheduled_at": None,
        }

        result = generate_assistant_reply(
            self.conversation,
            "I need a tap repaired in an unknown location.",
        )

        self.assertEqual(result["service"]["id"], self.service.pk)
        self.assertIsNone(result["location"])
        self.assertEqual(result["providers"], [])

    def test_empty_message_is_rejected(self):
        with self.assertRaises(AssistantUnavailable):
            generate_assistant_reply(self.conversation, "  ")

    def test_oversized_message_is_rejected(self):
        with self.assertRaises(AssistantUnavailable):
            generate_assistant_reply(self.conversation, "x" * 4001)
