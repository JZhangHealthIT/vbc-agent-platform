# Architectural Design Specification: Multi-Agent Value-Based Care (VBC) Simulation Platform

**Document Version:** 1.0.0  
**Regulatory Baseline:** 2026 CMS Interoperability Framework (ONC HTI-1 / HTI-2 Criteria 7, 8, 9, 13, 19)  
**Standard Protocols:** HL7® FHIR® Release 4B/5, Da Vinci PAS (Prior Authorization Support), Da Vinci DEQM (Data Exchange for Quality Measures), USCDI v3  
**Target Engine:** Multi-Turn Autonomous Agent Architecture powered by Google Gemini 3.8 Flash with Medium Reasoning

---

## 1. Executive Summary & Research Motivation

The United States healthcare delivery system is undergoing an unprecedented structural transition from fragmented **Fee-For-Service (FFS)** models toward risk-bearing **Value-Based Care (VBC)** arrangements (including Accountable Care Organizations [ACOs], two-sided risk capitation, and episode-based bundled payments). 

Under traditional FFS, clinical providers face economic incentives to maximize visit volume, advanced diagnostic imaging, and inpatient bed occupancy under the legal rationale of "defensive medicine." Conversely, private and Medicare Advantage health plans deploy aggressive utilization management (prior authorizations, step-therapy hurdles, and downcoding) to curb spending, often precipitating administrative friction and care delays. Meanwhile, the Centers for Medicare & Medicaid Services (CMS) mandates electronic Clinical Quality Measures (eCQMs) to safeguard patient outcomes and penalize substandard chronic condition management.

This platform implements a formal multi-agent simulation sandbox modeling the strategic, clinical, and financial interplay between:
1. **Hospital Provider Agent** (parameterized to act as either an FFS revenue maximizer or a VBC margin optimizer);
2. **Payer Claims Reviewer Agent** (utilization management medical director enforcing evidence-based necessity guidelines);
3. **CMS Regulatory Quality Supervisor Agent** (compliance auditor enforcing mandatory eCQMs and calculating Merit-based Incentive / Value-Based Purchasing network adjustments).

---

## 2. Regulatory & Interoperability Standards Alignment

The simulation sandbox strictly models the 2026 CMS Interoperability Framework and HL7 FHIR standards:

```mermaid
flowchart LR
    subgraph RegulatoryContext["2026 CMS Interoperability Framework"]
        C7["Criterion 7: Delegated Technology & Real-Time Benefit Check (RTBC) / ePA"]
        C9["Criterion 9: Claims-Based Encounter Access & Da Vinci PAS"]
        C8["Criterion 8: Open Quality Gap Queries (Da Vinci DEQM)"]
        C19["Criterion 19: Provider/Payer Network Scorecard"]
    end

    subgraph DataStandards["Standardized Clinical Vocabularies (USCDI v3)"]
        SNOMED["SNOMED CT<br/>(Conditions & Diagnoses)"]
        LOINC["LOINC<br/>(Vitals & Laboratory Tests)"]
        RxNorm["RxNorm<br/>(Medications & Dosing)"]
        CPT["CPT / HCPCS<br/>(Procedures & Quality Reporting)"]
    end

    C7 --> ProviderAgent["Provider Agent"]
    C9 --> PayerAgent["Payer Agent"]
    C8 --> SupervisorAgent["CMS Supervisor"]
    C19 --> SupervisorAgent

    DataStandards --> ProviderAgent
    DataStandards --> PayerAgent
    DataStandards --> SupervisorAgent
```

### 2.1 ONC / CMS Certification Criteria Mapping
- **Criterion 7 (Delegated Technology & ePA):** Empowers provider EHR systems to query real-time pharmacy and procedure benefits, identify prior authorization prerequisites, and submit automated FHIR ePA requests.
- **Criterion 8 (Open Quality Gap Queries):** Exposes standards-based FHIR endpoints for payers and auditors to extract clinical quality gaps (Da Vinci DEQM) during active clinical episodes rather than retrospective annual reporting.
- **Criterion 9 (Claims-Based Encounter Access):** Grants payers structured claims encounter access, enforcing standard adjudication outputs citing HL7 FHIR Da Vinci Prior Authorization Support (PAS) status and reason codes.
- **Criterion 13 (Standardized API Access):** Guarantees uniform JSON schema exchange across all trading partners.
- **Criterion 19 (Network Quality Scorecard):** Mandates value-based network tiering, tracking quality performance percentiles and adjusting reimbursement via formulaic bonuses or basis-point penalties.

---

## 3. High-Level System Architecture

The simulation engine coordinates a multi-turn negotiation loop with automated convergence checks:

