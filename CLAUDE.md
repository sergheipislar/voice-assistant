# voice-assistant

Control the PC by voice, without keyboard or mouse. Stage 1 (typing by voice into the focused window) is being built.

- Decisions: `_bmad-output/forge/voice-pc-control/forged-idea.md` (four stages, build order, safety, what was
  rejected). The raw idea is in `_bmad-output/planning-artifacts/idea-voice-assistant.md`.
- Stage 1: `_bmad-output/specs/spec-voice-typing/SPEC.md`, build order in `stories.yaml` beside it, built on Ubuntu,
  then tried on Windows. Architecture:
  `_bmad-output/planning-artifacts/architecture/architecture-voice-assistant-2026-11-29/ARCHITECTURE-SPINE.md`.
- Sister project: `~/projects/my/voice-chat`, a working voice push-to-talk web app for talking to a Claude Code
  session in a chosen folder. Its parts may be reused here. Read it when a question touches speech, voices,
  approvals or phone access; don't copy its decisions without checking they fit.

## Working with Serghei

- Plain language: no abbreviations or shorthand on their own in explanations. Say what the thing is.
- Bring up decisions one topic at a time, with a worked example.
- Before building anything, explain it as a short simple proposal (what changes, which files, what is left out)
  and wait for his OK; he may change course.
- Default git branch is `master`. Leave changes uncommitted until he has reviewed them.
- Flow docs: `docs/flows/` has one markdown file per feature area, with Mermaid diagrams of the calls and events
  between objects. Each story that changes a flow adds or updates its file, as a task in the story's spec. Update
  files in place so they describe the current code, not its history. The first file comes with story 2.
- Readability rules: `.claude/rules/readability.md`. The tool checks in pre-commit (`uv run pre-commit run
  --all-files`) enforce part of them. The rest is enforced by review.
