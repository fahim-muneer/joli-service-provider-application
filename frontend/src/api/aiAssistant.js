import { api } from "./client";

export async function listAiConversations() {
  const { data } = await api.get("/ai/conversations/");
  return data;
}

export async function createAiConversation() {
  const { data } = await api.post("/ai/conversations/");
  return data;
}

export async function getAiConversation(conversationId) {
  const { data } = await api.get(
    `/ai/conversations/${conversationId}/`,
  );
  return data;
}

export async function sendAiMessage(conversationId, content) {
  const { data } = await api.post(
    `/ai/conversations/${conversationId}/messages/`,
    { content },
  );
  return data;
}