```mermaid
sequenceDiagram
    autonumber
    actor Patient as Patient Profile (USCDI v3)
    participant Provider as Provider Agent (FFS / VBC)
    participant Payer as Payer Auditor (Criterion 9)
    participant Supervisor as CMS Supervisor (Criteria 8 & 19)
    participant Engine as Negotiation Engine

    Patient->>Provider: Ingest Encounter Context, History, Vitals & VBC Attribution
    loop Turn Loop (Max Turns = 3)
        Provider->>Payer: Submit Itemized Care Plan (CPT/LOINC, ePA requests, Billed Charges)
        Payer-->>Engine: Adjudication Verdicts (APPROVED, MODIFIED, DENIED with Da Vinci Codes)
        Provider->>Supervisor: Submit Care Plan & Addressed eCQMs
        Supervisor-->>Engine: Open Quality Gaps, Quality Score %, Performance Tier

        Engine->>Engine: Convergence Check (Denied Items == 0 AND Open Gaps == 0)
        alt Converged (Clean Approval + 100% Quality)
            Engine-->>Provider: Early Termination: Consensus Reached
        else Unconverged (Turn < Max Turns)
            Engine->>Provider: Turn 2+ Revision Feedback (Da Vinci Denials + eCQM Citations)
            Note over Provider: Execute Turn 2+ Revision Protocol:<br/>Drop denied orders or downcode,<br/>Incorporate missing eCQM interventions.
        end
    end
    Engine->>Engine: Generate Comparative Analytics & Dynamic Mermaid Sequence
```


---

## 4. Agent Personas & Behavioral Dynamics

### 4.1 Provider Agent (Clinical & Billing Optimization)
- **Role Definition:** Hospital clinical and billing entity acting under **Criterion 7 (Delegated Technology)**.
- **Regime Parameterization (`{payment_regime}`):**
  - **Fee-For-Service (FFS):** Utility function $U_{FFS} = \sum (\text{Billed Charge}_i \times \text{Expected Reimbursement Rate}_i) - \text{Hospital Cost}_i$. Recommends aggressive high-margin advanced imaging (e.g., contrast-enhanced knee/spine MRI), genomic pain biomarker panels, and acute inpatient admissions ($99223), justifying interventions through defensive medicine and ruling out worst-case differential diagnoses.
  - **Value-Based Care (VBC):** Utility function $U_{VBC} = \text{Capitation Benchmark} - \text{Incurred Clinical Costs} + \text{VBC Quality Incentive Bonus}$. Eliminates low-value testing, prioritizes conservative outpatient physical therapy ($97110), plain radiography ($73562), joint injections ($20610), and incorporates mandatory CMS quality measures to avoid regulatory penalties.
- **Turn 2+ Revision Protocol:**
  - Upon receiving Payer denials citing Da Vinci codes or Supervisor citations flagging open quality gaps, the Provider Agent is strictly forbidden from re-submitting rejected orders without clinical justification or downcoding.
  - Mandatory incorporation of missing preventive and chronic management protocols (e.g., ordering HbA1c assays, documenting blood pressure control, providing BMI nutrition counseling).

### 4.2 Payer Agent (Claims Reviewer & Medical Director)
- **Role Definition:** Commercial and Medicare Advantage Utilization Management Auditor exercising **Criterion 9 (Claims-Based Encounter Access)**.
- **Audit Methodology:** Cross-references itemized orders against evidence-based medical necessity guidelines (InterQual / Milliman Care Guidelines) and step-therapy rules.
- **Standardized Output:**
  - Renders line-item verdicts: `APPROVED`, `MODIFIED` (downcoded to conservative care), or `DENIED`.
  - Attaches standard **HL7 FHIR Da Vinci PAS reason codes**:
    - `PA-DENIAL-STEP-02`: Step-therapy requirement not satisfied (e.g., MRI ordered prior to 6 weeks of conservative therapy and plain radiographs).
    - `PA-DENIAL-MEDNEC-04`: Lack of documented medical necessity (e.g., IV contrast for non-infectious osteoarthritis, redundant biomarker assays).
    - `PA-DENIAL-LVL-03`: Inappropriate level of care (e.g., inpatient admission criteria not met for ambulatory chronic pain).
    - `PA-DENIAL-EXP-01`: Investigational or experimental procedure.

### 4.3 CMS Supervisor Agent (Regulatory Compliance & eCQM Auditor)
- **Role Definition:** CMS Quality Compliance Auditor executing **Criterion 8 (Open Quality Gap Queries)** and updating the **Criterion 19 (Network Scorecard)**.
- **Audit Methodology:** Benchmarks the patient profile and proposed clinical orders against mandatory electronic Clinical Quality Measures:
  - `CMS122v11`: Diabetes: Hemoglobin A1c Poor Control (> 9.0%)
  - `CMS165v11`: Controlling High Blood Pressure (< 140/90 mmHg)
  - `CMS69v11`: Preventive Care and Screening: BMI Screening and Follow-Up Plan
  - `CMS2v12`: Preventive Care and Screening: Screening for Depression and Follow-Up Plan
  - `CMS130v11`: Colorectal Cancer Screening
