# DocOS 0.1 CLI

Here `D` means the absolute executable path to scripts/docos.py. Paths are explicit. All commands return JSON. Error exit 2, doctor findings exit 1. No network or background process. Set DOCOS_HOME for a separate local registry, otherwise ~/.docos is used.

## Projects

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
