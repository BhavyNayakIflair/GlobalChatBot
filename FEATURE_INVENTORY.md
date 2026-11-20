# Feature Inventory

## Existing routes and screens
| Area | Route/page | Existing behavior/API calls/actions | Redesign status |
|---|---|---|---|
| Authentication | `/login` | Email/password login via `authApi.login`; redirect when authenticated; 401 handling stays in API client | PASS |
| Authentication | `/register` | Company, name, email, password via `authApi.register`; redirect after success | PASS |
| Dashboard | `/` | `conversationApi.stats`, `conversationApi.list`, `chatbotApi.options`; create chatbot link | PASS |
| Chatbot list | `/chatbots` | `chatbotApi.list`; open settings; create chatbot | PASS |
| Create chatbot | `/chatbots/new` | Name, welcome message, allowed domain via `chatbotApi.create`; redirects to knowledge tab | PASS |
| Chatbot settings | `/chatbots/:id` | `chatbotApi.get/update/remove/rotateKey/embed`; General/Appearance/Knowledge/Integrations/Install tabs | PASS |
| Playground | `/chatbots/:id/playground` | Public chat SSE and widget-token flow; Turnstile parity remains a backend/request limitation | PARTIAL |
| Knowledge | Settings Knowledge tab | `knowledgeApi.list/get/addText/addUrl/addFile/remove` | PASS |
| Conversations list | `/conversations` | `conversationApi.list` with chatbot filter and limit; open thread | PASS |
| Conversation detail | `/conversations/:id` | `conversationApi.get`; read-only transcript | PASS |
| Leads | `/leads` | `conversationApi.leads`, `exportLeads`, chatbot filter; open linked conversation | PASS |
| Integrations | Settings Integrations tab | `integrationApi.types/list/create/update/remove`; toggle, edit, remove | PASS |
| Settings | `/settings` | Existing account/profile and tenant details from `AuthContext`; API docs link | PASS |
| 404/error | unmatched route | Designed 404 state now renders for unmatched routes | PASS |

## Shared UI and shell
- Desktop/mobile app shell, left navigation, tenant/user footer, logout.
- Theme toggle with persisted `gcb_theme` key, default system; token key/API URL/401 interceptor preserved.
- Page headers, cards, forms, tables, alerts, badges, tabs, segmented controls, buttons, copy controls.

## Widget contract
- Script/data attributes: `data-bot-key`, `data-api-url`, `data-open`, `data-position`.
- `window.GlobalChatbot`; IIFE single bundle; Shadow DOM/CSS isolation.
- Public config/token/chat SSE flow, visitor ID, conversation restore, widget token/Turnstile flow.
- Existing widget state, send/reset actions and bot theme configuration remain compatible.

## Backend requests identified
- Analytics time-series endpoint for authoritative prior-period conversations/leads.
- Conversation reply/reply-as-agent endpoint for inbox messaging (read-only UI retained today).
- Playground feedback/metadata endpoint if sources/tool calls are not exposed by public SSE events.
- Playground-friendly CORS/origin support for admin origin, otherwise inline domain allow-list notice.
- Feedback endpoint for widget thumbs if requested by UI (feedback deliberately omitted until available).