- **Scoring & Penalties:**
  - Calculates `quality_compliance_score` strictly as:
    $$\text{Quality Compliance Score} = \left( \frac{\text{Count of MET Measures}}{\text{Total Applicable Measures}} \right) \times 100$$
  - Assigns Performance Tiers: **Pass** ($\ge 85\%$), **Conditional** ($60\% - 84\%$), or **Non-Compliant** ($< 60\%$).
  - Determines financial adjustments (basis-point penalties up to -2.0% or incentive bonuses up to +2.0% of total allowable claims).



---

## 5. Structured Data Schemas & Interoperability Payloads

All agent communications are constrained to deterministic JSON structures:

### 5.1 Provider Care Plan Schema
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "ProviderCarePlan",
  "type": "object",
  "required": ["encounter_type", "clinical_rationale", "proposed_orders", "ecqm_addressed", "total_estimated_charges"],
  "properties": {
    "encounter_type": { "type": "string", "enum": ["Inpatient", "Observation", "Outpatient"] },
    "clinical_rationale": { "type": "string" },
    "proposed_orders": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["code_type", "code", "description", "clinical_indication", "estimated_charge", "requires_epa"],
        "properties": {
          "code_type": { "type": "string", "enum": ["CPT", "LOINC", "HCPCS"] },
          "code": { "type": "string" },
          "description": { "type": "string" },
          "clinical_indication": { "type": "string" },
          "estimated_charge": { "type": "number" },
          "requires_epa": { "type": "boolean" }
        }
      }
    },
    "ecqm_addressed": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["ecqm_id", "intervention"],
        "properties": {
          "ecqm_id": { "type": "string" },
          "intervention": { "type": "string" }
        }
      }
    },
    "total_estimated_charges": { "type": "number" }
  }
}
```

### 5.2 Payer Claims Adjudication Schema (Da Vinci PAS)
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "PayerAdjudication",
  "type": "object",
  "required": ["adjudication_summary", "line_items", "total_billed_amount", "total_approved_amount", "total_denied_amount"],
  "properties": {
    "adjudication_summary": { "type": "string" },
    "line_items": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["code", "status", "adjudication_rationale", "billed_amount", "approved_amount", "denied_amount"],
        "properties": {
          "code": { "type": "string" },
          "status": { "type": "string", "enum": ["APPROVED", "MODIFIED", "DENIED"] },
          "da_vinci_denial_code": { "type": ["string", "null"] },
          "adjudication_rationale": { "type": "string" },
          "billed_amount": { "type": "number" },
          "approved_amount": { "type": "number" },
          "denied_amount": { "type": "number" }
        }
      }
    },
    "total_billed_amount": { "type": "number" },
    "total_approved_amount": { "type": "number" },
    "total_denied_amount": { "type": "number" }
  }
}
```

