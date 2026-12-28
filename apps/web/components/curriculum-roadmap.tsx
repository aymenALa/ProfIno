"use client";

import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { isApprovedRoadmapResource, profinoCurriculumRoadmap, safeRoadmapEmbedUrl, type CurriculumRoadmap, type RoadmapNode, type RoadmapResource } from "../lib/curriculum-roadmap";
import { getRoadmapProgress, resetRoadmapProgress, updateRoadmapProgress, type RoadmapProgress, type RoadmapProgressStatus } from "../lib/roadmap-progress-client";
import { generatePersonalizedRoadmap } from "../lib/roadmap-planner-client";
import { getResourceSourceCapabilities, searchLearningResources, type ResourceSourceCapability, type ResourceSourceId } from "../lib/resource-search-client";
import { listSavedResources, removeSavedResource, saveLearningResource, updateSavedResource, type SavedResource } from "../lib/saved-resource-client";
import { requestPrivacySummaryRefresh } from "../lib/privacy-client";

type RoadmapState = "loading" | "ready" | "empty" | "error";

type ResourceActions = {
  savedResources: SavedResource[];
  savedAction: string | null;
  save: (resource: RoadmapResource) => void;
  remove: (resource: SavedResource) => void;
};

const ResourceActionsContext = createContext<ResourceActions | null>(null);

function freeAccessLabel(resource: RoadmapResource): string {
  if (resource.free_access_status === "verified_free") return "Verified free access";
  if (resource.free_access_status === "partially_verified") return "Partially verified access";
  return "Free access unavailable";
}

function verificationLabel(resource: RoadmapResource): string {
  if (resource.source.verification_status === "verified") return "Verified source";
  if (resource.source.verification_status === "partially_verified") return "Partially verified source";
  return "Source unavailable";
}

function ResourceCard({ resource, saved, onSave, onRemove }: { resource: RoadmapResource; saved?: SavedResource; onSave?: () => void; onRemove?: () => void }) {
  const actions = useContext(ResourceActionsContext);
  const contextSaved = actions?.savedResources.find((item) => item.canonical_url === resource.canonical_url);
  saved = saved ?? contextSaved;
  onSave = onSave ?? (!saved && actions && resource.free_access_evidence && actions.savedAction !== resource.canonical_url ? () => actions.save(resource) : undefined);
  onRemove = onRemove ?? (saved && actions && actions.savedAction !== saved.id ? () => actions.remove(saved as SavedResource) : undefined);
  const embedUrl = safeRoadmapEmbedUrl(resource);
  return <article className="mt-3 rounded-xl border border-white/[0.08] bg-slate-950/35 p-3" aria-label={`Learning resource: ${resource.title}`}>
    <div className="flex items-start justify-between gap-3">
      <div className="min-w-0"><h4 className="truncate text-sm font-medium text-white">{resource.title}</h4><p className="mt-1 text-xs text-slate-400">{resource.provider ?? resource.source.source_name} Â· {resource.format}</p></div>
      <span className="shrink-0 rounded-full border border-cyan/20 px-2 py-1 text-[10px] text-cyan-100">{verificationLabel(resource)}</span>
    </div>
    <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-slate-400"><span>{freeAccessLabel(resource)}</span>{resource.subject && <span>Â· {resource.subject}</span>}{resource.level && <span>Â· {resource.level}</span>}{resource.instructor && <span>Â· {resource.instructor}</span>}</div>
    {resource.short_description && <p className="mt-2 text-xs leading-5 text-slate-400">{resource.short_description}</p>}
    <p className="mt-2 text-[11px] text-slate-500">Source: {resource.source.source_name}</p>
    {embedUrl && <details className="mt-3"><summary className="cursor-pointer text-xs font-medium text-cyan-100">Open official video preview</summary><div className="mt-2 overflow-hidden rounded-lg border border-white/[0.08] bg-black"><iframe className="aspect-video w-full" src={embedUrl} title={`${resource.title} video`} loading="lazy" referrerPolicy="no-referrer" /></div></details>}
    <div className="mt-3 flex flex-wrap items-center gap-3"><a className="inline-flex text-xs font-medium text-cyan-200 underline decoration-cyan-400/40 underline-offset-2" href={resource.canonical_url} target="_blank" rel="noreferrer noopener">Open official source</a>{onSave && !saved && resource.free_access_evidence && <button type="button" className="roadmap-progress-control" onClick={onSave}>Save resource</button>}{saved && <><span className="text-xs text-emerald-200" role="status">Saved privately</span>{onRemove && <button type="button" className="text-xs text-amber-200 underline" onClick={onRemove}>Remove saved resource</button>}</>}</div>
  </article>;
}

