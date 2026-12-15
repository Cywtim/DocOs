# DocOS 0.5.3 CLI

Here `D` means the absolute executable path to scripts/docos.py. Paths are explicit. All commands return JSON. Error exit 2, doctor findings exit 1. No network or background process. Set DOCOS_HOME for a separate local registry, otherwise ~/.docos is used.

## Context in 0.5.3

    D context-build --project P keyword --budget 12000 --limit 10
    D context-build --project P --note-id ID --budget 32000
    D context-build --path ./Example
    D context-build --workspace W

Each note exposes evidence_state (unbound, active, retracted or superseded). evidence_history counts prior withdrawals and replacements separately and is empty without history. Only active bindings appear in evidence. Check their issues separately. A nonzero retracted_only candidate count triggers a context reminder even for omitted notes. It does not change status or create a review.

Direct hits are served round-robin across projects before nonmatches. Inspect projects.*.relation_alerts for contradicts and supersedes. Each original edge counts once. Omitted means at least one endpoint is absent from notes. The summary reserves space for counts. Optional relation_hints retain note-to-target direction within the budget and limit. Recover missing endpoints with --note-id in the original scope. Reassess old decisions under current conditions.

Check direct_omitted for missing direct hits. Budget-skipped hits can appear in deferred, a bounded list of pointers with project, id, optional title, body_bytes and reason. Use --note-id in the same scope instead of a keyword to retrieve the current active note. Allow extra space for metadata. If no direct hit or pointer fits, increase the budget. Project and root omitted_by counts separate budget skips, limit exclusions and known unavailable items. Inspect root state if counts are unknown.

Cache only. Limit applies separately to notes and file hints. Budget counts the complete UTF-8 JSON line including newline. Direct literal hits expand one hop. Active goals and constraints are reminders even without a hit. Check incomplete, projects.*.omitted, reminders_omitted, related_omitted and each root before drawing conclusions. An entire note can be skipped. Inspect attention_required and note-level review and evidence even on exit 0. Exit 1 suppresses notes for impaired projects. Exit 2 includes an insufficient summary budget. Use context for legacy character limits and explicit external refresh.

## Decision integrity in 0.4.5

    D proposals diff --project P NEW_ID --supersede OLD_DECISION_ID --refresh
    D proposals approve --project P NEW_ID --supersede OLD_DECISION_ID --token TOKEN --author WHO --reason WHY
    D decisions archive --project P OLD_DECISION_ID --author WHO --reason WHY

Use decisions list assessment keyed by decision ID. Check lifecycle first. Archived and superseded decisions are historical only. Active approvals can be current, stale, invalidated, unknown or legacy_unverified. All except current require attention and fail strict checks. Refresh authorized sources before drawing conclusions. Source verification remains metadata-only. Recheck upstream blockers and request a new diff after review. Approval tokens bind the dependency fingerprint and the chosen predecessor. Never assume a historical approval remains applicable. Batch confirmation rechecks all supplied tokens before writing. Other editors can still race the final check.

## Approval and review in 0.4.4

    D proposals diff --project P ID [--refresh]
    D proposals approve --project P ID --token TOKEN --author WHO --reason WHY
    D decisions list --project P [--note NOTE] [--proposal ID] [--limit 50]
    D review --project P --summary
    D reviewed --project P NOTE TOKEN --also NOTE2 TOKEN2 --author WHO --reason WHY

Read blockers before approving. A missing legacy baseline cannot be reconstructed after an edit. Approval refreshes indexed sources and binds the reviewed snapshot. Concurrent alternatives on the same field and revision become conflicts. Approval never writes the note. New proposal records retain a copy of the original field. Batch review checks all supplied tokens before saving a single record. Use review --history for batches. Older clients may mark new governance records incomplete. Upgrade before acting. Status backlog counts open proposals, including conflicts, and their rolling seven-day change.

## Governance checks in 0.4.3

    D status --project P [--strict]
    D doctor --project P --governance [--strict]

