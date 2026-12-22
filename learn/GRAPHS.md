# Architecture & Flow Graphs (`learn/GRAPHS.md`)

> Dedicated Mermaid diagrams kept accurate against real code, routes, schemas, and phase status.
> Mermaid hygiene: always quote node labels containing parentheses, brackets, or colons so GitHub and Antigravity render cleanly.

## Graph 1: System Architecture

```mermaid
flowchart TB
    U["User (Browser / Mobile)"] --> FE["Frontend (Next.js App Router)"]
    FE --> API["API Service (FastAPI / Spring Boot)"]
    API --> AG["Agents & Tools (Deterministic Flow)"]
    API --> DB["Database (Postgres + RLS)"]
    API --> ST["Object Storage (Uploads / Artifacts)"]
    AG --> EXT["External Providers ($0 Allowlist / Ollama)"]
```

## Graph 2: Core Request & Streaming Flow

```mermaid
sequenceDiagram
    actor U as User
    participant UI as Frontend UI
    participant API as Backend API
    participant RAG as RAG / Graphify
    participant LLM as LLM Gateway

    U->>UI: Submit query or action
    UI->>API: Authenticated request
    API->>RAG: Fetch scoped context (user_id / workspace_id)
    RAG-->>API: Compact subgraph + top-k chunks
    API->>LLM: Call allowlisted model (env-configured)
    LLM-->>API: Streamed tokens
    API-->>UI: SSE / JSON response
    UI-->>U: Render output + citations
```

## Graph 3: Data & RLS Ownership Map

```mermaid
erDiagram
    USERS ||--o{ WORKSPACES : owns
    WORKSPACES ||--o{ DOCUMENTS : contains
    WORKSPACES ||--o{ MESSAGES : scopes
    DOCUMENTS ||--o{ CHUNKS : indexed_into

    USERS {
        uuid id PK
    }
    WORKSPACES {
        uuid id PK
        uuid user_id FK
        text name
    }
    DOCUMENTS {
        uuid id PK
        uuid workspace_id FK
        uuid user_id FK
        text storage_path
        text sha256_hash
    }
    CHUNKS {
        uuid id PK
        uuid workspace_id FK
        uuid document_id FK
    }
    MESSAGES {
        uuid id PK
        uuid workspace_id FK
        uuid user_id FK
        text role
    }
```

## Graph 4: Phase & Dependency Roadmap

```mermaid
flowchart LR
    P1["Phase 1: Core Contract (Done)"] --> P2["Phase 2: Scoped Rules (Active)"]
    P2 --> P3["Phase 3: Core Feature (Next)"]
    P3 --> P4["Phase 4: Security & Release (Next)"]
```