function normalizeLibraryText(value: string): string {
  return value
    .normalize("NFKC")
    .toLocaleLowerCase()
    // Keep the project’s ES5-compatible build target while normalizing common
    // ASCII and Unicode punctuation used in resource titles and notes.
    .replace(/[!\"#$%&'()*+,./:;<=>?@[\\\]^_`{|}~\u2010-\u206f\u2e00-\u2e7f\u3000-\u303f]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function SavedResourceEditor({ resource, onUpdate }: { resource: SavedResource; onUpdate: (id: string, changes: { private_note?: string | null; private_label?: string | null }) => Promise<void> }) {
  const [editing, setEditing] = useState(false);
  const [note, setNote] = useState(resource.private_note ?? "");
  const [label, setLabel] = useState(resource.private_label ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(false);
  if (!editing) return <button type="button" className="mt-2 text-xs text-cyan-200 underline" onClick={() => setEditing(true)}>Edit private details</button>;
  return <form className="mt-3 grid gap-2 rounded-lg border border-white/[0.08] bg-slate-950/40 p-3" onSubmit={async (event) => { event.preventDefault(); setSaving(true); setError(false); try { await onUpdate(resource.id, { private_note: note || null, private_label: label || null }); setEditing(false); } catch { setError(true); } finally { setSaving(false); } }}>
    <label className="text-xs text-slate-400">Private label<input className="mt-1 w-full rounded-md border border-white/10 bg-slate-950 px-2 py-1 text-xs text-slate-200" maxLength={64} value={label} onChange={(event) => setLabel(event.target.value)} /></label>
    <label className="text-xs text-slate-400">Private note<textarea className="mt-1 w-full rounded-md border border-white/10 bg-slate-950 px-2 py-1 text-xs text-slate-200" maxLength={500} rows={3} value={note} onChange={(event) => setNote(event.target.value)} /></label>
    {error && <p className="text-xs text-amber-200" role="status">Private details could not be saved.</p>}
    <div className="flex gap-2"><button type="submit" className="roadmap-progress-control" disabled={saving}>{saving ? "Saving…" : "Save details"}</button><button type="button" className="text-xs text-slate-300 underline" disabled={saving} onClick={() => { setNote(resource.private_note ?? ""); setLabel(resource.private_label ?? ""); setEditing(false); }}>Cancel</button></div>
  </form>;
}

function SavedResourcePanel({ state, resources, topicLabels, onUpdate }: { state: "loading" | "ready" | "unavailable" | "error"; resources: SavedResource[]; topicLabels: Record<string, string>; onUpdate: (id: string, changes: { private_note?: string | null; private_label?: string | null }) => Promise<void> }) {
  const [query, setQuery] = useState("");
  const [provider, setProvider] = useState("all");
  const [format, setFormat] = useState("all");
  const [topic, setTopic] = useState("all");
  const [status, setStatus] = useState("all");
  const normalizedQuery = normalizeLibraryText(query);
  const filtered = resources.filter((resource) => {
    const searchable = normalizeLibraryText([resource.title, resource.provider, resource.private_note ?? "", resource.private_label ?? ""].join(" "));
    return (!normalizedQuery || searchable.includes(normalizedQuery)) && (provider === "all" || resource.provider === provider) && (format === "all" || resource.format === format) && (topic === "all" || resource.roadmap_node_id === topic) && (status === "all" || (status === "with-note" && Boolean(resource.private_note)) || (status === "linked" && Boolean(resource.roadmap_node_id)) || (status === "unlinked" && !resource.roadmap_node_id));
  });
  const providers = Array.from(new Set(resources.map((resource) => resource.provider).filter((value): value is string => Boolean(value)))).sort((a, b) => a.localeCompare(b));
  const formats = Array.from(new Set(resources.map((resource) => resource.format))).sort();
  const topics = Array.from(new Set(resources.map((resource) => resource.roadmap_node_id).filter((value): value is string => Boolean(value))));
  const clear = () => { setQuery(""); setProvider("all"); setFormat("all"); setTopic("all"); setStatus("all"); };
  return <section className="mt-4 rounded-xl border border-white/[0.08] bg-slate-950/25 p-4" aria-labelledby="saved-resources-title">
    <div className="flex flex-wrap items-center justify-between gap-3"><h3 id="saved-resources-title" className="text-sm font-semibold text-white">Saved resources</h3><span className="text-xs text-slate-400">Private to your account</span></div>
    {state === "loading" && <p className="mt-2 text-xs text-slate-400" role="status">Loading saved resources…</p>}
    {state === "unavailable" && <p className="mt-2 text-xs text-slate-400" role="status">Sign in to save private resources.</p>}
    {state === "error" && <p className="mt-2 text-xs text-amber-200" role="status">Saved resources are temporarily unavailable.</p>}
    {state === "ready" && <><div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-5" role="search" aria-label="Search and filter saved resources"><label className="sr-only" htmlFor="saved-resource-search">Search saved resources</label><input id="saved-resource-search" className="rounded-md border border-white/10 bg-slate-950 px-2 py-2 text-xs text-slate-200" placeholder="Search saved resources" value={query} onChange={(event) => setQuery(event.target.value)} /><select aria-label="Filter saved resources by provider" className="rounded-md border border-white/10 bg-slate-950 px-2 py-2 text-xs text-slate-200" value={provider} onChange={(event) => setProvider(event.target.value)}><option value="all">All providers</option>{providers.map((value) => <option key={value} value={value}>{value}</option>)}</select><select aria-label="Filter saved resources by format" className="rounded-md border border-white/10 bg-slate-950 px-2 py-2 text-xs text-slate-200" value={format} onChange={(event) => setFormat(event.target.value)}><option value="all">All formats</option>{formats.map((value) => <option key={value} value={value}>{value}</option>)}</select><select aria-label="Filter saved resources by roadmap topic" className="rounded-md border border-white/10 bg-slate-950 px-2 py-2 text-xs text-slate-200" value={topic} onChange={(event) => setTopic(event.target.value)}><option value="all">All topics</option>{topics.map((value) => <option key={value} value={value}>{topicLabels[value] ?? "Linked topic"}</option>)}</select><select aria-label="Filter saved resources by saved status" className="rounded-md border border-white/10 bg-slate-950 px-2 py-2 text-xs text-slate-200" value={status} onChange={(event) => setStatus(event.target.value)}><option value="all">Any saved status</option><option value="with-note">With private note</option><option value="linked">Linked to topic</option><option value="unlinked">No topic link</option></select></div><button type="button" className="mt-2 text-xs text-cyan-200 underline" onClick={clear}>Clear filters</button>{filtered.length === 0 ? <p className="mt-3 text-xs text-slate-400" role="status">No saved resources match these filters.</p> : filtered.map((resource) => <div key={resource.id}><ResourceCard resource={resource} saved={resource} /><SavedResourceEditor resource={resource} onUpdate={onUpdate} /></div>)}</>}
  </section>;
}

export function CurriculumRoadmap({ roadmap = profinoCurriculumRoadmap, state = "ready" }: { roadmap?: CurriculumRoadmap; state?: RoadmapState }) {
  const [expandedStages, setExpandedStages] = useState<Set<string>>(new Set(roadmap.stages.map((stage) => stage.stage_id)));
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(roadmap.nodes[0]?.node_id ?? null);
  const [activeRoadmap, setActiveRoadmap] = useState(roadmap);
  const [plannerState, setPlannerState] = useState<"idle" | "generating" | "error">("idle");
  const [progress, setProgress] = useState<Record<string, RoadmapProgress>>({});
  const [progressState, setProgressState] = useState<"loading" | "ready" | "saving" | "unavailable" | "error">("loading");
  const [resourceSearchState, setResourceSearchState] = useState<"idle" | "loading" | "ready" | "empty" | "disabled" | "error">("idle");
  const [resourceSearchError, setResourceSearchError] = useState<string | null>(null);
  const [resourceResults, setResourceResults] = useState<Record<string, RoadmapResource[]>>({});
  const [resourceSourceCapabilities, setResourceSourceCapabilities] = useState<ResourceSourceCapability[]>([]);
  const [resourceSource, setResourceSource] = useState<ResourceSourceId | "all">("all");
  const [savedResources, setSavedResources] = useState<SavedResource[]>([]);
  const [savedState, setSavedState] = useState<"loading" | "ready" | "unavailable" | "error">("loading");
  const [savedAction, setSavedAction] = useState<string | null>(null);
  const selectedNode = useMemo(() => activeRoadmap.nodes.find((node) => node.node_id === selectedNodeId) ?? null, [activeRoadmap.nodes, selectedNodeId]);

  useEffect(() => {
    setActiveRoadmap(roadmap);
    setSelectedNodeId(roadmap.nodes[0]?.node_id ?? null);
    setResourceResults({});
    setResourceSearchState("idle");
    setResourceSearchError(null);
  }, [roadmap]);

  useEffect(() => {
    let active = true;
    getRoadmapProgress(activeRoadmap.roadmap_id).then((records) => {
      if (!active) return;
      setProgress(Object.fromEntries(records.map((record) => [record.node_id, record])));
      setProgressState("ready");
    }).catch((error: unknown) => {
      if (!active) return;
      setProgressState(error && typeof error === "object" && "status" in error && (error as { status?: number }).status === 403 ? "unavailable" : "error");
    });
    return () => { active = false; };
  }, [activeRoadmap.roadmap_id]);

  useEffect(() => {
    let active = true;
    getResourceSourceCapabilities().then((sources) => {
      if (active) setResourceSourceCapabilities(sources);
    }).catch(() => {
      if (active) setResourceSourceCapabilities([]);
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    listSavedResources().then((records) => {
      if (active) { setSavedResources(records); setSavedState("ready"); }
    }).catch((error: unknown) => {
      if (!active) return;
      setSavedState(error && typeof error === "object" && "status" in error && (error as { status?: number }).status === 403 ? "unavailable" : "error");
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    setResourceSearchState("idle");
    setResourceSearchError(null);
  }, [selectedNodeId]);

  if (state === "loading") return <section className="surface p-5" aria-busy="true" aria-label="Curriculum roadmap loading"><p className="text-sm text-slate-400" role="status">Loading curriculum roadmap…</p></section>;
  if (state === "error") return <section className="surface p-5" aria-label="Curriculum roadmap error"><p className="text-sm text-amber-200" role="status">The curriculum roadmap is temporarily unavailable.</p></section>;
  if (state === "empty" || activeRoadmap.nodes.length === 0) return <section className="surface p-5" aria-label="Curriculum roadmap empty"><p className="text-sm text-slate-400" role="status">No curriculum roadmap is available yet.</p></section>;

  const toggleStage = (stageId: string) => setExpandedStages((current) => {
    const next = new Set(current);
    if (next.has(stageId)) next.delete(stageId); else next.add(stageId);
    return next;
  });

  async function changeProgress(status: RoadmapProgressStatus) {
    if (!selectedNode) return;
    setProgressState("saving");
    try {
      const updated = await updateRoadmapProgress(roadmap.roadmap_id, selectedNode.node_id, status);
      setProgress((current) => ({ ...current, [updated.node_id]: updated }));
      setProgressState("ready");
      requestPrivacySummaryRefresh();
    } catch {
      setProgressState("error");
    }
  }

  async function resetSelectedProgress() {
    if (!selectedNode) return;
    setProgressState("saving");
    try {
      await resetRoadmapProgress(roadmap.roadmap_id, selectedNode.node_id);
      setProgress((current) => { const next = { ...current }; delete next[selectedNode.node_id]; return next; });
      setProgressState("ready");
      requestPrivacySummaryRefresh();
    } catch {
      setProgressState("error");
    }
  }

  async function generatePersonalized() {
    setPlannerState("generating");
    try {
      const personalized = await generatePersonalizedRoadmap();
      setActiveRoadmap(personalized);
      setSelectedNodeId(personalized.nodes[0]?.node_id ?? null);
      setPlannerState("idle");
    } catch {
      setPlannerState("error");
    }
  }

  async function findLearningResources() {
    if (!selectedNode || resourceSearchState === "loading") return;
    setResourceSearchState("loading");
    setResourceSearchError(null);
    try {
      const result = await searchLearningResources({
        query: selectedNode.title,
        subject: selectedNode.subject,
        level: selectedNode.difficulty,
        language: "en",
        resource_type: "video",
        free_only: true,
        max_results: 5,
        ...(resourceSource === "all" ? {} : { source: resourceSource }),
      });
      setResourceResults((current) => ({ ...current, [selectedNode.node_id]: result.resources }));
      if (result.connector_state === "disabled" || result.connector_state === "unavailable") {
        setResourceSearchState("disabled");
      } else {
        setResourceSearchState(result.resources.length > 0 ? "ready" : "empty");
      }
    } catch {
      setResourceSearchError("Learning resource search is temporarily unavailable.");
      setResourceSearchState("error");
    }
  }

  async function saveResource(resource: RoadmapResource) {
    setSavedAction(resource.canonical_url);
    try {
      const saved = await saveLearningResource(resource, selectedNode?.node_id);
      setSavedResources((current) => [saved, ...current.filter((item) => item.canonical_url !== saved.canonical_url)]);
      setSavedState("ready");
      requestPrivacySummaryRefresh();
    } catch {
      setSavedState("error");
    } finally {
      setSavedAction(null);
    }
  }

  async function removeResource(resource: SavedResource) {
    setSavedAction(resource.id);
    try {
      await removeSavedResource(resource.id);
      setSavedResources((current) => current.filter((item) => item.id !== resource.id));
      requestPrivacySummaryRefresh();
    } catch {
      setSavedState("error");
    } finally {
      setSavedAction(null);
    }
  }

  async function updateResource(id: string, changes: { private_note?: string | null; private_label?: string | null }) {
    setSavedAction(id);
    try {
      const updated = await updateSavedResource(id, changes);
      setSavedResources((current) => current.map((item) => item.id === id ? updated : item));
      setSavedState("ready");
      requestPrivacySummaryRefresh();
    } finally {
      setSavedAction(null);
    }
  }

  function resourceCard(resource: RoadmapResource) {
    const saved = savedResources.find((item) => item.canonical_url === resource.canonical_url);
    return <ResourceCard key={resource.canonical_url} resource={resource} saved={saved} onSave={!saved && savedAction !== resource.canonical_url ? () => saveResource(resource) : undefined} onRemove={saved && savedAction !== saved.id ? () => removeResource(saved) : undefined} />;
  }

  const renderNode = (node: RoadmapNode) => {
    const active = node.node_id === selectedNodeId;
    return <li key={node.node_id}>
      <button type="button" className={`roadmap-node ${active ? "roadmap-node-active" : ""}`} aria-pressed={active} onClick={() => setSelectedNodeId(node.node_id)}>
        <span className="min-w-0 text-left"><span className="block truncate text-sm font-medium text-white">{node.title}</span><span className="mt-1 block text-xs text-slate-400">{node.subject} · {node.difficulty}</span></span>
        {node.status === "checkpoint" && <span className="roadmap-badge">Checkpoint</span>}
      </button>
    </li>;
  };

  return <section id="curriculum-roadmap" className="surface mt-5 p-4 sm:p-5" aria-labelledby="curriculum-roadmap-title"><ResourceActionsContext.Provider value={{ savedResources, savedAction, save: saveResource, remove: removeResource }}>
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div><p className="eyebrow">Curriculum roadmap</p><h2 id="curriculum-roadmap-title" className="mt-2 text-xl font-semibold text-white">A clear path from foundations to practice</h2><p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">This is the curriculum map: it describes learning relationships and sequence. It is separate from your personal progress tracker.</p></div>
      <div className="flex flex-wrap items-center gap-2"><span className="rounded-full border border-cyan/20 bg-cyan/10 px-3 py-1.5 text-xs text-cyan-100">{activeRoadmap.personalization_summary ? "Personalized roadmap" : "Curriculum only · Original curriculum"}</span><button type="button" className="roadmap-progress-control" onClick={generatePersonalized} disabled={plannerState === "generating"} aria-busy={plannerState === "generating"}>{plannerState === "generating" ? "Planning…" : "Personalize roadmap"}</button></div>
    </div>
    {plannerState === "error" && <p className="mt-3 text-xs text-amber-200" role="status">The personalized roadmap could not be generated. Your current roadmap was kept.</p>}
    <SavedResourcePanel state={savedState} resources={savedResources} topicLabels={Object.fromEntries(activeRoadmap.nodes.map((node) => [node.node_id, node.title]))} onUpdate={updateResource} />
    <div className="mt-5 grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
      <div className="space-y-3" aria-label="Curriculum stages">
        {activeRoadmap.stages.slice().sort((a, b) => a.order - b.order).map((stage) => { const open = expandedStages.has(stage.stage_id); return <article key={stage.stage_id} className="roadmap-stage">
          <button type="button" className="flex w-full items-start justify-between gap-4 text-left" aria-expanded={open} aria-controls={`roadmap-stage-${stage.stage_id}`} onClick={() => toggleStage(stage.stage_id)}><span><span className="text-xs font-semibold uppercase tracking-[0.16em] text-cyan-200">Stage {stage.order + 1}</span><span className="mt-1 block text-base font-semibold text-white">{stage.title}</span><span className="mt-1 block text-sm text-slate-400">{stage.description}</span></span><span className="text-slate-300" aria-hidden="true">{open ? "−" : "+"}</span></button>
          {open && <ul id={`roadmap-stage-${stage.stage_id}`} className="mt-3 grid gap-2 sm:grid-cols-2" aria-label={`${stage.title} topics`}>{stage.node_ids.map((nodeId) => activeRoadmap.nodes.find((node) => node.node_id === nodeId)).filter((node): node is RoadmapNode => Boolean(node)).sort((a, b) => a.order - b.order).map(renderNode)}</ul>}
        </article>; })}
      </div>
      <aside className="roadmap-inspector" aria-live="polite" aria-label="Selected curriculum topic">
        {selectedNode ? <><p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Selected topic</p><h3 className="mt-2 text-lg font-semibold text-white">{selectedNode.title}</h3><p className="mt-2 text-sm leading-6 text-slate-400">{selectedNode.description}</p><dl className="mt-4 grid gap-2 text-xs"><div className="flex justify-between gap-3"><dt className="text-slate-500">Effort</dt><dd className="text-slate-200">{selectedNode.estimated_effort_minutes} min</dd></div><div className="flex justify-between gap-3"><dt className="text-slate-500">Prerequisites</dt><dd className="text-right text-slate-200">{selectedNode.prerequisites.length || "None"}</dd></div></dl>{selectedNode.project && <div className="mt-4 rounded-xl border border-cyan/15 bg-cyan/5 p-3"><p className="text-xs font-medium text-cyan-100">Project checkpoint</p><p className="mt-1 text-sm text-slate-200">{selectedNode.project.title}</p><p className="mt-1 text-xs leading-5 text-slate-400">{selectedNode.project.checkpoint}</p></div>}<div className="mt-4 border-t border-white/[0.08] pt-4"><div className="flex flex-wrap items-center justify-between gap-3"><p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Learning resources</p><label className="text-xs text-slate-400">Source <select className="ml-2 rounded-md border border-white/10 bg-slate-950 px-2 py-1 text-xs text-slate-200" value={resourceSource} onChange={(event) => setResourceSource(event.target.value as ResourceSourceId | "all")} disabled={resourceSearchState === "loading"} aria-label="Learning resource source"><option value="all">All configured sources</option>{resourceSourceCapabilities.map((source) => <option key={source.source_name} value={source.source_name} disabled={!source.available}>{source.display_label}{source.available ? "" : " — unavailable"}</option>)}</select></label><button type="button" className="roadmap-progress-control" onClick={findLearningResources} disabled={resourceSearchState === "loading"} aria-busy={resourceSearchState === "loading"}>{resourceSearchState === "loading" ? "Searching…" : "Find learning resources"}</button></div>{resourceSourceCapabilities.length > 0 && <p className="mt-2 text-[11px] text-slate-500" role="status">Unavailable sources are disabled until their approved connector is configured.</p>}{(() => { const attached = selectedNode.resources.filter(isApprovedRoadmapResource); const found = resourceResults[selectedNode.node_id] ?? []; const resources = [...attached, ...found].filter((resource, index, all) => all.findIndex((candidate) => candidate.canonical_url === resource.canonical_url) === index); return resources.length > 0 ? resources.map((resource) => <ResourceCard key={resource.canonical_url} resource={resource} />) : <p className="mt-2 text-xs leading-5 text-slate-400" role="status">{resourceSearchState === "disabled" ? "Learning resource search is not configured." : resourceSearchState === "empty" ? "No verified resources matched this topic." : resourceSearchState === "error" ? resourceSearchError : "No approved resources are attached to this topic yet. Use Find learning resources to search approved sources."}</p>; })()}{resourceSearchState === "error" && <button type="button" className="mt-2 text-xs text-cyan-200 underline" onClick={findLearningResources}>Retry resource search</button>}</div><div className="mt-4 border-t border-white/[0.08] pt-4"><p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">Private progress</p>{progressState === "unavailable" ? <p className="mt-2 text-xs text-slate-400" role="status">Sign in to save roadmap progress.</p> : <><p className="mt-2 text-sm text-slate-200" role="status">Current status: {(progress[selectedNode.node_id]?.status ?? "not_started").replace("_", " ")}</p><div className="mt-3 grid gap-2 sm:grid-cols-2"><button type="button" className="roadmap-progress-control" disabled={progressState === "saving"} onClick={() => changeProgress("studying")}>Mark studying</button><button type="button" className="roadmap-progress-control" disabled={progressState === "saving"} onClick={() => changeProgress("completed")}>Mark completed</button><button type="button" className="roadmap-progress-control" disabled={progressState === "saving"} onClick={() => changeProgress("needs_review")}>Needs review</button><button type="button" className="roadmap-progress-control" disabled={progressState === "saving"} onClick={resetSelectedProgress}>Reset progress</button></div>{progressState === "error" && <p className="mt-2 text-xs text-amber-200" role="status">Progress could not be saved. Try again.</p>}</>}</div><p className="mt-4 text-xs text-slate-500">Source: {selectedNode.source.source_name}</p></> : <p className="text-sm text-slate-400">Select a topic to inspect its learning relationship.</p>}
      </aside>
    </div>
    <div className="mt-5 border-t border-white/[0.08] pt-4 text-xs text-slate-400"><p>External reference: <a className="text-cyan-200 underline decoration-cyan-400/40 underline-offset-2" href="https://roadmap.sh/" target="_blank" rel="noreferrer">roadmap.sh</a> <span className="text-slate-500">(link only; ProfIno content is original)</span></p></div>
  </ResourceActionsContext.Provider></section>;
}