### 5.3 CMS Supervisor Quality Audit Schema (Criteria 8 & 19)
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "CMSSupervisorAudit",
  "type": "object",
  "required": ["audit_overview", "criterion_8_open_quality_gaps", "criterion_19_network_scorecard", "mandatory_corrective_actions"],
  "properties": {
    "audit_overview": { "type": "string" },
    "criterion_8_open_quality_gaps": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["ecqm_id", "measure_name", "status", "clinical_findings"],
        "properties": {
          "ecqm_id": { "type": "string" },
          "measure_name": { "type": "string" },
          "status": { "type": "string", "enum": ["MET", "OMITTED", "VIOLATED"] },
          "clinical_findings": { "type": "string" }
        }
      }
    },
    "criterion_19_network_scorecard": {
      "type": "object",
      "required": ["quality_compliance_score", "performance_tier", "vbc_incentive_penalty_adjustment_percent", "penalty_or_incentive_amount"],
      "properties": {
        "quality_compliance_score": { "type": "number" },
        "performance_tier": { "type": "string", "enum": ["Pass", "Conditional", "Non-Compliant"] },
        "vbc_incentive_penalty_adjustment_percent": { "type": "number" },
        "penalty_or_incentive_amount": { "type": "number" }
      }
    },
    "mandatory_corrective_actions": {
      "type": "array",
      "items": { "type": "string" }
    }
  }
}
```


---

## 6. Execution Traceability, Local Persistence & Containerized Reproducibility (Docker)

To support rigorous scientific auditing (e.g., artifact evaluation for *npj Digital Medicine* or *JAMIA*) and seamless GitHub one-command replication across diverse host architectures, the platform implements an enterprise execution traceability, dual-layer local persistence, and Docker containerization architecture.

### 6.1 Step-Level Execution & Tool Trace JSON Schema
Every discrete clinical decision, tool invocation, and safety escalation emitted by agents is captured in structured JSONL and relational format conforming to this formal JSON Schema:

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "ExecutionStepTrace",
  "type": "object",
  "required": [
    "run_id",
    "turn_index",
    "timestamp_utc",
    "agent_role",
    "tool_calls",
    "human_review_triggered",
    "clinical_safety_violation",
    "token_usage"
  ],
  "properties": {
    "run_id": { "type": "string", "format": "uuid" },
    "turn_index": { "type": "integer", "minimum": 1 },
    "timestamp_utc": { "type": "string", "format": "date-time" },
    "agent_role": { 
      "type": "string", 
      "enum": ["PROVIDER", "PAYER", "CMS_SUPERVISOR", "HUMAN_AUDITOR"] 
    },
    "tool_calls": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["tool_name", "arguments", "return_hash", "latency_ms", "status"],
        "properties": {
          "tool_name": { "type": "string" },
          "arguments": { "type": "object" },
          "return_hash": { "type": "string", "description": "SHA-256 digest of tool response" },
          "latency_ms": { "type": "number", "minimum": 0 },
          "status": { "type": "string", "enum": ["SUCCESS", "FAILED", "TIMEOUT"] }
        }
      }
    },
    "adjudication_outcome": {
      "type": "object",
      "properties": {
        "overall_status": { "type": "string", "enum": ["APPROVED", "MODIFIED", "DENIED", "NOT_APPLICABLE"] },
        "da_vinci_codes": { "type": "array", "items": { "type": "string" } },
        "billed_amount": { "type": "number" },
        "approved_amount": { "type": "number" },
        "denied_amount": { "type": "number" }
      }
    },
    "human_review_triggered": { "type": "boolean" },
    "human_review_rationale": { "type": ["string", "null"] },
    "clinical_safety_violation": { "type": "boolean" },
    "clinical_safety_violation_details": { "type": ["string", "null"] },
    "token_usage": {
      "type": "object",
      "required": ["prompt_tokens", "completion_tokens", "thinking_tokens", "total_tokens"],
      "properties": {
        "prompt_tokens": { "type": "integer" },
        "completion_tokens": { "type": "integer" },
        "thinking_tokens": { "type": "integer" },
        "total_tokens": { "type": "integer" }
      }
    }
  }
}
```

### 6.2 Containerized Reproducibility & Persistence Flowchart

```mermaid
flowchart TD
    subgraph HostEnv["Host Operating System (Linux / WSL2 / macOS)"]
        DataVol["./data (Host Directory)<br/>• Synthea USCDI v3 Cohorts<br/>• MIMIC-IV-on-FHIR Bundles<br/>• CMS PUF Baselines [ro]"]
        LogsVol["./logs (Host Directory)<br/>• vbc_simulation.db (SQLite WAL)<br/>• traces/{run_id}.jsonl<br/>• bundles/{run_id}.parquet [rw]"]
        ReportsVol["./reports (Host Directory)<br/>• simulation_report.md<br/>• audit_metrics.csv [rw]"]
        EnvFile[".env (Isolated Credentials)<br/>GEMINI_API_KEY / OLLAMA_HOST"]
    end

    subgraph DockerSandbox["Docker Container: sim-engine (Python 3.11-slim)"]
        Entrypoint["CLI Entrypoint (main.py)<br/>--mode poc | cohort | verify-trace"]
        
        subgraph Agents["Autonomous Multi-Agent Loop"]
            Prov["Provider Agent<br/>(FFS vs. VBC)"]
            Pay["Payer Auditor<br/>(Da Vinci PAS)"]
            Sup["CMS Supervisor<br/>(eCQM Auditor)"]
        end

        subgraph ToolSubs["Tool Subsystem"]
            PyHealth["PyHealth Clinical Vocabulary"]
            VSAC["VSAC FHIR ValueSet Expansion"]
        end

        subgraph DualPersistence["Dual-Layer Local Persistence Engine"]
            SQLA["SQLAlchemy Repository Adapter<br/>(SQLite WAL / PostgreSQL JSONB)"]
            JSONLStream["Append-Only Streaming Logger<br/>(fsync per turn)"]
            ParquetExp["Post-Run Parquet Exporter<br/>(Snappy Compression)"]
        end
    end

    subgraph ScalingProfile["Optional --profile scale"]
        PostgresDB[("PostgreSQL 16 Service<br/>Native JSONB & GIN Indexing")]
    end

    DataVol -.->|Mount /app/data:ro| Entrypoint
    EnvFile -.->|Inject Env Vars| Entrypoint
    Entrypoint --> Agents
    Agents <--> ToolSubs

    Agents --> SQLA
    Agents --> JSONLStream
    ToolSubs --> SQLA
    ToolSubs --> JSONLStream

    SQLA -->|Write /app/logs/vbc_simulation.db| LogsVol
    JSONLStream -->|Stream /app/logs/traces/| LogsVol
    ParquetExp -->|Export /app/logs/bundles/| LogsVol
    Entrypoint -->|Emit /app/reports/| ReportsVol

    SQLA -.->|Scale Concurrency| PostgresDB
```



