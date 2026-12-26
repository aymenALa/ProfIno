export type KnowledgeGraphNodeKind = "document" | "concept" | "topic";

export type KnowledgeGraphNode = {
  id: string;
  kind: KnowledgeGraphNodeKind;
  label: string;
  summary: string;
  category: "source" | "concept" | "topic";
  position: [number, number, number];
  important?: boolean;
};

export type KnowledgeGraphEdge = {
  id: string;
  source: string;
  target: string;
};

export type GraphFocusTarget = {
  nodeId: string;
  reason: GraphFocusReason;
};

export type GraphFocusReason = "user" | "demo" | "rag" | "voice";

export type GraphFocusRequest = GraphFocusTarget & {
  requestId: number;
};

export type GraphCitationHint = {
  document_filename?: string | null;
  source_format?: string | null;
};

export type GraphDocumentRecord = {
  id: string;
  original_filename: string;
  content_type: string;
  status: string;
  updated_at: string;
};

export type GraphAssistantState = "idle" | "listening" | "transcribing" | "thinking" | "focusing" | "answering" | "speaking" | "paused" | "error";
export type AssistantGraphState = GraphAssistantState;

export function normalizeGraphSearchText(value: string): string {
  return value.normalize("NFKC").toLocaleLowerCase().replace(/[^\w\u00c0-\uffff]+/g, " ").replace(/_/g, " ").replace(/\s+/g, " ").trim();
}

export function graphNodeMatchesSearch(node: KnowledgeGraphNode, query: string): boolean {
  const normalizedQuery = normalizeGraphSearchText(query);
  return !normalizedQuery || normalizeGraphSearchText(node.label).includes(normalizedQuery);
}

export const MOCK_KNOWLEDGE_GRAPH: Readonly<{
  nodes: readonly KnowledgeGraphNode[];
  edges: readonly KnowledgeGraphEdge[];
}> = {
  nodes: [
    { id: "node-source-learning", kind: "document", category: "source", label: "Learning notes", summary: "A private source in the prototype library.", position: [-2.5, 0.3, 0], important: true },
    { id: "node-concept-context", kind: "concept", category: "concept", label: "Context", summary: "The surrounding ideas that make an answer useful.", position: [-0.9, 1.35, 0.15], important: true },
    { id: "node-topic-research", kind: "topic", category: "topic", label: "Research", summary: "A topic grouping related questions and sources.", position: [0.9, 0.7, -0.1], important: true },
    { id: "node-concept-retrieval", kind: "concept", category: "concept", label: "Retrieval", summary: "The bridge between a question and relevant source context.", position: [0.25, -0.85, 0.25], important: true },
    { id: "node-source-methods", kind: "document", category: "source", label: "Methods brief", summary: "A second mock source connected to the research topic.", position: [2.5, 1.45, 0.1] },
    { id: "node-topic-learning", kind: "topic", category: "topic", label: "Learning", summary: "A broader topic for continuous understanding.", position: [2.25, -0.95, -0.15] },
    { id: "node-concept-progress", kind: "concept", category: "concept", label: "Progress", summary: "A future learning signal represented as a graph concept.", position: [-1.5, -1.5, -0.2] },
  ],
  edges: [
    { id: "edge-learning-context", source: "node-source-learning", target: "node-concept-context" },
    { id: "edge-context-research", source: "node-concept-context", target: "node-topic-research" },
    { id: "edge-research-methods", source: "node-topic-research", target: "node-source-methods" },
    { id: "edge-research-retrieval", source: "node-topic-research", target: "node-concept-retrieval" },
    { id: "edge-retrieval-learning", source: "node-concept-retrieval", target: "node-topic-learning" },
    { id: "edge-learning-progress", source: "node-topic-learning", target: "node-concept-progress" },
    { id: "edge-progress-context", source: "node-concept-progress", target: "node-concept-context" },
  ],
};

export const MAX_GRAPH_DOCUMENT_NODES = 12;

function normalizeGraphFilename(value: string): string {
  return value.normalize("NFKC").toLocaleLowerCase().replace(/[_.-]+/g, " ").replace(/\s+/g, " ").trim();
}

function safeGraphFilename(value: string): string {
  return value.normalize("NFKC").replace(/[\u0000-\u001f\u007f]/g, "").replace(/\s+/g, " ").trim().slice(0, 96);
}

/** Creates an opaque, deterministic graph ID without exposing the document ID. */
export function documentGraphNodeId(documentId: string): string {
  let hash = 2166136261;
  for (let index = 0; index < documentId.length; index += 1) {
    hash ^= documentId.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return `graph-document-${(hash >>> 0).toString(16)}`;
}

export function buildKnowledgeGraph(documents: readonly GraphDocumentRecord[] = []): Readonly<{
  nodes: readonly KnowledgeGraphNode[];
  edges: readonly KnowledgeGraphEdge[];
}> {
  const coreNodes = MOCK_KNOWLEDGE_GRAPH.nodes.filter((node) => node.kind !== "document");
  const coreNodeIds = new Set(coreNodes.map((node) => node.id));
  const coreEdges = MOCK_KNOWLEDGE_GRAPH.edges.filter((edge) => coreNodeIds.has(edge.source) && coreNodeIds.has(edge.target));
  const readyDocuments = documents
    .filter((document) => document.status === "ready" && document.id && safeGraphFilename(document.original_filename))
    .slice()
    .sort((left, right) => right.updated_at.localeCompare(left.updated_at) || left.original_filename.localeCompare(right.original_filename))
    .slice(0, MAX_GRAPH_DOCUMENT_NODES);
  const documentNodes = readyDocuments.map((document, index) => ({
    id: documentGraphNodeId(document.id),
    kind: "document" as const,
    category: "source" as const,
    label: safeGraphFilename(document.original_filename),
    summary: `Ready ${document.content_type || "document"} source`,
    position: [-2.6 + (index % 4) * 1.7, 1.55 - Math.floor(index / 4) * 1.4, (index % 3 - 1) * 0.35] as [number, number, number],
  }));
  const documentEdges = documentNodes.map((node, index) => ({
    id: `edge-${node.id}`,
    source: node.id,
    target: index % 2 === 0 ? "node-concept-context" : "node-topic-research",
  }));
  return { nodes: [...coreNodes, ...documentNodes], edges: [...coreEdges, ...documentEdges] };
}

/** Maps only an already-safe filename hint to a currently owned ready document node. */
export function mapCitationToGraphFocus(citation: GraphCitationHint, documents: readonly GraphDocumentRecord[] = []): GraphFocusTarget | null {
  if (typeof citation.document_filename !== "string" || citation.document_filename.length === 0 || citation.document_filename.length > 255) return null;
  const filename = normalizeGraphFilename(citation.document_filename);
  const match = documents.find((document) => document.status === "ready" && normalizeGraphFilename(document.original_filename) === filename);
  return match ? { nodeId: documentGraphNodeId(match.id), reason: "rag" } : null;
}
