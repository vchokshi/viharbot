# Mission Control session logic

Status: **library and tests only** (issue #304, under Epic #301). `src/viharbot/mission_control/` is imported by nothing in the running application: no route, no SSE endpoint, no authentication, no storage, no model call and no agent invocation. It is the deterministic core a later change can wire up.

## What it implements (founder decisions, 2026-11-10)

* **Founder only.** Only a `Role.FOUNDER` actor can start a session, extend, pause, resume, join, leave, end, address agents, or read events and state. Anyone else, including Charlie and every other agent, is refused with `not_founder`. Nothing starts a session on its own; there is no social-session path for an agent. Who counts as the founder is decided by the caller's authentication (IAM epic #338), never by a message.
* **Timer.** 120 seconds, stopping automatically. The founder adds 120 seconds per increment, up to four extensions (600 seconds total). The countdown runs only while the session is running: pausing or the founder joining freezes it, resuming or the founder leaving continues it. Expiry is applied before every command, so a command that arrives after the deadline sees an ended session and an extension cannot rescue it.
* **Joined founder.** While the founder is joined, agents may address only the founder.
* **Addressing.** The founder can address one, several or all agents. Names are matched in the address segment of the message (before the first colon, else the whole message). If nobody is named, a name belongs to more than one agent, or "everyone" is combined with names ("all except Nova"), the answer is a `Clarification`, not a guess. Several responders answer **sequentially**, most relevant first by overlap between the message and each agent's declared expertise, ties in roster order; each may take earlier answers into account. The roster is data built from the identity registry; nothing depends on a team size.
* **Budgets.** A fixed number of extensions and a cap on agent turns (40); spending the turn budget ends the session.
* **Concurrency.** Every command runs under one lock; `expected_version` gives optimistic concurrency. Tests include 40 simultaneous extensions (exactly four succeed) and end racing extend.
* **Events.** Ordered, numbered control events (`session_started`, `paused`, `resumed`, `founder_joined`, `founder_left`, `extended`, `founder_addressed`, `clarification_requested`, `turn_started`, `session_ended`) with `format_sse` framing and `events_since` replay for a reconnecting observer. Events carry no message text, and the founder's text is never stored.

## Not done

Everything outside the state machine: authentication and the founder hostname, the web routes and SSE endpoint, the agents actually speaking (this only authorizes and counts a turn; it generates no message), persistence across restarts, the memory administration and relationship memory (#302, #303, #305), cost limits on inference, and work-delegation conversations, which stay a separate authorized path. Addressee matching is a heuristic over the founder's own text; relevance ordering is overlap with declared expertise, not a judgment of who is right.
