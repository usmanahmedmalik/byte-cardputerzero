# Text-only AI integration

Byte 0.2.0 uses the user's own OpenAI API key. It does not read Codex/ChatGPT
session tokens, browser cookies or other apps' credentials. Keys are entered
with `byte-cardputerzero --configure-ai` in the user's interactive SSH terminal.
The hidden prompt writes an atomic owner-only file under the user's XDG config
folder, separate from Git and progress backups. No network request is made by
configuration. Restart Byte to load a changed key/model.

The implementation uses Python's standard library and a single daemon worker.
A submitted message calls the official HTTPS Chat Completions endpoint, using
text messages and `max_completion_tokens: 600`, `stream: false`, `store: false`.
There are no model tools, file attachments, hardware permissions or execution
capabilities. TLS verification is enabled and redirects are rejected, so an
Authorization header cannot be forwarded to a redirected host. No provider error
body is displayed. There are no automatic retries. A timeout affects network
operations; it is not a guarantee that provider processing or billing stopped.
Closing Byte does not wait for a reply and cannot guarantee server cancellation.

The default model is configurable `gpt-4.1-mini`. Its documented text interface
supports this protocol. These primary sources informed the implementation:

- [OpenAI developer quickstart](https://developers.openai.com/api/docs/quickstart)
- [Create a chat completion](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)
- [GPT-4.1 mini model](https://developers.openai.com/api/docs/models/gpt-4.1-mini)

Only explicitly submitted messages and bounded current conversation context are
sent. Unsent drafts and focus/XP/settings data are never included. Local chat
history defaults off. Enabling it stores at most 24 messages/16,000 characters
with mode 0600 beside the normal state; disabling it removes that saved file.
This local preference does not control the provider's retention policy. An
interrupted pending message is never automatically resubmitted on restart.

Native typing uses standard US Linux evdev key codes with Shift/Caps Lock,
punctuation, cursor movement and deletion. Mode switching occurs before each
input poll; typing has no F/X/Q/4 menu shortcuts. Tab selects the reader, where
F/X scroll, S toggles saving, N requests a confirmed clear and Escape returns.
Only compose text is handled as text; no keyboard event history is retained.

Tests cover request shape, fixed HTTPS destination, redirect refusal, bounded
responses, safe auth/quota/connection errors, hidden configuration, permissions,
optional persistence, background request exclusivity, timer continuity, raw
keyboard events and desktop composition. Tests use fake credentials and mocked
transport; they do not incur API requests or charges. Live API validation and
physical text-entry acceptance remain pending until the user privately configures
the key and sends a message on the device.
