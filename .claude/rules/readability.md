# Readability rules (a human must review every line)

Serghei reviews every change himself. If he can't follow the code, he can't review it, so readability is
a review criterion. These rules apply to every session and every build or review agent.

## Scope

- Write the simplest code that solves the stated problem. Don't add a new class, protocol (interface),
  factory, service layer, wrapper or config file unless asked, or unless the same logic already exists
  in 3+ places. Ports required by the architecture are allowed.
- No code in advance: build only what the current story needs. Don't add checks, options, messages,
  events, ports or settings for things that don't exist yet. Prefer the standard library and built-in
  features of pydantic over custom code.
- Follow the patterns already in this codebase. Before adding a new structure, find how a similar
  feature is done here and copy that shape.
- Keep diffs small: change only what the task needs, no drive-by refactors.
- Keep all existing behavior. "Simple" never means removing features or edge cases the code
  already handles.
- Follow the dependency direction in ARCHITECTURE-SPINE.md (AD-1): the core imports no adapter and no
  `main`; `adapters/ubuntu` and `adapters/windows` never import each other; `adapters/shared` imports
  neither of them; only `main.py` picks and wires adapters. import-linter enforces this.

## Functions and statements

- Functions: max ~30 lines, one job, max 3 levels of nesting. Use early returns instead of nested
  if/else.
- At most 4 positional parameters and 6 in total (`self` not counted). Beyond that, group them in a small
  dataclass / pydantic model.
- One statement does one thing. Put a long expression or a call result in a named variable before
  looping over it or passing it on.
- Comprehensions: one `for` and at most one `if`. Anything more becomes a plain loop. No comprehension
  nested inside a function call inside another comprehension.
- Lines under ~120 characters.
- No copy-pasted blocks: a loop or block repeated 3 times becomes one small helper.

## Threads (core loop and adapters)

- Core state is read and written only on the core loop thread (AD-2). Nothing else touches it, so the
  core has no locks. Other threads reach the core only by putting a message on the inbox.
- A port call from the core hands off work and returns at once with nothing. Its answer comes back
  later as an inbox message. Never wait for a result inside the core.
- Messages and events are frozen dataclasses. Never pass a mutable object from one thread to another.
- Each listener reads its events from its own queue on its own thread (AD-3), never on the core thread.
  A listener never changes core state; to act, it posts to the inbox.
- Every thread is created in one named statement with a `name=`, and is a daemon thread (AD-10). No
  thread started inside a larger expression.
- Only the main thread calls Tkinter (AD-10).
- A lock or condition inside an adapter guards only that adapter's own state, and stays inside one class.
- Tests never sleep or wait on real time: move the test clock forward, then let the core handle the
  messages already on the inbox. Only the real clock's own test waits briefly.

## Types

- Type hints on every function signature. mypy runs in strict mode.
- Structured data is a frozen `dataclass` (inbox messages, outgoing events) or a pydantic model (the
  settings, read at the boundary). No loose `dict[str, Any]` passed between modules.
- A shape is defined once and imported, never written out twice.

## Names

- Names say what the thing is in domain terms: `recording_number`, `focused_window`, `typed_text`,
  not `data`, `items`, `tmp`, `result` or `res`.
- Booleans read as questions: `is_recording`, `has_unsent_delivery()`.
- No abbreviations a reader has to decode (`msg`, `cfg`, `ctx`, `evt`). Names fixed by the spine keep
  their spelling: messages and events (`KeyDown`, `TimerFired`, `RecordingStarted`) and ports
  (`ClockPort`).
- An id is named as an id: `window` is the object, `window_id` is its id.

## Comments and docstrings

- Comments explain *why* (a system quirk, an X11 or Windows workaround), never *what*. No comment that
  restates the next line.
- A good name replaces a comment. If the function name and parameters already say it, write no
  docstring; rename before explaining.
- A rule that lives in the architecture is not copied into a comment. The comment points to it
  (`# Stale firings are ignored: AD-7`). Two copies drift apart. Only a surprising step keeps its own
  line beside the code that does it.
- Module/class docstring: one or two sentences on why it exists, plus the AD-n reference if it implements
  one. Function docstring: only when the name does not say it.
- Tests: the test name is the description (`test_rescheduled_timer_fires_only_once`); no comment repeats
  it. Table-driven tests (`pytest.mark.parametrize`) with readable ids.

## Defensive code

- No defensive code for impossible states. Validate at the boundary (the settings file with
  `extra="forbid"`, what an adapter reads from the system), then trust the data inside.
