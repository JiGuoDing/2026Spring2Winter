# Session Handoff: {{Project or task name}}

> {{One-sentence statement that tells the next agent what to continue and why.}}

| Field | Value |
|---|---|
| Generated | {{YYYY-MM-DD HH:mm, time zone}} |
| Source agent / session | {{Tool, thread, session, or conversation identifier}} |
| Handoff scope | {{Session only / Session plus project state / Full project}} |
| Project root | {{Repository-relative or machine-specific path}} |
| Repository state | {{Branch, commit, worktree; clean or list dirty files}} |
| Target environment | {{Same machine / new machine / another agent / unknown}} |
| Document completeness | {{Complete / Complete with listed gaps}} |

## 1. 60-second continuation brief

- **Objective:** {{What must ultimately be achieved}}
- **Definition of done:** {{Observable acceptance criteria}}
- **Current state:** {{Verified present state}}
- **Next move:** {{First unblocked action}}
- **Main uncertainty:** {{Highest-impact unresolved item}}
- **Must preserve:** {{Constraints or decisions that prevent rework}}

## 2. User intent and boundaries

### Goal

{{Detailed statement of the user's intent, desired outcome, and intended use.}}

### Deliverables

| ID | Deliverable | Required form | Acceptance criteria | Status |
|---|---|---|---|---|
| D-01 | {{Deliverable}} | {{File, analysis, implementation, decision, etc.}} | {{How completion is verified}} | {{Pending / In progress / Done / Reopened}} |

### Scope

- **Included:** {{Work explicitly authorized}}
- **Excluded:** {{Explicitly deferred or outside scope}}
- **Constraints:** {{Time, budget, hardware, compatibility, policy, dependencies}}
- **Success priorities:** {{What dominates when tradeoffs arise}}

### User preferences and decision-critical wording

| ID | Preference or quotation | Why it matters | Source |
|---|---|---|---|
| U-01 | {{Short exact quotation or precise paraphrase}} | {{Effect on execution or acceptance}} | {{Message, file, or section}} |

## 3. Decision record

| ID | Status | Decision or fact | Rationale and evidence | Consequence | Source |
|---|---|---|---|---|---|
| K-01 | {{Confirmed / Proposed / Assumption / Superseded / Rejected / Unknown}} | {{One decision or fact per row}} | {{Why it was chosen or how it was verified}} | {{What changes because of it}} | {{User, file, command, result}} |

Expand only major decisions when the table cannot hold the necessary reasoning:

### {{Decision title}}

- **Status:** {{Decision status}}
- **Decision:** {{Exact decision}}
- **Evidence:** {{Facts, measurements, sources, or user statements}}
- **Alternatives considered:** {{Options and tradeoffs}}
- **Consequences:** {{Rules, dependencies, migration needs, or future constraints}}
- **Revisit condition:** {{Only the concrete condition that would reopen this decision}}

## 4. Current state

### Completed work

| ID | Work | Output | Verification | Status |
|---|---|---|---|---|
| W-01 | {{Change, analysis, experiment, or writing completed}} | {{Artifact or result}} | {{Command, review, test, or evidence}} | {{Verified / Claimed but unverified}} |

### Current implementation and workspace state

- **Verified at:** {{Timestamp}}
- **Repository:** {{Branch}} at {{Commit}}; {{clean / dirty paths}}
- **Running services or jobs:** {{Names, endpoints, process IDs, or none}}
- **Build / test status:** {{Command and result}}
- **Known incomplete areas:** {{Areas and exact state}}

### Evidence and experiment results

{{Include this section when the project depends on data, experiments, benchmarks, or measured behavior. Keep raw outputs in linked files.}}

| ID | Question | Setup or comparison | Result | Interpretation status | Evidence |
|---|---|---|---|---|---|
| E-01 | {{Question tested}} | {{Dataset, configuration, baseline}} | {{Metric and value}} | {{Supported / Not supported / Inconclusive / Not yet analyzed}} | {{Path or command}} |

## 5. Alternatives, rejected paths, and superseded decisions

| ID | Option | Status | Reason | Conditions that would justify revisiting |
|---|---|---|---|---|
| A-01 | {{Option}} | {{Rejected / Superseded / Deferred}} | {{Evidence or user decision}} | {{Concrete trigger}} |

## 6. Artifacts and source map

| ID | Artifact or source | Role | Location | Authority | Last verified |
|---|---|---|---|---|---|
| S-01 | {{Document, code area, dataset, output, dashboard, issue, URL}} | {{Authoritative / supporting / generated / external}} | {{Repository-relative path or URL}} | {{User decision / current code / measured evidence / reference only}} | {{Timestamp or unknown}} |

Path rules:

- Repository files use repository-relative paths.
- External items use stable URLs or IDs.
- Machine-specific absolute paths are explicitly labeled and paired with the closest portable identifier.

## 7. Environment and reproduction

| Item | Value |
|---|---|
| Operating system | {{OS and relevant architecture}} |
| Runtime / compiler / application versions | {{Exact versions}} |
| Package or dependency state | {{Lockfile, environment, container, or toolchain}} |
| Required services | {{Services, endpoints, models, credentials referenced by key name only}} |
| Setup commands | {{Commands needed before continuing}} |
| Run / build / test commands | {{Commands and expected outcomes}} |
| Machine-specific caveats | {{Drive letters, hardware, local paths, licenses, or network assumptions}} |

Never place secret values in this table. Use variable names such as `API_KEY` or secret-manager entry names.

## 8. Open issues, conflicts, and evidence gaps

| ID | Type | Issue | Evidence | Blocking? | Resolution needed |
|---|---|---|---|---|---|
| O-01 | {{Unknown / Conflict / Risk / Verification gap / User decision}} | {{Precise description}} | {{What is known and what conflicts}} | {{Yes / No}} | {{Question or action}} |

Record source conflicts explicitly. Do not silently merge them.

## 9. Next actions

| Order | Action | Expected output | Acceptance test | Dependencies | Suggested owner | Status |
|---:|---|---|---|---|---|---|
| 1 | {{Smallest executable next step}} | {{File, result, decision}} | {{Observable completion condition}} | {{Inputs or prior actions}} | {{Agent / user}} | {{Ready / Blocked / Optional}} |

## 10. Continuation prompt

```text
Read the complete handoff at {{path}} before acting.

Treat these decisions as settled unless direct evidence conflicts with them:
- {{confirmed decision 1}}
- {{confirmed decision 2}}

Inspect these authoritative sources first:
- {{path or URL}}
- {{path or URL}}

Start with next action {{order}}: {{action}}.
Produce {{expected output}} and verify it against: {{acceptance criteria}}.
Do not repeat rejected option {{ID}} unless the recorded revisit condition occurs.
Report what changed, verification evidence, remaining gaps, and the next unblocked action.
```

## 11. Priority confirmations

| Priority | Question or missing fact | Why it blocks or changes work | Safe default until confirmed |
|---:|---|---|---|
| 1 | {{Highest-impact confirmation}} | {{Impact}} | {{Default or `None`}} |

## 12. Session topic coverage

| Topic discussed | Outcome | Handoff location |
|---|---|---|
| {{Substantive topic}} | {{Decision / proposal / rejection / no decision / open issue}} | {{Section and ID}} |

Every substantive topic from the source session must appear here or be represented directly in a preceding section.