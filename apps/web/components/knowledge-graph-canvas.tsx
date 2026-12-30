"use client";

import { CameraControls, Line, Text } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Component, type ComponentRef, type ErrorInfo, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { buildKnowledgeGraph, graphNodeMatchesSearch, type KnowledgeGraphEdge, type KnowledgeGraphNode, type KnowledgeGraphNodeKind, type GraphDocumentRecord, type GraphFocusRequest, type GraphFocusTarget, type AssistantGraphState } from "../lib/knowledge-graph";

const CATEGORY_COLORS = {
  source: "#67e8f9",
  concept: "#c4b5fd",
  topic: "#a855f7",
} as const;

type KnowledgeGraphCanvasProps = {
  documents: readonly GraphDocumentRecord[];
  documentLibraryState?: "loading" | "ready" | "unavailable";
  onFocusTarget?: (target: GraphFocusTarget) => void;
  onAskAboutNode?: (label: string) => void;
  focusRequest?: GraphFocusRequest | null;
  resetSignal?: number;
  assistantState?: AssistantGraphState;
};

const INITIAL_CAMERA_POSITION = [4.5, 3.5, 5.5] as const;
const INITIAL_CAMERA_TARGET = [0, 0, 0] as const;

function reducedMotionPreferred(): boolean {
  return typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function GraphCamera({ focusNode, visibleNodes, fitNonce, resetNonce }: { focusNode: KnowledgeGraphNode | null; visibleNodes: readonly KnowledgeGraphNode[]; fitNonce: number; resetNonce: number }) {
  const controls = useRef<ComponentRef<typeof CameraControls>>(null);
  const motionActive = useRef(false);
  const { camera, invalidate } = useThree();

  useFrame(() => {
    if (motionActive.current) invalidate();
  });

  useEffect(() => {
    if (!controls.current) return;
    const animate = !reducedMotionPreferred();
    if (!focusNode && fitNonce > 0 && visibleNodes.length > 0) {
      const bounds = visibleNodes.reduce((result, node) => ({
        minX: Math.min(result.minX, node.position[0]), maxX: Math.max(result.maxX, node.position[0]),
        minY: Math.min(result.minY, node.position[1]), maxY: Math.max(result.maxY, node.position[1]),
        minZ: Math.min(result.minZ, node.position[2]), maxZ: Math.max(result.maxZ, node.position[2]),
      }), { minX: Infinity, maxX: -Infinity, minY: Infinity, maxY: -Infinity, minZ: Infinity, maxZ: -Infinity });
      const centerX = (bounds.minX + bounds.maxX) / 2;
      const centerY = (bounds.minY + bounds.maxY) / 2;
      const centerZ = (bounds.minZ + bounds.maxZ) / 2;
      const span = Math.max(bounds.maxX - bounds.minX, bounds.maxY - bounds.minY, bounds.maxZ - bounds.minZ, 1);
      const distance = Math.min(9, Math.max(4, span * 1.9));
      void controls.current.setLookAt(centerX + distance * 0.72, centerY + distance * 0.48, centerZ + distance, centerX, centerY, centerZ, animate);
      invalidate();
      return;
    }
    if (!focusNode && resetNonce > 0) {
      void controls.current.setLookAt(...INITIAL_CAMERA_POSITION, ...INITIAL_CAMERA_TARGET, animate);
      invalidate();
      return;
    }
    if (!focusNode) return;
    const [x, y, z] = focusNode.position;
    const distance = animate ? 2.6 : 3.3;
    void controls.current.setLookAt(x + distance, y + distance * 0.55, z + distance, x, y, z, animate);
    invalidate();
  }, [camera, fitNonce, focusNode, invalidate, resetNonce, visibleNodes]);

  return <CameraControls ref={controls} makeDefault minDistance={2.8} maxDistance={9} dollySpeed={0.7} truckSpeed={0.5} smoothTime={0.32} draggingSmoothTime={0.12} onStart={() => { motionActive.current = true; invalidate(); }} onEnd={() => { motionActive.current = false; invalidate(); }} />;
}

function GraphNode({ node, active, connected, hovered, hasSelection, showLabel, onFocus, onHover }: { node: KnowledgeGraphNode; active: boolean; connected: boolean; hovered: boolean; hasSelection: boolean; showLabel: boolean; onFocus: (node: KnowledgeGraphNode) => void; onHover: (nodeId: string | null) => void }) {
  const color = CATEGORY_COLORS[node.category];
  const groupRef = useRef(null);
  const bodyRef = useRef(null);
  const bodyMaterialRef = useRef(null);
  const ringMaterialRef = useRef(null);
  const invalidate = useThree((state) => state.invalidate);
  const targetOpacity = !hasSelection || active || connected || hovered ? 1 : 0.24;
  const targetScale = active ? 1.42 : hovered ? 1.18 : connected ? 1.04 : 1;
  const targetRingOpacity = active ? 0.88 : hovered ? 0.55 : connected ? 0.28 : 0;

  useFrame((_, rawDelta) => {
    const delta = Math.min(rawDelta, 0.05);
    const smoothing = 1 - Math.exp(-delta * 14);
    const group = groupRef.current as { scale: { x: number; y: number; z: number } } | null;
    const body = bodyRef.current as { scale: { setScalar: (value: number) => void } } | null;
    const bodyMaterial = bodyMaterialRef.current as { opacity: number; emissiveIntensity: number } | null;
    const ringMaterial = ringMaterialRef.current as { opacity: number } | null;
    if (group) {
      group.scale.x += (targetScale - group.scale.x) * smoothing;
      group.scale.y += (targetScale - group.scale.y) * smoothing;
      group.scale.z += (targetScale - group.scale.z) * smoothing;
    }
    if (body) body.scale.setScalar(0.16 + (targetScale - 1) * 0.02);
    if (bodyMaterial) {
      bodyMaterial.opacity += (targetOpacity - bodyMaterial.opacity) * smoothing;
      bodyMaterial.emissiveIntensity += ((active ? 1.1 : connected || hovered ? 0.45 : 0.18) - bodyMaterial.emissiveIntensity) * smoothing;
    }
    if (ringMaterial) ringMaterial.opacity += (targetRingOpacity - ringMaterial.opacity) * smoothing;
    const stillMoving = bodyMaterial && (Math.abs(bodyMaterial.opacity - targetOpacity) > 0.005 || Math.abs(bodyMaterial.emissiveIntensity - (active ? 1.1 : connected || hovered ? 0.45 : 0.18)) > 0.01);
    const ringStillMoving = ringMaterial && Math.abs(ringMaterial.opacity - targetRingOpacity) > 0.005;
    if (stillMoving || ringStillMoving || (group && Math.abs(group.scale.x - targetScale) > 0.005)) invalidate();
  });

  return (
    <group ref={groupRef} position={node.position}>
      <mesh rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.29, 0.018, 8, 32]} />
        <meshBasicMaterial ref={ringMaterialRef} color={color} transparent opacity={0} />
      </mesh>
      <mesh ref={bodyRef} onClick={(event) => { event.stopPropagation(); onFocus(node); }} onPointerOver={(event) => { event.stopPropagation(); onHover(node.id); }} onPointerOut={() => onHover(null)}>
        <sphereGeometry args={[1, 16, 16]} />
        <meshStandardMaterial ref={bodyMaterialRef} color={color} emissive={color} emissiveIntensity={0.18} transparent opacity={targetOpacity} />
      </mesh>
      {showLabel && (node.important || active) && (
        <Text
          anchorX="center"
          anchorY="bottom"
          color={active ? "#f5f3ff" : "#c4bfd9"}
          depthOffset={-1}
          fontSize={0.12}
          maxWidth={1.8}
          position={[0, 0.3, 0]}
          outlineColor="#090612"
          outlineWidth={0.012}
        >
          {node.label}
        </Text>
      )}
    </group>
  );
}

