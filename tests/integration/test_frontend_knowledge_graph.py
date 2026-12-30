from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_knowledge_graph_prototype_is_deterministic_accessible_and_safe() -> None:
    graph = (ROOT / "apps" / "web" / "lib" / "knowledge-graph.ts").read_text(encoding="utf-8")
    canvas = (ROOT / "apps" / "web" / "components" / "knowledge-graph-canvas.tsx").read_text(encoding="utf-8")
    page = (ROOT / "apps" / "web" / "app" / "page.tsx").read_text(encoding="utf-8")
    studio = (ROOT / "apps" / "web" / "components" / "unified-studio.tsx").read_text(encoding="utf-8")
    shell = page + "\n" + studio

    assert "KnowledgeGraphNode" in graph
    assert "KnowledgeGraphEdge" in graph
    assert "GraphFocusTarget" in graph
    assert "GraphFocusRequest" in graph
    assert "GraphFocusReason" in graph
    assert "mapCitationToGraphFocus" in graph
    assert "buildKnowledgeGraph" in graph
    assert "MAX_GRAPH_DOCUMENT_NODES" in graph
    assert 'document.status === "ready"' in graph
    assert "documentGraphNodeId" in graph
    assert "normalizeGraphSearchText" in graph
    assert "graphNodeMatchesSearch" in graph
    assert 'reason: "rag"' in graph
    assert "AssistantGraphState" in graph
    for state in ("listening", "transcribing", "thinking", "focusing", "answering", "speaking", "paused", "error"):
        assert f'"{state}"' in graph
    assert "MOCK_KNOWLEDGE_GRAPH" in graph
    assert 'kind: "document"' in graph
    assert 'kind: "concept"' in graph
    assert 'kind: "topic"' in graph
    assert "KnowledgeGraphCanvas" in shell
    assert "onGraphFocusChange" in shell
    assert "focusRequest={graphFocusRequest}" in shell
    assert "documents={documents}" in shell
    assert 'id="knowledge-space"' in canvas
    assert "CameraControls" in canvas
    assert "focusNode" in canvas
    assert "Run focus demo" in canvas
    assert "Reset view" in canvas
    assert "Explore nodes" in canvas
    assert "prefers-reduced-motion" in canvas
    assert "needs WebGL" in canvas
    assert "aria-label=\"Knowledge graph inspector\"" in canvas
    assert "assistantState" in canvas
    assert "setAssistantState(\"thinking\")" in canvas
    assert "setAssistantState(\"focusing\")" in canvas
    assert "!hasSelection ||" in canvas
    assert "resetNonce" in canvas
    assert "INITIAL_CAMERA_POSITION" in canvas
    assert "clearScheduledState" in canvas
    assert "interactionId" in canvas
    assert "aria-pressed" in canvas
    assert "<ul" in canvas and "<li" in canvas
    assert "assistant-state-${assistantState}" in canvas
    assert 'args={["#090612", 12, 30]}' in canvas
    assert "torusGeometry" in canvas
    assert "onPointerOver" in canvas
    assert "text-slate-400" in canvas
    assert "backdrop-filter" not in canvas
    assert "3D visualization" not in page
    assert "storage_path" not in graph + canvas
    assert "access_token" not in graph + canvas
    assert "owner_id" not in graph + canvas
    assert "document_contents" not in graph + canvas
    assert 'role="toolbar"' in canvas
    assert "Fit visible graph" in canvas
    assert "Reset graph view and filters" in canvas
    assert "knowledge-graph-search" in canvas
    assert "aria-pressed" in canvas
    assert "Showing {visibleGraph.nodes.length}" in canvas
    assert "externalAssistantState" in canvas
    assert 'frameloop="demand"' in canvas
    assert "useFrame" in canvas
    assert "invalidate" in canvas
    assert "smoothTime={0.32}" in canvas
    assert "draggingSmoothTime={0.12}" in canvas
    assert "Math.exp(-delta * 14)" in canvas
    assert 'dpr={[1, 1.5]}' in canvas