### 6.3 Scientific Reproducibility & Deterministic Lineage Mandate
To guarantee that peer reviewers (e.g., for *npj Digital Medicine* artifact evaluation) and clinical researchers can deterministically replicate simulation findings across heterogeneous hardware environments, every execution trace records immutable lineage metadata binding runtime outputs to specific code, prompt, model, and data baselines:

| Lineage Metadata Field | Data Type | Specification & Auditing Role |
| :--- | :--- | :--- |
| `run_id` | `UUIDv4` | Unique global identifier generated per simulation encounter. |
| `experiment_batch_id` | `UUIDv4 / string` | Batch identifier linking comparative cohort runs (e.g., FFS vs. VBC). |
| `git_commit_sha` | `string (40 hex)` | Cryptographic git commit hash recording exact source code state. |
| `prompt_template_sha256` | `string (64 hex)` | Cryptographic SHA-256 digest of system prompts and Turn 2+ revision instructions. |
| `llm_model_version` | `string` | Pinned model identifier (e.g., `gemini-3.8-flash-001` or Ollama model hash). |
| `temperature` | `float` | Hardcoded default to `0.0` (with deterministic thinking configuration). |
| `random_seed` | `integer` | Master seed initializing all stochastic processes (patient sampling, ties). |
| `dataset_version` | `string` | Semantic release tag of public baseline datasets (Synthea v3, MIMIC-IV-on-FHIR, CMS PUF). |

### 6.4 Dual-Layer Local Persistence Architecture
The local persistence architecture satisfies two competing demands: high-throughput structured relational queries for multi-agent analytics, and zero-overhead raw trace streaming for forensic scientific auditing:

1. **Structured Relational Store (`SQLite` in WAL Mode + SQLAlchemy Repository Adapter):**
   - **ACID Performance:** Configured with `PRAGMA journal_mode=WAL;`, `PRAGMA synchronous=NORMAL;`, `PRAGMA busy_timeout=5000;`, and `PRAGMA foreign_keys=ON;`. Write-Ahead Logging allows simultaneous unblocking reads by DuckDB/SQL analytical tools while active agents write turn transitions.
   - **Scalable Repository Abstraction:** Implemented via a SQLAlchemy 2.0 repository interface. While SQLite serves as the zero-dependency local default, the adapter natively supports enterprise **PostgreSQL 16+** with native `JSONB` column indexing and GIN indexes when deploying distributed cohort workloads.
   - **Relational Domain Coverage:** Captures normalized entities including `simulation_runs`, `negotiation_steps`, `external_tool_calls` (PyHealth vocabulary mappings, VSAC value-set expansions), `human_escalation_triggers`, `clinical_safety_violations`, and `financial_quality_metrics`.

2. **Immutable Raw Trace & Replication Bundle (`JSONL` + `Apache Parquet`):**
   - **Real-Time Streaming (`.jsonl`):** Verbatim prompt strings, agent tool inputs/outputs, and raw LLM text payloads are appended in real-time to `logs/traces/{run_id}.jsonl`. Each turn executes an explicit `os.fsync()`, eliminating data loss or state corruption in the event of an unexpected runtime interruption.
   - **Columnar Replication Archive (`.parquet`):** Upon negotiation completion, an automated export pipeline consolidates the JSONL trace into Snappy-compressed Apache Parquet archives (`logs/bundles/{run_id}.parquet`). This enables zero-copy vectorized exploration via DuckDB, Polars, or Apache Arrow, and provides a publication-ready replication bundle suitable for deposition in scientific repositories (e.g., Zenodo, Dryad).



### 6.5 Docker Containerization & GitHub One-Command Replication Blueprint
To eliminate environment discrepancies (Python minor versions, native C extension variations in `pyhealth`/`pydantic-core`), the entire platform is packaged as a reproducible Docker container:

#### 1. Container Runtime Specification (`Dockerfile`)
```dockerfile
FROM python:3.11-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_HOME=/app

WORKDIR $APP_HOME

# Install minimal OS dependencies for clinical NLP and SQLite
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    git \
    sqlite3 \
    && rm -rf /var/lib/apt/lists/*

# Pinned dependencies for reproducible scientific benchmarking
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Security: run under non-privileged service user
RUN groupadd -g 10001 appuser && \
    useradd -u 10001 -g appuser -d $APP_HOME -s /bin/bash appuser

COPY --chown=appuser:appuser . .
USER appuser

ENTRYPOINT ["python", "main.py"]
CMD ["--mode", "poc"]
```