function GraphEdge({ edge, nodes, active }: { edge: KnowledgeGraphEdge; nodes: Map<string, KnowledgeGraphNode>; active: boolean }) {
  const source = nodes.get(edge.source);
  const target = nodes.get(edge.target);
  if (!source || !target) return null;
  return <Line points={[source.position, target.position]} color={active ? "#c4b5fd" : "#2e244d"} lineWidth={active ? 2.2 : 1} transparent opacity={active ? 0.92 : 0.28} />;
}

function GraphScene({ graph, selectedNode, hoveredId, fitNonce, resetNonce, showLabels, onFocus, onHover }: { graph: Readonly<{ nodes: readonly KnowledgeGraphNode[]; edges: readonly KnowledgeGraphEdge[] }>; selectedNode: KnowledgeGraphNode | null; hoveredId: string | null; fitNonce: number; resetNonce: number; showLabels: boolean; onFocus: (node: KnowledgeGraphNode) => void; onHover: (nodeId: string | null) => void }) {
  const nodes = useMemo(() => new Map(graph.nodes.map((node) => [node.id, node])), [graph.nodes]);
  const hasSelection = Boolean(selectedNode);
  const connectedIds = useMemo(() => {
    if (!selectedNode) return new Set<string>();
    return new Set(graph.edges.flatMap((edge) => edge.source === selectedNode.id ? [edge.target] : edge.target === selectedNode.id ? [edge.source] : []));
  }, [graph.edges, selectedNode]);
  return (
    <>
      <ambientLight intensity={0.65} />
      <pointLight position={[0, 3, 4]} intensity={14} color="#93c5fd" distance={10} />
      <GraphCamera focusNode={selectedNode} visibleNodes={graph.nodes} fitNonce={fitNonce} resetNonce={resetNonce} />
      {graph.edges.map((edge) => <GraphEdge key={edge.id} edge={edge} nodes={nodes} active={!hasSelection || Boolean(selectedNode && (edge.source === selectedNode.id || edge.target === selectedNode.id))} />)}
      {graph.nodes.map((node) => <GraphNode key={node.id} node={node} active={node.id === selectedNode?.id} connected={connectedIds.has(node.id)} hovered={node.id === hoveredId} hasSelection={hasSelection} showLabel={showLabels} onFocus={onFocus} onHover={onHover} />)}
    </>
  );
}

