# Multi-Agent Value-Based Care (VBC) Simulation Platform

An autonomous, multi-turn clinical negotiation sandbox benchmarking hospital billing behavior, payer claims adjudication, and CMS quality compliance under **Fee-For-Service (FFS)** versus **Value-Based Care (VBC / Quality-Weighted Pay-for-Performance)** payment regimes.

The platform is a multi-agent simulation engine combining deterministic Python financial/quality calculations with LLM clinical reasoning. It is schema-aligned with **HL7® FHIR® Da Vinci Implementation Guides** (Prior Authorization Support [PAS] and Data Exchange for Quality Measures [DEQM])—simulating synthetic multi-turn interactions rather than hosting a live FHIR API server. Its operational rules and agent personas reflect distinct federal authorities and interoperability initiatives:
- **CMS Interoperability and Prior Authorization Final Rule (`CMS-0057-F`)**: Federal mandates enforcing electronic prior authorization (ePA) integration, standardized machine-readable denial reason codes, and binding decision turnarounds.
- **Voluntary 2026 CMS Interoperability Framework Criteria**: Architectural alignment with Criterion 7 (Delegated Technology & ePA), Criterion 8 (Open Quality Gap Queries via DEQM), Criterion 9 (Claims-Based Encounter Access), Criterion 13 (Price Transparency Machine-Readable Files), and Criterion 19 (Provider/Payer Network Scorecard).
- **ONC Health Data, Technology, and Interoperability Regulations (`HTI-1` and `HTI-4`)**: Federal standards establishing clinical data baselines (USCDI v3), decision support / algorithm transparency, and standardized electronic health data exchange.

---

## 🏛️ Regulatory & Interoperability Architecture

```mermaid
flowchart TD
    subgraph InputData["1. Standardized Clinical Input (USCDI v3)"]
        Patient["Patient Case Profile<br/>• SNOMED CT: Conditions<br/>• LOINC: Vitals & Labs<br/>• RxNorm: Active Meds"]
        FeeSched["Fee Schedule & Pricing<br/>• Billed vs. Allowed Charges<br/>• Prior Auth Requirements<br/>• Da Vinci PAS Denial Codes"]
        QGaps["CMS Open Quality Gaps<br/>• eCQMs: CMS122, CMS165, CMS69<br/>• Quality Penalty/Bonus Weights"]
    end

    subgraph AgentLoop["2. Multi-Turn Autonomous Negotiation Loop"]
        Provider["Provider Agent (Hospital Clinical/Billing)<br/>• 2026 Criterion 7: Delegated Tech & ePA<br/>• Parameterized: FFS vs. VBC Regime<br/>• Turn 2+ Revision Protocol"]
        Payer["Payer Agent (Utilization Management Auditor)<br/>• 2026 Criterion 9: Claims-Based Encounter Access<br/>• InterQual / Milliman Medical Necessity<br/>• Da Vinci PAS Denial Reason Codes"]
        Supervisor["CMS Supervisor Agent (Regulatory Compliance)<br/>• 2026 Criterion 8: Open Quality Gap Queries<br/>• 2026 Criterion 19: Network Scorecard & Penalties<br/>• Mandatory eCQM Audit"]
        
        Check{"Convergence Check<br/>• 0 Payer Denials?<br/>• 100% eCQM Compliance?"}
    end

    subgraph OutputReport["3. Comparative Analytic Reports"]
        Report["simulation_report.md<br/>• Dynamic Mermaid Sequence Diagram<br/>• Executive FFS vs. VBC Metric Table<br/>• Turn-by-Turn Structured JSON Payloads"]
    end

    Patient --> Provider
    FeeSched --> Provider
    FeeSched --> Payer
    QGaps --> Supervisor

    Provider -- "Itemized CPT/LOINC Care Plan" --> Payer
    Provider -- "Documented Interventions" --> Supervisor
    Payer -- "Adjudication Verdicts" --> Supervisor

    Payer --> Check
    Supervisor --> Check

    Check -- "No: Denials or Open Gaps Exist<br/>Turn 2+ Feedback (Da Vinci Codes & eCQM Citations)" --> Provider
    Check -- "Yes (or Max Turns Reached)" --> Report
```

---

## 🤖 Agent Roles & CMS Criterion Mapping

