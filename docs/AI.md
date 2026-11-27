# Text-only AI integration

Byte 0.2.1 selects the user's OmniRoute gateway with model `cx/gpt-6-sol`.
Mac base URL: `http://localhost:20128/v1`. Cardputer base URL:
`http://192.168.1.170:20128/v1`. The actual Mac listener binds all interfaces;
keep the Mac awake on the same Wi-Fi. The device cannot use Mac localhost.
No key is needed by the selected chat endpoint. Empty keys omit Authorization
entirely; they are not replaced by a fabricated credential. The model-list route
returned 401 even though the chat route accepted a request without a key.

`byte-cardputerzero --configure-ai` prompts for gateway URL, model, and optional
hidden key. Values are saved atomically with mode 0600 under the user's XDG
config directory. The supplied device configuration has provider `omniroute`,
base URL `http://192.168.1.170:20128/v1`, model `cx/gpt-6-sol` and an empty key.
No direct OpenAI credential is needed or copied from another app.

A submitted message makes one POST to `<base_url>/chat/completions`, with the
selected model, plain system/user/assistant messages and `stream: false`.
There are no model tools, file attachments or execution capabilities. Requests
are direct to the selected gateway, bypassing ambient HTTP proxies. Redirects
are rejected and HTTPS certificate verification is enabled. Plain HTTP is
accepted only for localhost/private LAN IP addresses, as explicitly selected
by the user. URL credentials, query strings and fragments are rejected.

Byte sets `X-OmniRoute-No-Cache: true` and `x-omniroute-no-memory: true` using the
[documented OmniRoute chat interface](https://omniroute.bitkonek.com/docs/reference/API_REFERENCE).
These are server requests, not guarantees about gateway/provider logs. Existing
OmniRoute upstream configuration determines subscription/quota/billing. Byte
performs no automatic retries, route changes or direct paid-API fallback. A
failed gateway stays failed until the user chooses to submit again.

Explicit direct OpenAI API setup is retained for other users through
`byte-cardputerzero --configure-ai --ai-provider openai`; this uses separate API
billing. Legacy 0.2.0 key files retain their explicit direct-provider meaning.
The direct API branch is never selected as a fallback for OmniRoute. Its request
uses verified HTTPS, `max_completion_tokens: 600` and `store: false`.

Only submitted chat and bounded current conversation context are sent. Unsent
drafts, focus history, XP, device files, screenshots and activity data are never
included. Local chat history defaults off. Enabling it stores at most 24
messages/16,000 characters with mode 0600 beside normal state; disabling it
removes that saved file. This preference does not control server retention.
An interrupted pending message is never automatically resubmitted on restart.

A single daemon worker keeps the UI responsive. Timeouts bound individual
network operations, not remote processing/billing. Closing Byte does not wait
for a reply and cannot guarantee upstream cancellation. HTTP errors show short
safe messages without keys, response bodies or provider secrets. Replies,
drafts, context and response bytes are bounded.

Native typing uses US Linux evdev codes with Shift/Caps Lock, punctuation,
cursor editing and deletion. Typing has no F/X/Q/4 menu shortcuts. Tab selects
the reader, where F/X scroll, S toggles saving, N confirms a clear and Escape
returns. No keyboard event history is retained.

Tests cover optional keys, URL validation, actual loopback HTTP transport,
request shape, no model-list probe, redirect refusal, bounded responses,
safe errors, private setup, local-history consent, single requests, no fallback,
timer continuity, native key events and desktop composition. Tests use fake
credentials. Live gateway checks use only the supplied cx model with a short
greeting; physical device chat acceptance is reported separately.