Check attention_required and attention_reasons even on exit 0. Integrity covers unreadable notes, damaged governance records and orphan references. Both modes exit 1 for integrity failures, unavailable indexed roots or unhealthy evidence. Strict mode additionally exits 1 for review tasks, conflicts and stale proposal sources. Ordinary pending proposals alone pass. Evidence verification uses metadata only. DOCOS_LOCK_TIMEOUT sets nonnegative seconds per lock attempt (default 60, zero for immediate failure). On timeout, exit 2 identifies the lock. Retry after the current operation finishes.

## Evidence health added in 0.4.2

Use D evidence list --project NAME to see health_issues for each binding and review_status for its note (required, reviewed, not_required). Acknowledgement preserves the binding. The status and governance doctor summaries exit 1 while unhealthy_evidence is positive. evidence_health counts valid bindings and overlapping issue categories (missing, unknown, detached, stale, expired, not_yet_valid, claim_changed). Use unhealthy_evidence for the distinct count. After an interrupted scan, restore access and run D review --project NAME --refresh before relying on cached results.

## Consistency checks added in 0.4.1

    D status --project NAME
    D doctor --governance --project NAME
    D status --path PATH

Read summaries from cached observations. Exit 1 indicates findings or incomplete data. Check damaged, incomplete, unavailable_roots, orphan_records, review_required and stale_proposals. Do not write governance decisions until damaged records are restored. Use review --refresh with authorized sources after reconnecting. Only recorded changes advance generation. Keep .docos/observations with the project. Review tokens from 0.4.0 may need revalidation.

## Governance added in 0.4.0

Use --project P below or replace it with --path PATH for embedded notes. Adding indexed sources requires an external project. NOTE, A, B and REV come from context results (meta.id and revision). ID is a governance record ID. TOKEN comes from review items.

    D evidence add --project P NOTE ROOT:PATH --author WHO --reason WHY
    D evidence list --project P [--note NOTE] [--refresh] [--history]
    D evidence retract --project P ID --author WHO --reason WHY
    D evidence supersede --project P OLD_ID NEW_ID --author WHO --reason WHY
    D relate --project P A supports B --author WHO --reason WHY
    D relations --project P [--history]
    D impact --project P NOTE
    D review --project P [--refresh] [--history] [--limit 10]
    D reviewed --project P NOTE TOKEN --author WHO --reason WHY
    D retract --project P ID --author WHO --reason WHY
    D propose --project P NOTE DRAFT --base-revision REV --author WHO --reason WHY [--field body] [--priority high] [--source ROOT:PATH]
    D proposals list --project P [--history] [--limit 10]
    D proposals show --project P ID
    D proposals reject --project P ID --author WHO --reason WHY

Evidence add supports --observed-at, --valid-from and --valid-until (ISO 8601 with offset). Relations are supports, contradicts, constrains, supersedes, depends_on, derived_from, references and responds_to. Only direct dependencies trigger review. Impact reports indirect dependencies separately. Reviews use cached metadata unless explicitly refreshed. Reviewed rechecks indexed sources before recording the decision. A review never edits evidence or formal notes. Version 0.4.3 also accepts embedded evidence IDs. Get current IDs from evidence list. Supersede refreshes authorized indexed roots and requires a healthy active replacement on the same note. Historical decisions are visible with --history. Older clients cannot interpret embedded retirements. Drafts are grouped by note and field, not merged. Conflicts indicate a changed or missing base. Decisions are declarations, not authenticated permissions. Back up .docos/governance with the project.

## Harness adapters

    D adapter list
    D adapter detect [NAME]
    D adapter doctor [NAME]
    D adapter verify NAME
    D adapter install NAME [--mode copy|symlink]
    D adapter update NAME
    D adapter update --all
    D adapter uninstall NAME

Use the original CLI for mutations. Only change named entries on request. Local checks cannot verify discovery or permissions inside a harness. Report conflicts and preserve modified copies. Exit 1 indicates adapter findings or failed operations. Inspect each result for batch operations.

