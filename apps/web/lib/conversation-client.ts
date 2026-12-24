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

export type ConversationListItem = {
  id: string;
  title: string;
  status: "active" | "archived";
  created_at: string;
  updated_at: string;
  expires_at: string | null;
};

export type ConversationListResponse = {
  conversations: ConversationListItem[];
  limit: number;
  request_id: string;
};

export async function listConversations(limit = 20): Promise<ConversationListResponse> {
  return api.get<ConversationListResponse>(`/api/v1/conversations?limit=${limit}`);
}

export function normalizeConversationSearchText(value: string): string {
  return value
    .normalize("NFKC")
    .toLocaleLowerCase()
    .replace(/[!"#$%&'()*+,./:;<=>?@[\\\]^_`{|}~，。！？；：、（）［］【】《》“”‘’…–—-]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function conversationMatchesSearch(conversation: ConversationListItem, query: string): boolean {
  const normalizedQuery = normalizeConversationSearchText(query);
  return !normalizedQuery || normalizeConversationSearchText(conversation.title).includes(normalizedQuery);
}

export async function getConversation(conversationId: string): Promise<ConversationHistory> {
  return api.get<ConversationHistory>(`/api/v1/conversations/${encodeURIComponent(conversationId)}`);
}

export async function deleteConversation(conversationId: string): Promise<{ status: "deleted"; conversation_id: string; request_id: string }> {
  return api.delete<{ status: "deleted"; conversation_id: string; request_id: string }>(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}`,
  );
}

export async function renameConversation(conversationId: string, title: string): Promise<ConversationHistory["conversation"]> {
  return apiRequestConversationMetadata(`/api/v1/conversations/${encodeURIComponent(conversationId)}`, title);
}

async function apiRequestConversationMetadata(path: string, title: string): Promise<ConversationHistory["conversation"]> {
  return api.patch<ConversationHistory["conversation"]>(path, { title });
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

export function safeConversationDeleteErrorMessage(error: unknown): string {
  if (isUnavailableConversationError(error)) {
    return "That conversation is no longer available and was removed from history.";
  }
  return "The conversation could not be deleted. Please try again.";
}

export function safeConversationRenameErrorMessage(error: unknown): string {
  if (error instanceof ApiRequestError && error.errorCode === "CONVERSATION_TITLE_INVALID") {
    return "Use a non-empty title of 80 characters or fewer.";
  }
  if (isUnavailableConversationError(error)) {
    return "That conversation is no longer available.";
  }
  return "The conversation could not be renamed. Please try again.";
}
