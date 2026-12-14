from django.urls import path

from .views import (
    ConversationDetailView,
    ConversationListCreateView,
    ConversationMessageCreateView,
)

urlpatterns = [
    path("conversations/", ConversationListCreateView.as_view(), name="ai-conversation-list"),
    path(
        "conversations/<int:pk>/",
        ConversationDetailView.as_view(),
        name="ai-conversation-detail",
    ),
    path(
        "conversations/<int:pk>/messages/",
        ConversationMessageCreateView.as_view(),
        name="ai-conversation-messages",
    ),
]
