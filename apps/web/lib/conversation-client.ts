import { api, ApiRequestError } from "./api-client";

export type ConversationMessage = {
  id: string;
  conversation_id: string;
  role: "system" | "user" | "assistant" | "tool";
  content: string;
  status: "pending" | "completed" | "failed";
  created_at: string;
  metadata: Record<string, unknown>;
};

export type ConversationHistory = {
  conversation: {
    id: string;
    title: string | null;
    status: "active" | "archived";
    created_at: string;
    updated_at: string;
    expires_at: string | null;
    metadata: Record<string, unknown>;
  };
  messages: ConversationMessage[];
  request_id: string;
};

export async function getConversation(conversationId: string): Promise<ConversationHistory> {
  return api.get<ConversationHistory>(`/api/v1/conversations/${encodeURIComponent(conversationId)}`);
}

export function isUnavailableConversationError(error: unknown): boolean {
  return error instanceof ApiRequestError && (error.status === 401 || error.status === 403 || error.status === 404);
}

export function safeConversationErrorMessage(error: unknown): string {
  if (isUnavailableConversationError(error)) {
    return "This conversation is no longer available. Start a new conversation.";
  }
  return "Conversation history could not be loaded. Please try again.";
}