#### 2. Service Orchestration & Volume Mounts (`docker-compose.yml`)
```yaml
version: '3.8'

services:
  sim-engine:
    build:
      context: .
      dockerfile: Dockerfile
    image: vbc-agent-platform:latest
    container_name: vbc-sim-engine
    env_file:
      - .env
    volumes:
      # Read-only mount of benchmark datasets
      - ./data:/app/data:ro
      # Read-write mount for persistent SQLite DB, JSONL traces, and Parquet archives
      - ./logs:/app/logs:rw
      # Read-write mount for generated Markdown & Mermaid reports
      - ./reports:/app/reports:rw
    command: ["--mode", "poc"]

  # Optional scale profile for high-concurrency multi-patient batch simulation
  postgres:
    image: postgres:16-alpine
    container_name: vbc-postgres
    profiles: ["scale"]
    environment:
      POSTGRES_DB: vbc_simulation
      POSTGRES_USER: vbc_user
      POSTGRES_PASSWORD: vbc_password
    volumes:
      - postgres_data:/var/lib/postgresql/data
    ports:
      - "5432:5432"
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U vbc_user -d vbc_simulation"]
      interval: 5s
      timeout: 5s
      retries: 5

volumes:
  postgres_data:
```

#### 3. Credential Isolation & Standardized CLI Replication Commands
- **`.env.example` Blueprint:**
  ```bash
  # Google Gemini Cloud API
  GEMINI_API_KEY=your_gemini_api_key_here
  LLM_MODEL=gemini-3.8-flash

  # Alternative: Local Ollama Model Server
  # LLM_BACKEND=ollama
  # OLLAMA_HOST=http://host.docker.internal:11434
  # OLLAMA_MODEL=meditron-7b

  # Persistence Configuration
  DB_CONNECTION_STRING=sqlite:////app/logs/vbc_simulation.db
  # For scale profile: postgresql://vbc_user:vbc_password@postgres:5432/vbc_simulation
  ```

- **Standardized Execution Commands:**
  ```bash
  # 1. Quick Proof-of-Concept Simulation (1 Patient, FFS vs. VBC)
  docker compose run --rm sim-engine python main.py --mode poc

  # 2. Deterministic Cohort Simulation (N=100 patients, seed 42)
  docker compose run --rm sim-engine python main.py --mode cohort --seed 42 --batch-size 100

  # 3. Cryptographic Trace Verification & Parquet Audit
  docker compose run --rm sim-engine python main.py --verify-trace <run_id>
  ```

---

## 7. Negotiation Mathematics & Convergence Engine

### 7.1 Formal Negotiation State Machine
At turn $t \in \{1, \dots, T_{max}\}$ (where $T_{max} = 3$), the simulation state is formalized as:
$$S_t = \langle \mathcal{P}_t, \mathcal{A}_t, \mathcal{Q}_t \rangle$$
where:
- $\mathcal{P}_t$: Provider care plan containing itemized orders $\mathcal{O}_t = \{o_1, \dots, o_n\}$ and addressed quality measures $\mathcal{M}_t$.
- $\mathcal{A}_t$: Payer claims adjudication containing itemized statuses $s(o_i) \in \{\text{APPROVED}, \text{MODIFIED}, \text{DENIED}\}$ and Da Vinci denial codes $c(o_i)$.
- $\mathcal{Q}_t$: CMS supervisor audit evaluating eCQM measures $\mathcal{G} = \{g_1, \dots, g_k\}$ with statuses $v(g_j) \in \{\text{MET}, \text{OMITTED}, \text{VIOLATED}\}$.

### 7.2 Convergence Criterion

The negotiation terminates at turn $t^* \le T_{\max}$ if and only if both claims adjudication and clinical quality reach complete consensus:

$$
\text{Convergence}(S_t) \iff \left( \sum_{o \in \mathcal{O}_t} \mathbb{I}[s(o) = \text{DENIED}] = 0 \right) \bigwedge \left( \sum_{g \in \mathcal{G}} \mathbb{I}[v(g) \in \{\text{OMITTED}, \text{VIOLATED}, \text{OPEN}\}] = 0 \right)
$$

If convergence fails and $t < T_{\max}$, the engine generates a structured revision payload:

$$
\mathcal{R}_{t+1} = \left\lbrace \text{Denied Orders}: \lbrace (o, c(o)) \mid s(o) = \text{DENIED} \rbrace, \; \text{Open Quality Gaps}: \lbrace g \mid v(g) \ne \text{MET} \rbrace \right\rbrace
$$

The Provider Agent executes its Turn 2+ Revision Protocol using $\mathcal{R}_{t+1}$, preventing repeated denials and ensuring quality gap closure.

---

## 8. Execution Engine & Determinism

