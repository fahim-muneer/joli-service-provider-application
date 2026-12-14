from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from apps.users.permissions import IsCustomerRole

from .models import Conversation, Message
from .serializers import (
    ConversationDetailSerializer,
    ConversationListSerializer,
    CustomerMessageCreateSerializer,
)
from .services import AssistantUnavailable, generate_assistant_reply


class AiAssistantThrottle(UserRateThrottle):
    rate = "20/hour"


class ConversationListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsCustomerRole]

    def get(self, request):
        conversations = Conversation.objects.filter(
            customer=request.user
        ).order_by("-updated_at", "-id")
        return Response(ConversationListSerializer(conversations, many=True).data)

    def post(self, request):
        conversation = Conversation.objects.create(customer=request.user)
        return Response(
            ConversationDetailSerializer(conversation).data,
            status=status.HTTP_201_CREATED,
        )


class ConversationDetailView(APIView):
    permission_classes = [IsAuthenticated, IsCustomerRole]

    def get(self, request, pk):
        conversation = get_object_or_404(
            Conversation.objects.prefetch_related("messages"),
            pk=pk,
            customer=request.user,
        )
        return Response(ConversationDetailSerializer(conversation).data)


class ConversationMessageCreateView(APIView):
    permission_classes = [IsAuthenticated, IsCustomerRole]
    throttle_classes = [AiAssistantThrottle]

    def post(self, request, pk):
        conversation = get_object_or_404(
            Conversation,
            pk=pk,
            customer=request.user,
        )

        serializer = CustomerMessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        content = serializer.validated_data["content"]

        try:
            reply = generate_assistant_reply(conversation, content)
        except AssistantUnavailable as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        # Save both sides of the exchange atomically, after the AI response succeeds.
        with transaction.atomic():
            customer_message = Message.objects.create(
                conversation=conversation,
                role=Message.Role.CUSTOMER,
                content=content,
            )
            assistant_message = Message.objects.create(
                conversation=conversation,
                role=Message.Role.ASSISTANT,
                content=reply["message"],
                metadata={
                    "service": reply["service"],
                    "location": reply["location"],
                    "scheduled_at": reply["scheduled_at"],
                    "providers": reply["providers"],
                },
            )

            if conversation.title == "New conversation":
                conversation.title = content[:120]
            conversation.updated_at = timezone.now()
            conversation.save(update_fields=["title", "updated_at"])

        return Response(
            {
                "customer_message": {
                    "id": customer_message.pk,
                    "role": customer_message.role,
                    "content": customer_message.content,
                    "created_at": customer_message.created_at,
                },
                "assistant_message": {
                    "id": assistant_message.pk,
                    "role": assistant_message.role,
                    "content": assistant_message.content,
                    "metadata": assistant_message.metadata,
                    "created_at": assistant_message.created_at,
                },
            },
            status=status.HTTP_201_CREATED,
        )
