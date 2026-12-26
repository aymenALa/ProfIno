import { api, ApiRequestError } from "./api-client";
import type { RuntimeName } from "./runtime-client";

export type RetrievalMode = "keyword" | "vector" | "hybrid";

export type RagTurnRequest = {
  conversation_id?: string;
  query: string;
  document_ids?: string[];
  top_k?: number;
  min_score?: number;
  mode?: RetrievalMode;
  runtime?: RuntimeName;
  rag_mode?: "native" | "educational_tree";
};

export type RagCitation = {
  citation_id: string;
  document_id: string;
  chunk_id: string;
  ordinal: number;
  page_number?: number | null;
  section?: string | null;
  source_format: string;
  document_filename?: string | null;
  content_sha256: string;
  start_offset: number;
  end_offset: number;
  keyword_score?: number | null;
  vector_score?: number | null;
  final_score: number;
};

export type RagTurnResponse = {
  conversation_id: string;
  user_message_id: string;
  assistant_message_id: string;
  answer: {
    content: string;
    citations: RagCitation[];
    generation: {
      provider: string;
      model: string;
      finish_reason: string;
      usage: { prompt_tokens: number; completion_tokens: number; total_tokens: number };
    };
  };
  diagnostics: {
    request_id: string;
    retrieval_mode: RetrievalMode;
    retrieved_count: number;
    selected_context_count: number;
    omitted_context_count: number;
    empty_retrieval: boolean;
    context_truncated: boolean;
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  };
};

export async function sendRagTurn(request: RagTurnRequest): Promise<RagTurnResponse> {
  return api.post<RagTurnResponse>("/api/v1/conversations/rag-turns", request);
}

export function safeRagErrorMessage(error: unknown): string {
  if (!(error instanceof ApiRequestError)) {
    return "The request could not be completed. Please try again.";
  }

  switch (error.errorCode) {
    case "RAG_QUOTA_EXCEEDED":
      return "The usage limit has been reached. Please try again later.";
    case "RAG_CONVERSATION_OWNERSHIP_DENIED":
      return "That conversation is not available in this session.";
    case "RAG_EMBEDDING_TIMEOUT":
    case "RAG_LLM_PROVIDER_TIMEOUT":
      return "The AI service took too long to respond. Please try again.";
    case "RAG_EMBEDDING_UNAVAILABLE":
    case "RAG_RETRIEVAL_UNAVAILABLE":
    case "RAG_GENERATION_UNAVAILABLE":
      return "The AI service is temporarily unavailable. Please try again.";
    case "RAG_INVALID_REQUEST":
      return "Please enter a shorter, non-empty question.";
    case "RAG_RUNTIME_UNAVAILABLE":
      return "That runtime is not available. Select ProfIno Native and try again.";
    default:
      if (error.status === 429) return "The usage limit has been reached. Please try again later.";
      if (error.status === 401) return "Your anonymous session is no longer available. Retry session setup.";
      if (error.status === 403 || error.status === 404 || error.status === 409) {
        return "This conversation is no longer available. Start a new conversation.";
      }
      if (error.status === 503 || error.status === 504) {
        return "The AI service is temporarily unavailable. Please try again.";
      }
      return "The request could not be completed. Please try again.";
  }
}