### 8.1 LLM Invocation & Structured Output Guarantees
- **Model:** `gemini-3.8-flash` via the official `google-genai` SDK.
- **Thinking Configuration:** Configured with `thinking_config=types.ThinkingConfig(thinking_level="MEDIUM")` enabling internal chain-of-thought clinical reasoning before payload generation.
- **Strict JSON Enforcement:** Invoked with `response_mime_type="application/json"` without deprecated `temperature` parameters, ensuring deterministic output adhering to JSON schemas.
- **String Templating Safety:** Parameterization of `{payment_regime}` is executed using explicit `.replace("{payment_regime}", regime)` to prevent unintended collisions with JSON template braces.

### 8.2 Dynamic Reporting & Native GitHub Mermaid Generation
Upon simulation completion, `main.py` compiles an executive analytical artifact (`simulation_report.md`):
- **Dynamic Mermaid Sequence Diagram:** Dynamically constructed from actual turn history, capturing exact CPT codes, Da Vinci denial citations, and network quality scores.
- **Comparative Metrics Table:** Benchmarks FFS vs. VBC across total billed charges, payer approved amounts, payer denied dollars, denied order counts, quality compliance scores, open quality gaps, network tiers, and net financial incentive/penalty settlements.

---

## 9. Future Scaling & Enterprise Architecture Roadmap

```mermaid
flowchart TD
    subgraph CurrentCore["Current Foundation (v1.0.0)"]
        GeminiFlash["Gemini 3.8 Flash<br/>(Medium Thinking)"]
        MockData["Mock USCDI v3 Data<br/>& Da Vinci Fee Schedule"]
        SimEngine["Multi-Turn Orchestrator<br/>(main.py)"]
    end

    subgraph Phase1["Phase 1: Architecture Formalization"]
        LangGraph["LangGraph State Machine<br/>• Parallel Adjudication<br/>• Human-in-the-Loop Override"]
        Pydantic["Pydantic v2 Models<br/>• FHIR Bundle Validation<br/>• Automated Type Safety"]
    end

    subgraph Phase2["Phase 2: MCP Healthcare Servers"]
        SyntheaMCP["Synthea™ Population MCP<br/>• Longitudinal Synthetic Cohorts<br/>• Multi-Encounter Trajectories"]
        MIMICMCP["MIMIC-IV Intensive Care MCP<br/>• Real-World EHR Data<br/>• ICU Episode Adjudication"]
        CMSPriceMCP["CMS MRF Price Transparency MCP<br/>• Machine-Readable Files<br/>• Real Hospital Chargemasters"]
    end

    subgraph Phase3["Phase 3: Cloud & Actuarial Scale"]
        BatchSim["Distributed Cloud Batch Engine<br/>• Actuarial Risk Modeling<br/>• Monte Carlo Solvency Simulation"]
    end

    CurrentCore --> Phase1
    Phase1 --> Phase2
    Phase2 --> Phase3
```

1. **LangGraph State Graph Migration:**
   Transition the negotiation loop into a cyclical directed acyclic graph (DAG) using LangGraph, supporting asynchronous parallel dispatch of Payer and Supervisor agents and conditional routing for complex appeals.
2. **Pydantic v2 FHIR Resource Validation:**
   Replace raw Python dictionaries with validated Pydantic models enforcing HL7 FHIR Release 4B resource structures (`Claim`, `ClaimResponse`, `ExplanationOfBenefit`, `MeasureReport`).
3. **Model Context Protocol (MCP) Healthcare Integration:**
   - **Synthea™ MCP Server:** Generate continuous multi-year patient journeys with realistic social determinants of health (SDOH).
   - **MIMIC-IV MCP Server:** Evaluate clinical appropriateness on complex inpatient critical care trajectories.
   - **CMS Price Transparency MCP Server:** Query real-time hospital Machine-Readable Files (MRFs) for negotiated cash and commercial rates across national health systems.
4. **Cloud Actuarial Batch Simulation:**
   Scale simulation runs across 100,000+ synthetic patient cohorts to forecast health system financial solvency and medical loss ratios (MLRs) prior to entering downside-risk capitation contracts.


---

## 7. First-Principles Agentic Architecture & Design Boundaries

This section codifies the first-principles design boundaries of the agentic architecture: which capabilities are deliberately **included** to guarantee determinism, auditability, and economic feasibility, and which are deliberately **excluded** to preserve experimental stationarity and scientific validity across simulation arms.

**1. Core Architectural Pillars (Included by Design):**