## External projects

    D attach PATH --name NAME [--as main]
    D create NAME --virtual
    D root add NAME PATH --as ALIAS [--exclude GLOB] [--max-depth N]
    D root list NAME
    D scan NAME --dry-run [--root ALIAS]
    D index NAME --level 1 [--root ALIAS]
    D diff NAME [--root ALIAS]
    D refresh NAME [--root ALIAS]
    D context --project NAME [--cached]
    D search QUERY --project NAME
    D capture --project NAME judgment TITLE BODY --source ALIAS:RELATIVE_PATH
    D root rebind NAME ALIAS PATH
    D root remove NAME ALIAS
    D detach NAME

Use absolute paths or shell-expanded paths. Attach creates and registers an external project. Index opts selected bindings into refresh. Only index metadata, never follow child symlinks. Scan previews changes without opting in. Context refreshes indexed roots unless cached. Workspace and search use cached file lists. Inspect sources, last_success, file_matches, files and source_status alongside note results. Unavailable roots retain prior snapshots. Rebinding a different filesystem identity requires fresh indexing. Detach removes bindings while retaining the vault. Use doctor --project NAME for note checks.

Scans time out per root after 60 seconds by default (DOCOS_SCAN_TIMEOUT, seconds). Treat unavailable or damaged indexes as uncertain. Report recovered_backup when a damaged cache was rebuilt. If a previously populated root appears empty, verify the mount and actual deletion before confirming with index NAME --root ALIAS. Do not accept an empty remote root automatically.

## Embedded projects

    D init PATH [--existing] [--profile minimal|software|research|knowledge|personal]
    D register ALIAS PATH
    D capture PATH judgment TITLE BODY [--link LOCAL_ID]
    D search QUERY --path PATH [--history]
    D context --path PATH [--limit 10] [--budget 6000]
    D doctor --path PATH

Init is idempotent. Existing mode creates only .docos/project.json. Capture creates DocOSNotes/Notes on demand. Other folders via --folder are Methods and Records (research), Decisions and Tasks (software), Sources (knowledge), Goals and Records (personal). Never auto-scan existing material. For a requested import, read only selected material and capture a summary with a source reference. Use a new project ID for independent forks. Re-register a relocated project using the same alias, then recreate workspaces.

Types are intention, fact, judgment, action, constraint, composite. Files have UTF-8 Markdown bodies and a JSON mapping between YAML front matter fences (JSON subset of YAML only). Keep IDs stable when renaming. Use a text editor for body changes. Back up before manual edits. Unknown metadata fields survive CLI edits. Rebuild the in-memory index on each read. Search is literal, case-insensitive. Budget counts body characters only. Use --history for archived notes. Cross-project links are not followed.

## Temporary read-only scope

    D workspace create NAME A B --hours 24
    D workspace inspect NAME
    D workspace add NAME C
    D context QUERY --workspace NAME
    D search QUERY --workspace NAME
    D workspace remove NAME C
    D workspace close NAME

Only named aliases participate. No writes through a workspace. Expiry is checked on access, not by a timer. Close also removes the local descriptor. Registration remains. No shared copies or vector cache. Closing does not cancel an already running read. Never assume that closing a scope purges a model's memory.

## Local changes and restoration

    D link PATH SOURCE_ID CURRENT_REVISION TARGET_ID
    D archive PATH ID CURRENT_REVISION
    D restore PATH ID CURRENT_REVISION BACKUP_HASH

Use exact revisions from search/context. To replace a decision, record its successor with --link OLD_ID and verify it before archiving the old one. If interrupted, report both versions for review. Every mutation of an existing note returns the previous content hash as backup and the new revision. Backups live under .docos/backups. They may contain sensitive historical content. Do not publish these folders. Local file locks coordinate DocOS writers on the same machine, not concurrent external editors or sync tools. Single-file edits are atomic, multiple edits are not a transaction. Restore is single-note only. Retain independent backups for device loss.
