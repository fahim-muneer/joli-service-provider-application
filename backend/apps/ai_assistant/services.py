import json
from datetime import datetime

from django.conf import settings
from django.utils import timezone
from openai import OpenAI, OpenAIError
from rest_framework import serializers

from apps.locations.models import Area, City
from apps.providers import selectors as provider_selectors
from apps.providers.serializers import PublicProviderOfferSerializer
from apps.services import selectors as service_selectors
from apps.services.models import Service

from .models import Message


MAX_HISTORY_MESSAGES = 20
MAX_CATALOGUE_SERVICES = 150
MAX_PROVIDER_RESULTS = 10
MAX_MESSAGE_LENGTH = 4000


class AssistantUnavailable(Exception):
    """The assistant could not safely complete this request."""


OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "message": {"type": "string"},
        "service_id": {"type": ["integer", "null"]},
        "city_name": {"type": ["string", "null"]},
        "area_name": {"type": ["string", "null"]},
        "scheduled_at": {"type": ["string", "null"]},
    },
    "required": [
        "message",
        "service_id",
        "city_name",
        "area_name",
        "scheduled_at",
    ],
    "additionalProperties": False,
}


def _catalogue_context():
    services = (
        service_selectors.service_queryset()
        .select_related("category")
        .order_by("category__display_order", "name", "id")[
            :MAX_CATALOGUE_SERVICES
        ]
    )

    return [
        {
            "id": service.pk,
            "name": service.name,
            "category": service.category.name,
            "description": service.description[:300],
        }
        for service in services
    ]


def _conversation_history(conversation):
    messages = list(
        conversation.messages.order_by("-created_at", "-id")[
            :MAX_HISTORY_MESSAGES
        ]
    )
    messages.reverse()

    return [
        {
            "role": "assistant" if item.role == Message.Role.ASSISTANT else "user",
            "content": item.content,
        }
        for item in messages
    ]


def _call_openai(conversation, customer_message, catalogue):
    if not settings.OPENAI_API_KEY:
        raise AssistantUnavailable("The AI assistant is not configured yet.")

    instructions = (
        "You are Joli's customer service and booking assistant. "
        "Help customers identify services available in the supplied catalogue. "
        "Use only the supplied catalogue IDs. Never invent a service, provider, "
        "price, location, availability, booking, or payment status. "
        "If the service is unclear, ask a concise clarification question. "
        "If the city or area is missing, ask the customer for it. "
        "If the requested date or time is missing, ask for it before claiming "
        "that a provider is available. "
        "Return service_id only when one catalogue service is a clear match; "
        "otherwise return null. Return city_name and area_name only when the "
        "customer has supplied them. Return scheduled_at as an ISO-8601 date-time "
        "only when the customer supplied an unambiguous date and time. "
        "Do not ask for passwords, OTPs, payment-card details, or bank details. "
        "Never claim that a booking or payment has been completed. "
        "Keep the response helpful, concise, and easy to understand."
    )

    history = _conversation_history(conversation)
    history.append({"role": "user", "content": customer_message})

    try:
        client = OpenAI(
            api_key=settings.OPENAI_API_KEY,
            base_url=settings.OPENAI_BASE_URL,
            timeout=settings.OPENAI_TIMEOUT_SECONDS,
            max_retries=1,
        )
        response = client.responses.create(
            model=settings.OPENAI_MODEL,
            instructions=instructions,
            input=[
                {
                    "role": "user",
                    "content": (
                        "Active Joli service catalogue (the IDs are authoritative):\n"
                        + json.dumps(catalogue, ensure_ascii=False)
                    ),
                },
                *history,
            ],
            max_output_tokens=settings.OPENAI_MAX_OUTPUT_TOKENS,
            text={
                "format": {
                    "type": "json_schema",
                    "name": "joli_booking_assistant",
                    "strict": True,
                    "schema": OUTPUT_SCHEMA,
                }
            },
        )
    except OpenAIError as exc:
        # Keep provider/API details out of the response returned to customers.
        raise AssistantUnavailable("The AI assistant is temporarily unavailable.") from exc

    output_text = getattr(response, "output_text", None)
    if not output_text:
        raise AssistantUnavailable("The assistant could not produce a response.")

    try:
        result = json.loads(output_text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise AssistantUnavailable("The assistant returned an invalid response.") from exc

    if not isinstance(result, dict) or not isinstance(result.get("message"), str):
        raise AssistantUnavailable("The assistant returned an invalid response.")

    return result


def _resolve_service(service_id, allowed_ids):
    if (
        not isinstance(service_id, int)
        or isinstance(service_id, bool)
        or service_id not in allowed_ids
    ):
        return None

    return (
        service_selectors.service_queryset()
        .select_related("category")
        .filter(pk=service_id)
        .first()
    )


def _resolve_city(city_name):
    if not isinstance(city_name, str) or not city_name.strip():
        return None

    matches = City.objects.filter(
        is_active=True, name__iexact=city_name.strip()
    )
    # A city name alone must not silently select the wrong state.
    if matches.count() != 1:
        return None
    return matches.first()


def _resolve_area(area_name, city):
    if not city or not isinstance(area_name, str) or not area_name.strip():
        return None

    matches = Area.objects.filter(
        city=city, is_active=True, name__iexact=area_name.strip()
    )
    if matches.count() != 1:
        return None
    return matches.first()


def _resolve_scheduled_at(value):
    if not isinstance(value, str) or not value.strip():
        return None

    try:
        parsed = serializers.DateTimeField().run_validation(value)
    except serializers.ValidationError:
        return None

    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.get_current_timezone())

    if parsed <= timezone.now():
        return None

    return parsed