| Agent Role | 2026 CMS Criterion & Standard | Core Responsibilities & Behavioral Profile |
| :--- | :--- | :--- |
| **Provider Agent** | **Criterion 7**: Delegated Technology & Real-Time Benefit Check (RTBC) / ePA | • Parameterized by `{payment_regime}` (`FFS` vs. `VBC`).<br/>• Under **FFS**: Maximizes billable tests, bed occupancy, and high-margin imaging using defensive medicine rationales.<br/>• Under **VBC**: Eliminates low-value testing, avoids hospitalizations, prioritizes preventive care.<br/>• **Turn 2+ Revision Protocol**: Remediates denials without repeating rejected orders. |
| **Payer Agent** | **Criterion 9**: Claims-Based Encounter Access & HL7 FHIR Da Vinci PAS | • Audits proposed orders against InterQual/Milliman evidence-based necessity guidelines.<br/>• Emits line-item verdicts: `APPROVED`, `MODIFIED` (downcoded), or `DENIED`.<br/>• Attaches standardized HL7 FHIR Da Vinci denial reason codes (e.g., `PA-DENIAL-STEP-02`, `PA-DENIAL-MEDNEC-04`, `PA-DENIAL-LVL-03`). |
| **CMS Supervisor** | **Criterion 8**: Open Quality Gap Queries & **Criterion 19**: Network Scorecard | • Audits clinical documentation against mandatory eCQMs (`CMS122v11`, `CMS165v11`, `CMS69v11`, `CMS2v12`, `CMS130v11`).<br/>• Flags omitted preventive care or chronic disease protocols.<br/>• Calculates compliance score %, assigns Performance Tier, and computes value-based bonus/penalty dollars. |


---

## 📂 Repository Structure

```text
.
├── prompts.py                 # Core agent system prompts parameterized for payment regimes & 2026 CMS criteria
├── mock_data.py               # USCDI v3 synthetic patient profile, chargemaster fee schedule, & open eCQM gaps
├── main.py                    # Multi-turn negotiation orchestrator, JSON client enforcement, & report generator
├── test_api.py                # Smoke test for Gemini 3.8 Flash API connection
├── simulation_report.md       # Output artifact containing dynamic Mermaid sequence diagram & FFS vs. VBC analytics
├── BUILD_LOG.md               # Step-by-step audit log of workspace changes
├── .clinerules/
│   └── build-logging.md       # Workspace build logging policy
├── .gitignore                 # Excludes venv, .env, and caches
└── README.md                  # Project overview, architecture diagrams, and quickstart documentation
```

---

## 🚀 Quickstart Setup & Execution

### 1. Prerequisites
- Python 3.10+
- Google Gemini API Key (`gemini-3.8-flash`)

### 2. Environment Setup
```bash
# Clone the repository and enter the directory
cd vbc-agent-platform

# Create and activate virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install google-genai python-dotenv
```

### 3. Configure API Credentials
Create a `.env` file in the root directory:
```bash
echo "GEMINI_API_KEY=your_gemini_api_key_here" > .env
```

### 4. Verify Connection & Run Simulation
```bash
# Verify API connection
python test_api.py

# Execute dual-regime simulation (FFS vs. VBC)
python main.py
```
Upon completion, review the generated `simulation_report.md` for the turn-by-turn negotiation trail and comparative analytics.

---

## 🔮 Future Scaling Roadmap

- **LangGraph State Graph**: Migrate negotiation loops to formal state machines with conditional routing, parallel payer/supervisor execution, and human-in-the-loop (HITL) overrides.
- **Pydantic v2 Schema Validation**: Replace dictionary parsing with strict Pydantic models for FHIR resource structures (`Bundle`, `Claim`, `ClaimResponse`, `MeasureReport`).
- **Model Context Protocol (MCP) Healthcare Servers**:
  - Connect live **Synthea™** population engines for dynamic multi-patient cohorts.
  - Integrate **MIMIC-IV** clinical datasets for intensive care episode simulation.
  - Query live **CMS Price Transparency Machine-Readable Files (MRFs)** for actual hospital chargemaster pricing.
- **Cloud Batch Simulation**: Distributed evaluations across thousands of synthetic patient journeys to model health system financial solvency under capitation transitions.