class GraphCanvasErrorBoundary extends Component<{ children: ReactNode; fallback: ReactNode }, { hasError: boolean }> {
  state = { hasError: false };
  static getDerivedStateFromError(): { hasError: boolean } { return { hasError: true }; }
  componentDidCatch(_error: Error, _info: ErrorInfo): void { /* Keep provider/runtime details out of the UI. */ }
  render() { return this.state.hasError ? this.props.fallback : this.props.children; }
}

export function KnowledgeGraphCanvas({ documents, documentLibraryState = "ready", onFocusTarget, onAskAboutNode, focusRequest, resetSignal, assistantState: externalAssistantState }: KnowledgeGraphCanvasProps) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [graphSearch, setGraphSearch] = useState("");
  const [categoryFilters, setCategoryFilters] = useState<KnowledgeGraphNodeKind[]>(["document", "concept", "topic"]);
  const [showLabels, setShowLabels] = useState(true);
  const [assistantState, setAssistantState] = useState<AssistantGraphState>("idle");
  const [answer, setAnswer] = useState<string | null>(null);
  const [canvasReady, setCanvasReady] = useState(false);
  const [fitNonce, setFitNonce] = useState(0);
  const [resetNonce, setResetNonce] = useState(0);
  const demoTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const interactionId = useRef(0);
  const graph = useMemo(() => buildKnowledgeGraph(documents), [documents]);
  const visibleGraph = useMemo(() => {
    const visibleNodes = graph.nodes.filter((node) => categoryFilters.includes(node.kind) && graphNodeMatchesSearch(node, graphSearch));
    const visibleIds = new Set(visibleNodes.map((node) => node.id));
    return { nodes: visibleNodes, edges: graph.edges.filter((edge) => visibleIds.has(edge.source) && visibleIds.has(edge.target)) };
  }, [categoryFilters, graph, graphSearch]);
  const selectedNode = graph.nodes.find((node) => node.id === selectedId) ?? null;

  const clearScheduledState = () => {
    interactionId.current += 1;
    if (demoTimer.current) {
      clearTimeout(demoTimer.current);
      demoTimer.current = null;
    }
  };

  useEffect(() => () => clearScheduledState(), []);

  useEffect(() => {
    if (externalAssistantState) setAssistantState(externalAssistantState);
  }, [externalAssistantState]);

  const focusNode = (node: KnowledgeGraphNode, reason: GraphFocusTarget["reason"] = "user") => {
    clearScheduledState();
    const currentInteraction = interactionId.current;
    setSelectedId(node.id);
    if (reason !== "demo") setAnswer(null);
    setAssistantState("focusing");
    onFocusTarget?.({ nodeId: node.id, reason });
    demoTimer.current = setTimeout(() => {
      if (interactionId.current === currentInteraction) setAssistantState("answering");
    }, reducedMotionPreferred() ? 0 : 500);
  };

  const resetView = () => {
    clearScheduledState();
    setSelectedId(null); setAnswer(null); setAssistantState("idle");
    setHoveredId(null);
    setResetNonce((nonce) => nonce + 1);
  };

  const resetControls = () => {
    setGraphSearch("");
    setCategoryFilters(["document", "concept", "topic"]);
    setShowLabels(true);
    resetView();
  };

  const fitView = () => {
    clearScheduledState();
    setSelectedId(null);
    setHoveredId(null);
    setFitNonce((nonce) => nonce + 1);
  };

  const toggleCategory = (category: KnowledgeGraphNodeKind) => {
    setCategoryFilters((current) => current.includes(category) ? current.filter((value) => value !== category) : [...current, category]);
  };

  const runDemo = () => {
    const target = graph.nodes.find((node) => node.id === "node-concept-retrieval") ?? graph.nodes[0];
    if (!target) return;
    clearScheduledState();
    const currentInteraction = interactionId.current;
    setAnswer(null); setAssistantState("thinking");
    demoTimer.current = setTimeout(() => {
      if (interactionId.current !== currentInteraction) return;
      setAnswer("Retrieval connects a focused question to the most relevant context in this prototype graph.");
      focusNode(target, "demo");
    }, reducedMotionPreferred() ? 0 : 650);
  };

  useEffect(() => {
    if (!focusRequest) return;
    const target = graph.nodes.find((node) => node.id === focusRequest.nodeId);
    if (!target) return;
    clearScheduledState();
    const currentInteraction = interactionId.current;
    setAnswer(null);
    setAssistantState("thinking");
    demoTimer.current = setTimeout(() => {
      if (interactionId.current !== currentInteraction) return;
      focusNode(target, focusRequest.reason);
    }, reducedMotionPreferred() ? 0 : 320);
  }, [focusRequest?.requestId]);

  useEffect(() => {
    if (resetSignal === undefined) return;
    resetView();
  }, [resetSignal]);

  useEffect(() => {
    if (selectedId && (!selectedNode || !visibleGraph.nodes.some((node) => node.id === selectedId))) resetView();
  }, [selectedId, selectedNode, visibleGraph.nodes]);

  const fallback = <div className="graph-fallback" role="status"><p className="font-medium text-slate-200">Knowledge space needs WebGL</p><p className="mt-1 text-xs text-slate-400">Use the accessible node list below to explore the prototype.</p></div>;

  return (
    <section id="knowledge-space" className="graph-surface overflow-hidden p-4 sm:p-5" aria-label="Knowledge space graph prototype">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div><p className="eyebrow">Knowledge space · prototype</p><h2 className="mt-1 text-xl font-semibold tracking-tight text-white">See how ideas connect</h2><p className="mt-1 max-w-2xl text-sm text-[var(--text-secondary)]">A small interactive graph foundation. It is demo data only and is not connected to your documents yet.</p></div>
        <div className="flex items-center gap-2"><span className={`assistant-state assistant-state-${assistantState}`} aria-live="polite"><span className="status-dot status-dot-violet" />{assistantState}</span><button type="button" onClick={runDemo} className="button-primary">Run focus demo</button></div>
      </div>
      <div className="graph-toolbar mt-4" role="toolbar" aria-label="Knowledge graph controls">
        <button type="button" onClick={fitView} aria-label="Fit visible graph" className="graph-control">Fit view</button>
        <button type="button" onClick={resetControls} aria-label="Reset graph view and filters" className="graph-control">Reset view</button>
        <label htmlFor="knowledge-graph-search" className="sr-only">Search graph nodes</label>
        <input id="knowledge-graph-search" type="search" value={graphSearch} onChange={(event) => setGraphSearch(event.target.value.slice(0, 80))} placeholder="Search nodes" maxLength={80} className="graph-search" />
        {graphSearch && <button type="button" onClick={() => setGraphSearch("")} aria-label="Clear graph search" className="graph-control">Clear</button>}
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter graph categories">
          {(["document", "concept", "topic"] as const).map((category) => <button key={category} type="button" onClick={() => toggleCategory(category)} aria-pressed={categoryFilters.includes(category)} className={`graph-filter ${categoryFilters.includes(category) ? "graph-filter-active" : ""}`}>{category}s</button>)}
        </div>
        <button type="button" onClick={() => setShowLabels((visible) => !visible)} aria-pressed={showLabels} className="graph-control">Labels {showLabels ? "on" : "off"}</button>
        <span className="sr-only" role="status" aria-live="polite">Showing {visibleGraph.nodes.length} nodes and {visibleGraph.edges.length} connections.</span>
      </div>
      <div className="mt-5 grid gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
        <div className="graph-canvas relative min-h-[340px] sm:min-h-[390px] overflow-hidden rounded-2xl border border-[var(--border-hairline)] bg-[#090612]" aria-label="Interactive knowledge graph">
          {documentLibraryState === "loading" && <p className="absolute left-4 top-4 z-10 text-xs text-cyan-200" role="status">Loading owned documents…</p>}
          {documentLibraryState === "unavailable" && <p className="absolute left-4 top-4 z-10 text-xs text-amber-200" role="status">Document library unavailable; prototype topics remain visible.</p>}
          {!canvasReady && <p className="absolute left-4 top-4 z-10 text-xs text-violet-lilac" role="status">Preparing knowledge space…</p>}
          <GraphCanvasErrorBoundary fallback={fallback}>
            <Canvas camera={{ position: [4.5, 3.5, 5.5], fov: 45 }} dpr={[1, 1.5]} frameloop="demand" onCreated={() => setCanvasReady(true)} fallback={fallback}>
              <color attach="background" args={["#090612"]} />
              <fog attach="fog" args={["#090612", 12, 30]} />
              <GraphScene graph={visibleGraph} selectedNode={selectedNode} hoveredId={hoveredId} fitNonce={fitNonce} resetNonce={resetNonce} showLabels={showLabels} onFocus={focusNode} onHover={setHoveredId} />
            </Canvas>
          </GraphCanvasErrorBoundary>
          <span className="absolute bottom-3 left-3 text-[10px] uppercase tracking-[0.16em] text-slate-400">{documents.filter((document) => document.status === "ready").length > 0 ? "Owned sources · local prototype" : "No ready sources · topic prototype"}</span>
        </div>
        <aside className="graph-inspector" aria-label="Knowledge graph inspector">
          <div className="flex items-center justify-between"><p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">Inspector</p><button type="button" onClick={resetView} className="rounded-md border border-white/10 px-2 py-1 text-xs text-slate-300 hover:border-cyan/40 hover:text-cyan-100">Reset view</button></div>
          <div className="mt-4 rounded-xl border border-white/[0.07] bg-white/[0.025] p-4" aria-live="polite">{selectedNode ? <><div className="flex items-center gap-2"><span className="h-2 w-2 rounded-full" style={{ backgroundColor: CATEGORY_COLORS[selectedNode.category] }} /><p className="font-medium text-white">{selectedNode.label}</p></div><p className="mt-2 text-xs leading-5 text-slate-400">{selectedNode.summary}</p><p className="mt-3 text-[11px] uppercase tracking-[0.14em] text-slate-400">{selectedNode.kind} · prototype source</p>{onAskAboutNode && <button type="button" onClick={() => onAskAboutNode(selectedNode.label)} className="button-secondary mt-3 w-full">Ask about this node</button>}{answer && <p className="mt-4 border-t border-white/[0.07] pt-3 text-xs leading-5 text-cyan-100">{answer}</p>}</> : <p className="text-sm leading-6 text-slate-400">Select a node to focus the camera and inspect its relationship path.</p>}</div>
          <div className="mt-5"><p className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-400">Explore nodes</p>{documentLibraryState === "ready" && !documents.some((document) => document.status === "ready") && <p className="mt-2 text-xs leading-5 text-slate-400">No ready documents yet. Your topic map remains available while the library is empty.</p>}{visibleGraph.nodes.length === 0 && <p className="mt-2 text-xs leading-5 text-slate-400">No nodes match the current search and filters.</p>}<ul className="mt-2 grid gap-1.5" aria-label="Knowledge graph nodes">{visibleGraph.nodes.map((node) => <li key={node.id}><button type="button" onClick={() => focusNode(node)} onMouseEnter={() => setHoveredId(node.id)} onMouseLeave={() => setHoveredId(null)} aria-label={`Focus ${node.label}`} aria-pressed={selectedId === node.id} className={`flex w-full items-center gap-2 rounded-lg border px-2.5 py-2 text-left text-xs text-slate-300 hover:border-white/10 hover:bg-white/[0.04] focus-visible:border-cyan/50 ${selectedId === node.id ? "border-cyan/40 bg-cyan/10 text-cyan-100" : "border-transparent"}`}><span className="h-2 w-2 rounded-full" style={{ backgroundColor: CATEGORY_COLORS[node.category] }} />{node.label}</button></li>)}</ul></div>
        </aside>
      </div>
    </section>
  );
}