def test_typed_rag_focus_mapping_is_safe_and_resettable() -> None:
    graph = (ROOT / "apps" / "web" / "lib" / "knowledge-graph.ts").read_text(encoding="utf-8")
    chat = (ROOT / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")
    canvas = (ROOT / "apps" / "web" / "components" / "knowledge-graph-canvas.tsx").read_text(encoding="utf-8")

    assert "document_filename" in graph
    assert "length > 255" in graph
    assert "normalize(\"NFKC\")" in graph
    assert "firstGraphFocusTarget(response.answer.citations, documents)" in chat
    assert "focusTargetFromHistory(history.messages, documents)" in chat
    assert "onGraphFocusChange?.(null)" in chat
    assert "setAssistantState(\"thinking\")" in canvas
    assert "focusNode(target, focusRequest.reason)" in canvas
    assert "setResetSignal" not in canvas
    assert "focusRequest?.requestId" in canvas
    assert "access_token" not in graph + chat + canvas
    assert "owner_id" not in graph + chat + canvas
    assert "storage_path" not in graph + chat + canvas


def test_voice_and_speech_lifecycle_states_reach_the_graph_safely() -> None:
    chat = (ROOT / "apps" / "web" / "components" / "chat-workspace.tsx").read_text(encoding="utf-8")
    page = (ROOT / "apps" / "web" / "app" / "page.tsx").read_text(encoding="utf-8")
    studio = (ROOT / "apps" / "web" / "components" / "unified-studio.tsx").read_text(encoding="utf-8")
    shell = page + "\n" + studio
    output = (ROOT / "apps" / "web" / "lib" / "voice-output.ts").read_text(encoding="utf-8")

    assert "graphStateForVoiceInput" in chat
    assert "graphStateForVoiceOutput" in chat
    assert 'onAssistantStateChange?.("error")' in chat
    assert 'onAssistantStateChange?.("idle")' in chat
    assert 'status === "sending" ? "thinking" : status' in chat
    assert 'assistantState={assistantState}' in studio
    assert 'onAssistantStateChange={setAssistantState}' in studio
    assert "graphStateForVoiceInput(state)" in chat
    assert "graphStateForVoiceOutput(state)" in chat
    assert "stopVoiceOutput();" in chat
    assert 'onStateChange: (state) => {' in chat
    assert "SpeechSynthesisUtterance" in output
    assert "sessionStorage" not in output
    assert "localStorage" not in output
    assert "access_token" not in chat + page + output
    assert "owner_id" not in chat + page + output


def test_dynamic_document_graph_is_owned_ready_only_and_safe() -> None:
    graph = (ROOT / "apps" / "web" / "lib" / "knowledge-graph.ts").read_text(encoding="utf-8")
    canvas = (ROOT / "apps" / "web" / "components" / "knowledge-graph-canvas.tsx").read_text(encoding="utf-8")
    documents = (ROOT / "apps" / "web" / "components" / "document-workspace.tsx").read_text(encoding="utf-8")

    assert "buildKnowledgeGraph(documents)" in canvas
    assert "documentLibraryState" in canvas
    assert "Loading owned documents" in canvas
    assert "Document library unavailable" in canvas
    assert "No ready documents yet" in canvas
    assert "onLibraryStatusChange" in documents
    assert 'onLibraryStatusChange?.("ready")' in documents
    assert 'onLibraryStatusChange?.("unavailable")' in documents
    assert "slice(0, MAX_GRAPH_DOCUMENT_NODES)" in graph
    assert "storage_path" not in graph + canvas + documents
    assert "owner_id" not in graph + canvas + documents
    assert "document_contents" not in graph + canvas + documents


def test_graph_controls_filter_only_safe_visible_nodes() -> None:
    graph = (ROOT / "apps" / "web" / "lib" / "knowledge-graph.ts").read_text(encoding="utf-8")
    canvas = (ROOT / "apps" / "web" / "components" / "knowledge-graph-canvas.tsx").read_text(encoding="utf-8")

    assert 'replace(/[^\\w\\u00c0-\\uffff]+/g, " ")' in graph
    assert "categoryFilters.includes(node.kind)" in canvas
    assert "graphNodeMatchesSearch(node, graphSearch)" in canvas
    assert "visibleIds.has(edge.source)" in canvas
    assert "visibleIds.has(edge.target)" in canvas
    assert "setFitNonce" in canvas
    assert "visibleNodes={graph.nodes}" in canvas
    assert "reducedMotionPreferred" in canvas
    assert "document_contents" not in graph + canvas
    assert "owner_id" not in graph + canvas
    assert "storage_path" not in graph + canvas