def _provider_results(service, city, area, scheduled_at):
    # Coverage alone is not proof of availability. Require a validated
    # future appointment time before asking the provider selector for offers.
    if not service or not city or not scheduled_at:
        return []

    offers = provider_selectors.offers_for_service(
        service.pk,
        city_id=city.pk,
        area_id=area.pk if area else None,
        available_at=scheduled_at,
    )

    # PublicProviderOfferSerializer deliberately excludes provider contact details.
    return PublicProviderOfferSerializer(offers[:MAX_PROVIDER_RESULTS], many=True).data


def generate_assistant_reply(conversation, customer_message):
    """Generate a reply and attach only database-verified service/location data."""
    if not isinstance(customer_message, str) or not customer_message.strip():
        raise AssistantUnavailable("Please enter a message.")
    if len(customer_message) > MAX_MESSAGE_LENGTH:
        raise AssistantUnavailable(
            f"Please keep your message under {MAX_MESSAGE_LENGTH} characters."
        )

    catalogue = _catalogue_context()
    if not catalogue:
        return {
            "message": (
                "Joli's service catalogue is being updated. Please try again later."
            ),
            "service": None,
            "location": None,
            "scheduled_at": None,
            "providers": [],
        }

    ai_result = _call_openai(conversation, customer_message.strip(), catalogue)

    allowed_service_ids = {item["id"] for item in catalogue}
    service = _resolve_service(ai_result.get("service_id"), allowed_service_ids)
    city = _resolve_city(ai_result.get("city_name"))
    area = _resolve_area(ai_result.get("area_name"), city)
    scheduled_at = _resolve_scheduled_at(ai_result.get("scheduled_at"))

    # If the model selected an unknown/inactive service, discard that selection.
    if ai_result.get("service_id") is not None and service is None:
        ai_result["message"] = (
            "I couldn't match that service to Joli's current catalogue. "
            "Could you describe what you need?"
        )

    # Do not search city-wide if the customer supplied an area that Joli cannot match.
    requested_area = ai_result.get("area_name")
    area_is_unresolved = bool(requested_area and city and area is None)

    providers = []
    if service and city and scheduled_at and not area_is_unresolved:
        providers = _provider_results(service, city, area, scheduled_at)

    service_data = None
    if service:
        service_data = {
            "id": service.pk,
            "name": service.name,
            "category": service.category.name,
            "base_price": str(service.base_price),
            "pricing_type": service.pricing_type,
            "estimated_duration_minutes": service.estimated_duration_minutes,
        }

    location_data = None
    if city:
        location_data = {
            "city_id": city.pk,
            "city": city.name,
            "state": city.state,
            "area_id": area.pk if area else None,
            "area": area.name if area else None,
        }

    # A date/time is not considered confirmed unless it parsed and is in the future.
    return {
        "message": ai_result["message"].strip(),
        "service": service_data,
        "location": location_data,
        "scheduled_at": scheduled_at.isoformat() if scheduled_at else None,
        "providers": providers,
    }
