# voice-assistant

Control the PC by voice, without keyboard or mouse. The idea is forged; nothing is built yet.

- Decisions: `_bmad-output/forge/voice-pc-control/forged-idea.md` (four stages, build order, safety, what was
  rejected). The raw idea is in `_bmad-output/planning-artifacts/idea-voice-assistant.md`.
- Next step: the spec for stage 1 (typing by voice into the focused window), built on Ubuntu, then tried on Windows.
- Sister project: `~/projects/my/voice-chat`, a working voice push-to-talk web app for talking to a Claude Code
  session in a chosen folder. Its parts may be reused here. Read it when a question touches speech, voices,
  approvals or phone access; don't copy its decisions without checking they fit.

## Working with Serghei

- Plain language: no abbreviations or shorthand on their own in explanations. Say what the thing is.
- Bring up decisions one topic at a time, with a worked example.
- Before building anything, explain it as a short simple proposal (what changes, which files, what is left out)
  and wait for his OK; he may change course.
- Default git branch is `master`. Leave changes uncommitted until he has reviewed them.