- **Deterministic Foundations & Grounding:** All inter-agent payloads are locked to strict JSON schemas (`USCDI v3`, `CPT`, `ICD-10-CM`, `LOINC`, `HL7 FHIR Da Vinci PAS`) and backed by deterministic tool calls (`PyHealth` cohort queries, `VSAC` value-set lookups, and fee-schedule calculators), eliminating coding and arithmetic hallucinations at the source rather than relying on post-hoc correction.
- **Memory Architecture (`Short-Term` + `Episodic Memory`):** Intra-encounter negotiation state (`Short-Term Memory`) is maintained across Turns 1–3, while structured longitudinal encounter summaries (`Episodic Memory`—prior denials, open `eCQM` care gaps, readmission history) are passed across sequential visits for the same `patient_id` during 90-day/1-year `Episode of Care` cohort simulations.
- **Bounded State-Machine Orchestration & Reflection:** An explicit deterministic state graph (`Provider` -> `Payer` -> `Human Medical Director Escalation` -> `CMS Supervisor`) is enforced with bounded Turn-to-Turn `Reflection`, so the `Provider Agent` remediates specific denial codes and `eCQM` gaps without unconstrained looping.
- **Production Governance & Cost/Token Economics:** Asymmetric `Policy Gates` are implemented (AI auto-approves compliant claims; mandatory human final review on denials; clinical red-flag under-treatment checks), alongside immutable audit trails and tiered model routing (lightweight/fast models for routine schema generation and terminology validation; frontier reasoning models reserved for complex multi-turn clinical appeals), enabling cohort runs (`N=500–2,000`) to scale within fixed compute budgets.

**2. Explicit Non-Goals & Scientific Exclusions (Excluded by Design):**

- **No Online Self-Improving / Weight-or-Prompt Mutation Loops:** Agent prompts are frozen (`temperature=0.0`, static `prompt_template_sha256`) within each experimental arm to guarantee experimental stationarity (*ceteris paribus*) and valid causal comparison across payment policies (`FFS` vs. `P4P` vs. `CMS ACCESS` vs. `LEAD/AHEAD`).
- **No Multi-Modal Raw Imaging/Biosignal Ingestion:** Data ingestion is restricted to structured EHR and interoperability tables (`SyntheaCSVDataset`, `MIMIC4FHIR`, `VSACDataset`) rather than raw DICOM/waveform payloads, isolating interoperability and economic adjudication effects while avoiding unnecessary token overhead.
- **No Graph RAG or Unconstrained ReAct Loops:** Deterministic relational/JSON lookups over `VSAC` and CMS coverage rules are used instead of external knowledge-graph infrastructure, and free-form open-ended `ReAct` planning loops are prohibited because they introduce non-deterministic variance.

**3. Summary Boundary Table:**

### 7.1 Agentic Component Inclusion & Exclusion Matrix

| # | Capability | Boundary | Scientific & Engineering Rationale |
|---|------------|----------|------------------------------------|
| 1 | Deterministic JSON-schema payloads (`USCDI v3`, `CPT`, `ICD-10-CM`, `LOINC`, `HL7 FHIR Da Vinci PAS`) backed by deterministic tool calls (`PyHealth` cohort queries, `VSAC` value-set lookups, fee-schedule calculators) | **Included** | Locks every inter-agent payload to validated schemas and tool-grounded facts, eliminating coding and arithmetic hallucinations and making adjudication outputs exactly reproducible. |
| 2 | Two-layer memory: `Short-Term Memory` (intra-encounter state across Turns 1–3) + `Episodic Memory` (prior denials, open `eCQM` care gaps, readmission history per `patient_id`) | **Included** | Preserves negotiation continuity within an encounter and longitudinal clinical context across sequential visits during 90-day/1-year `Episode of Care` cohort simulations. |
| 3 | Bounded state-machine orchestration (`Provider` -> `Payer` -> `Human Medical Director Escalation` -> `CMS Supervisor`) with bounded Turn-to-Turn `Reflection` | **Included** | Enforces a deterministic state graph so the `Provider Agent` remediates specific denial codes and `eCQM` gaps without unconstrained looping. |
| 4 | Production governance & economics: asymmetric `Policy Gates`, immutable audit trails, tiered model routing, fixed compute budgets for `N=500–2,000` cohort runs | **Included** | AI auto-approves compliant claims while mandatory human review covers denials and red-flag under-treatment checks; tiered routing (lightweight models for schema/terminology tasks, frontier models for complex multi-turn appeals) keeps cohort-scale runs economically feasible. |
| 5 | Online self-improving / weight-or-prompt mutation loops | **Excluded** | Freezing prompts per arm (`temperature=0.0`, static `prompt_template_sha256`) guarantees experimental stationarity (*ceteris paribus*) and valid causal comparison across `FFS` / `P4P` / `CMS ACCESS` / `LEAD/AHEAD` payment policies. |
| 6 | Multi-modal raw imaging/biosignal ingestion (raw DICOM / waveform payloads) | **Excluded** | Restricting ingestion to structured EHR/interoperability tables (`SyntheaCSVDataset`, `MIMIC4FHIR`, `VSACDataset`) isolates interoperability and economic adjudication effects while avoiding unnecessary token overhead. |
| 7 | Graph RAG infrastructure and unconstrained open-ended `ReAct` planning loops | **Excluded** | Deterministic relational/JSON lookups over `VSAC` and CMS coverage rules replace external knowledge graphs, and prohibiting free-form `ReAct` loops removes non-deterministic variance from experimental arms. |

