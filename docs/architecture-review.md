# Architecture review: industry patterns compared (21 Dec 2026)

**Answer:** a combination, not one pattern. **Deploy as a modular monolith, organise it as a microkernel (core platform + plug-in bots), and build each part with ports and adapters (hexagonal).** Method (Azure Architecture Center, "Architecture styles"): rank the non-functional requirements first, then match the style. https://learn.microsoft.com/en-us/azure/architecture/guide/architecture-styles/

## Our requirements, most important first (ISO/IEC 25010 quality attributes)
1. Safety and auditability: same answers -> same outcome, every outcome traced to a rule version.
2. Modifiability: add a bot or change a rule without touching the rest.
3. Testability: clinical logic tested with no WhatsApp, database or network.
4. Operability: 2-3 people run it on one 4-core VPS, with backups and monitoring.
5. Security and privacy: staff see only their programme, data stays on the hospital server, identifiers hidden by default.
6. Scale: low (hundreds of conversations a day).

## Patterns
| Pattern | Fit | Verdict |
| --- | --- | --- |
| Layered (n-tier) | Organises code inside a module; doesn't separate bots | Inside modules only |
| Hexagonal / ports and adapters (Cockburn 2005) | Core talks to WhatsApp/DB only via interfaces; serves safety + testability; Kashaf's Orchestrator.handle() already does this | USE inside each bot and the platform |
| Clean architecture (R. C. Martin) | Same idea as hexagonal, more ceremony | Covered by hexagonal |
| Microkernel / plug-in (Richards & Ford) | Minimal core + plug-ins via a fixed contract and registry = "add a third bot" | USE: platform = core, bots = plug-ins |
| Modular monolith | One deployable, enforced module boundaries; best operability for a small team | USE: how it is deployed |
| Microservices | For many teams, independent releases, uneven scaling; adds monitoring/failure/consistency cost | Reject for now |
| Event-driven / web-queue-worker | Async queues; right for slow side jobs, wrong for the in-order conversation | USE for outbound sending only (our outbox) |
| Serverless / hosted chatbot platforms (Rasa, Botpress, Turn.io) | Data leaves the hospital server; clinical logic is ours anyway | Reject |

## When to revisit
Fowler: "don't even consider microservices unless you have a system that's too complex to manage as a monolith" (https://martinfowler.com/bliki/MicroservicePremium.html; https://www.martinfowler.com/bliki/MonolithFirst.html). With these boundaries any bot can later be lifted into its own service: worth it if a separate team must release it independently, or one bot needs much more compute (e.g. a language model).

## Migration
Strangler fig (Fowler): grow the new structure around the working paediatric code, replace old parts one at a time, tests green each step (decision D3).

Reading: https://en.wikipedia.org/wiki/Hexagonal_architecture_(software) ; Cockburn's original article (2005) https://alistaircockburn.com/Articles/Hexagonal-Architecture ; Richards & Ford, Fundamentals of Software Architecture (O'Reilly).
