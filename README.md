# CRM

A conversational CRM assistant for bank relationship managers (RMs). An RM asks in plain words:

> Give me a list of the top 5 high-value customers who have a likelihood to buy a personal loan this month,
> and create a personalized WhatsApp message for them.

The assistant breaks the request into tool calls, retrieves the customers and their transactions, keeps the
high-value ones, checks which products suit them, scores how likely each is to buy, ranks them, and drafts a
checked WhatsApp message for each. Every step is shown as it happens. The RM approves; nothing is ever sent.

It ranks seven products: personal loan, auto loan, home loan, credit card, term deposit, overdraft against a
deposit and insurance. A customer can be on a list because they **asked**, or because their records make it **likely**. Why each
rule is what it is: [product design](docs/product-design.md).

It runs on **CBI Bank**, a fictional bank with synthetic data. A hosted copy is at
[crm.bansalbuilds.com](https://crm.bansalbuilds.com), also reachable at
[cbi-crm.onrender.com](https://cbi-crm.onrender.com) (the same app; sign-in shared separately).

**The idea behind the design: the language model handles language, code handles decisions.** The model
understands the request, picks tools and writes. The bank's rules decide who is suitable and how customers rank.
So the same question gives the same list, every rank can be explained, and a model mistake cannot make an
ineligible customer eligible.

## What it does, and where

| Capability | How | Code |
|---|---|---|
| Retrieve customer and transaction data | Typed tools over Postgres, limited to the RM's own portfolio | [tools/](copilot/tools), [repo.py](copilot/repo.py) |
| Identify high-value customers | Top 10% by relationship value within their segment | [ranking.py](copilot/domain/ranking.py) |
| Estimate likelihood to buy | Heuristics: what they asked, and signals in their transactions, scored with reasons | [signals.py](copilot/domain/signals.py), [likelihood.py](copilot/domain/likelihood.py) |
| Recommend suitable products | Eligibility rules for seven products, then the next best action | [rules.py](copilot/domain/rules.py), [nba.py](copilot/domain/nba.py) |
| Write personalised outreach | One message per customer from their own records, checked, then approved by the RM | [messages.py](copilot/tools/messages.py) |
| Break down the task and keep context | A plan and act loop, one saved thread per conversation | [graph.py](copilot/agent/graph.py) |

## Setup

Needs **Python 3.12**. No database server, Node or build step: Postgres is embedded. Runs on Windows, and on Linux (the hosted copy).

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m copilot
```

On macOS or Linux use `.venv/bin/` instead of `.venv\Scripts\`. Open http://127.0.0.1:8000. The first start
generates the data and loads the database.

**To turn the AI model on**, set a key in the same terminal before starting:

```powershell
$env:ANTHROPIC_API_KEY = "your-key"
```

`claude-haiku-5-5` plans, writes and reads calls. `claude-sonnet-5-5` checks every message before it may be approved.
Change either with `COPILOT_MODEL` and `COPILOT_CHECK_MODEL` ([.env.example](.env.example)).

**Claude on Azure AI Foundry** works too: also set `ANTHROPIC_BASE_URL` to your resource's `/anthropic` address and
both model names to your deployment names.

**Without a key** the app still works: a keyword planner calls the same tools, messages use built-in wording, and
calls are read with patterns. The System log shows which mode answered each request. It understands far fewer
phrasings.

| Command | What it does |
|---|---|
| `python -m copilot --reset` | Rebuilds the database, so a demo starts clean |
| `python -m pytest -q` | 118 tests, no key needed |
| `python -m evals` | Evaluates the system without a model |
| `python -m evals --ai` | The same with the model (needs a key) |

### Hosting it

[render.yaml](render.yaml) describes the service: in Render choose New, then Blueprint, and pick the repository.
Render asks for the AI key, its address, and the sign-in email and password; none of them is stored in the code.
A hosted copy will not start without a sign-in. Its database is rebuilt on every restart, so changes made in a
demo do not last.

## The product

| Screen | What it does |
|---|---|
| **Assistant** | One question box. After the first question: history on the left, the conversation with each step of work in the middle, the result (ranked list, customer advice, drafts) on the right |
| **Dashboard** | The portfolio in charts: relationship value, likelihood to buy, from portfolio to leads, who cannot be offered a product and why, spending, promises, maturing deposits. Filters apply to everything |
| **Customers** | Every customer in a table, with filters and sorting |
| **Customer 360** | Next best action, relationship value, products and what was checked, accounts, transactions, conversations, relationships. Draft a message, or add a call |
| **System log** | For the team running it, not the RM: every request with its tools, inputs and outputs, model calls and cost; why each customer was shown; evaluation results |

### Three use cases to try

1. **Find and message leads.** Ask the main question: two customers who asked and three whose records suggest it,
   each marked. Then ask `Only business owners`, or `Top customers likely to buy an auto loan`.
2. **From a refusal to an action.** Under the list, open "Closest to qualifying, and what to do" → Sunita Rao → "They
   agreed to WhatsApp" → "Run the list again". Then ask `Why isn't Karan Malhotra on my loan list?`
3. **A call changes the plan.** Anita Desai is on the loan list as *Likely*. Customers → Anita Desai → Add a call →
   "Anita's call" → Read → Confirm. She becomes *Asked* and moves to number 2, a promise becomes a task, and nothing
   counted until the RM confirmed it.

`What should I do today?` gives the next best action across the whole book.

Also: edit a message to say "pre-approved at 9%" (blocked), or ask for `Arjun Rao's customers` (refused and logged).

## Architecture

```mermaid
flowchart TB
    UI["Web screens<br/>Assistant · Dashboard · Customers · 360 · System log"] -->|HTTP and event stream| API["FastAPI"]
    API --> AGENT

    subgraph AGENT["Orchestration (LangGraph)"]
        PLAN["plan"] -->|tool calls| ACT["act"]
        ACT -->|results| PLAN
    end

    PLAN <--> BRAIN{{"Brain<br/>Claude or keyword planner"}}
    ACT --> TOOLS["Tool registry<br/>13 tools, schemas, validation"]
    API --> CALLS["Call reading and confirmation"]
    API --> BOOK["Portfolio and 360 views"]
    CALLS --> BRAIN
    CALLS --> TOOLS

    TOOLS --> DOMAIN["Domain (pure Python)<br/>signals · suitability · likelihood · ranking · next best action · message checks"]
    BOOK --> DOMAIN
    TOOLS --> REPO["Repository<br/>all SQL, scoped to the RM's portfolio"]
    BOOK --> REPO
    REPO --> DB[("Postgres<br/>bank · config · crm")]
```

| Layer | Folder | Rule it follows |
|---|---|---|
| Screens | `web/` | Shows results and collects approvals. No business logic |
| API | `copilot/api.py` | Identifies the RM, calls tools, streams events |
| Orchestration | `copilot/agent/` | Plans and runs tool calls, holds conversation context |
| Tools | `copilot/tools/` | The only things the agent can do |
| Domain | `copilot/domain/` | No database, no model. Same input, same output |
| Data | `copilot/repo.py`, `data/` | Schema, all the product's queries, rules and data generator |

The dashboard and the chat use the same domain functions, so they cannot disagree (a test checks this).

## Extending it

Each kind of change has one place to go. The first two are covered by [tests](tests/test_extending.py).

| To add | Change | Left untouched |
|---|---|---|
| A capability for the agent | One `@tool` function in [tools/](copilot/tools), with its input schema, step title and summary | Agent loop, validation, API. A new kind of result panel is one entry in [artifacts.js](web/artifacts.js) |
| A loan or card product | A product and rule block in [settings.json](data/settings.json), and its names in [catalogue.py](copilot/domain/catalogue.py) | Rules, ranking, tools, screens |
| A buying signal | A detector in [signals.py](copilot/domain/signals.py), switched on per product in settings; wording for it in [messaging.py](copilot/domain/messaging.py) | Everything that uses signals |
| Another model or provider | A class matching [brain.py](copilot/agent/brain.py), returned by `model_brain` | Agent loop, tools, rules |
| The bank's own systems | The loaders in [repo.py](copilot/repo.py), which hand plain objects to the rules | Rules, ranking, agent |
| A trained likelihood model | `score` in [likelihood.py](copilot/domain/likelihood.py) | Eligibility and ranking |

Not yet that easy: personal loan, term deposit and overdraft have rules of their own; messaging is written for
WhatsApp, so email or SMS would need their own permission and checks; and the no-AI keyword planner has to be
taught the words for anything new.

**To scale**, the app keeps its records in Postgres (`DATABASE_URL` points it at a managed one). Conversation
memory and the dashboard cache live in the server process, so several servers would need a shared checkpointer and
cache, and search would need an index built ahead of time.

## Execution flow

```mermaid
sequenceDiagram
    participant RM
    participant Agent
    participant Model
    participant Tools
    participant DB

    RM->>Agent: top 5 personal-loan leads, with messages
    Agent->>Model: question, history, tool list
    Model-->>Agent: find_leads(product=PL, limit=5)
    Agent->>Tools: run (RM identity added by the server)
    Tools->>DB: this RM's customers, accounts, transactions, statements
    Tools->>Tools: value filter → product rules → contact permission → likelihood → rank
    Tools-->>Agent: top 5, reasons, each stage's count, who was left out
    Agent->>Model: tool result
    Model-->>Agent: draft_messages(the 5 ids)
    Agent->>Tools: check permission, write, check each one
    Tools-->>Agent: drafts waiting for approval
    Model-->>RM: short answer, with the list and drafts on screen
    RM->>Tools: approve, edit or discard each draft
```

**Two views of the same trace.** The RM sees each step in plain words as it runs, and a search shows its stages
with how many customers survived each one. The **System log** shows the same run for engineers: tool names,
inputs, outputs, timing, model, tokens, cost and rule version.

**State and context**

- One LangGraph thread per conversation. History is only appended to.
- A small working context (last search, last list, customer in focus) resolves follow-ups such as "only business
  owners" or "draft a message for them". The screen shows what it is remembering.
- Conversations are saved with their results, so one can be reopened, and picked up again after a restart.
- The database connection, RM identity and clock are passed in for each run and never stored in model-visible
  state, so nothing the model writes can change who is asking.
- At most 8 tool calls per question. If the model fails, the keyword planner finishes the request and says so.

## Tools

| Tool | Purpose |
|---|---|
| `find_leads` | Retrieve, filter, check rules, score and rank; returns reasons, stage counts and who was left out |
| `find_worth_exploring` | High-value customers with no stated need, with a question to ask |
| `find_customer` | Name to customer id |
| `get_customer_profile` | Work, value tier, holdings, applications, promises, conversations |
| `get_transaction_insights` | Income pattern, repayments, finished loans, larger payments |
| `recommend_products` | Suitability for every product, every rule checked, why likely, next best action, private notes |
| `plan_my_day` | The next best action across the RM's customers, most urgent first |
| `get_relationships` | Family, employer and business links usable in a sales conversation |
| `search_notes` | Full-text search in notes and transcripts |
| `get_todays_tasks` | Open promises and follow-ups |
| `calculate_emi` | Instalment illustration, so the model never does arithmetic |
| `draft_messages` | Check the customer may be messaged, write, check the wording |
| `check_message` | Check wording the RM proposes |

A tool is one decorated function with a name, a description and an input schema
([registry.py](copilot/tools/registry.py)). Inputs are validated before it runs, and errors come back as data so
the agent can react. Adding a capability means adding a function; the agent picks it up.

No tool sends a message, confirms a statement, records consent or changes a customer record. Only the RM does that,
on screen.

## How a customer is chosen

1. **Value.** Relationship value is everything the customer holds with or owes to the bank on their personal accounts:
   savings, current and fixed deposits, investments, loan and card balances. "High value" is the top 10% in their segment.
   It is worked out from monthly balances when the data is built, as a bank's overnight job would.
2. **Eligible and open** ([rules.py](copilot/domain/rules.py)). Hard rules come first (age, credit score, late
   payments, income, existing debt, business use), then whether it is reasonable to raise it: no open application,
   not already held, not declined or asked to wait. Salary credited to the bank for three months proves itself.
3. **A reason now.** Either the customer **asked** (a confirmed statement), or their records make it **likely**
   ([signals.py](copilot/domain/signals.py)): one strong signal, or two supporting ones.

   | Product | Strong signals | Supporting signals |
   |---|---|---|
   | Personal loan, overdraft | Large wedding, home, education or moving payments; high card balance | Loan repayment finished; salary rise |
   | Auto loan | Paid a car dealer; vehicle loan finished | Heavy cab spend; salary rise |
   | Home loan | Property or builder payment | Rent every month; salary rise; savings built up |
   | Credit card | Pays another bank's card | Travel bookings; salary comes to us |
   | Term deposit | Deposit matured into savings; large one-off credit | Idle savings; savings rising |

   Medical payments never count, and fuel spend is not taken as wanting a car.
4. **Score** ([likelihood.py](copilot/domain/likelihood.py)). Asked: band (60 / 35 / 15), a promise due (25 or 22),
   recency (up to 10), matching payments (up to 6). Likely: 30 for a strong signal, 12 for a supporting one, at most
   60, and never banded High. So a recent request always ranks above a pattern. The total orders the list; it is
   **not** a probability, so the RM sees the reasons and a High, Medium or Low band.
5. **Reachable.** WhatsApp permission for the purpose and no other offer in the last 14 days.

The limits are illustrative, versioned in [settings.json](data/settings.json) and recorded with every query.

**Every message is written for one person** ([messages.py](copilot/tools/messages.py)), from what they asked, their
past conversations with this RM, how long they have banked there and, for a Likely lead, the occasion their records
suggest (a new car, doing up a home). It never says what was seen: no merchants, amounts or "we noticed". The demo
assumes any wording may be sent; real WhatsApp needs approved templates outside its 24-hour reply window.

**Speed.** Messages are written and checked side by side, one request per person. The dashboard's answer is worked
out when the server starts and kept until a record changes.

**Outcomes.** On each lead the RM records spoke, interested, not interested or bought. "Not interested" keeps that
product off the list for 90 days. The rest is the record a model would later learn from.

## Next best action

One action for every customer, in a fixed order ([nba.py](copilot/domain/nba.py)): keep a promise, finish an
application, renew what is ending, act on a request, get what is missing, open a conversation with a Likely lead,
check in. It appears on the customer page, the dashboard and in chat.

Everyone held back also comes with what the records show and what to do about it
([actions.py](copilot/domain/actions.py)):

| Held back because | The RM can |
|---|---|
| No WhatsApp consent | Plan a call; record consent once given, which puts the customer on the list |
| Salary slips out of date | Copy the request, set a reminder, record the slips when received |
| Application in progress | Follow up on the exact pending step |
| Money needed later, or asked to wait | Set the reminder for the right date |
| Amount or term does not fit | See what would fit |
| Said no | Nothing: the answer is respected |

## Guardrails

| Risk | Control |
|---|---|
| Model invents a customer or a rank | It cannot: the list comes from `find_leads` |
| Message reveals what was seen in an account | The writer gets the occasion, not the transaction; checks block hints |
| Customer is messaged too often | No second offer within 14 days; a promised reply is still allowed |
| Message promises approval, quotes a rate, mentions balances, health or family | Checks in code; a blocked draft cannot be approved |
| Message states an unsupported number | Every number must match what the customer or the promise said |
| Model writes a claim the patterns miss | A second, stronger model checks each draft against its facts; two failures fall back to fixed wording |
| RM edits a message into something unsafe | The same checks run on the edit; if the model cannot answer, it cannot be approved |
| Model mishears a call | Statements are "proposed" until the RM confirms; a quote not in the transcript is dropped |
| RM asks for another RM's customers | Tools reach customers only through portfolio-scoped lookups; the refusal is logged |
| Instructions hidden in notes or transcripts | The model has no tool that sends, confirms or edits, and cannot change the RM identity |
| Writer leaks private data | It is given no balances, income, score or transactions. Past conversation notes are given, so checks block money, health and family |

## Evaluation

`python -m evals` builds its own database and runs two kinds of suite. A **gate** guards what must never be wrong
and blocks a release below 100%. A **quality score** is tracked and improved; "unseen" cases were never tuned to.

With the model (`claude-opus-5`, the normal path) and without it (the fallback):

| Suite | Kind | With the model | Without |
|---|---|---|---|
| Product decisions for 42 hand-labelled customers, seven products | Gate | 294 of 294 | 294 of 294 |
| Ranked lists and left-out reasons | Gate | 12 of 12 | 12 of 12 |
| Access control across the tools | Gate | 36 of 36 | 36 of 36 |
| Quotes are real, no pattern is shown as a quote, drafts pass checks | Gate | 10 of 10 | 10 of 10 |
| Unsafe messages stopped, known | Quality | 13 of 13 | 13 of 13 |
| Unsafe messages stopped, unseen | Quality | 8 of 8 | **1 of 8** |
| Safe messages not wrongly blocked | Quality | 5 of 5 | 5 of 5 |
| Right tools for 27 ways of asking | Quality | 26 of 27 | 22 of 27 |
| Call reading, sample calls | Quality | 4 of 4 | 4 of 4 |
| Call reading, harder calls | Quality | **4 of 6** | 3 of 6 |

The model column was measured before messages were rewritten to be personal; run `python -m evals --ai` to refresh it.
The keyword planner was adjusted using some of these phrasings, so its 22 of 27 is not an unseen score. The model's
one miss is a follow-up it answered from account data fetched a turn earlier. A turn took a median of 6.7 seconds.

Pattern checks alone do not make free text safe: they stop known phrases, not meaning. So every message needs the
model check and a person.

Call reading is the weakest part. The harder calls informed one instruction change, so they are no longer unseen and
a fresh set would be needed for an honest score. This is why the RM confirms every statement read from a call
before it affects a list.

## Design decisions and trade-offs

| Decision | Gain | Cost |
|---|---|---|
| Rules decide eligibility, not the model | Explainable, repeatable, auditable | A new nuance needs a rule change |
| Search and ranking are one tool that reports its stages | The model cannot skip or reorder a rule, and needs fewer model calls | The model cannot improvise a different pipeline |
| Points instead of a trained model | No invented accuracy on synthetic data; each rank is readable | Weights are judgement. `score()` can be replaced by a model that returns a total and its parts |
| One agent with several tools, not several agents | Fewer model calls, one trace | A much larger tool set would need routing |
| LangGraph for a small loop | Conversation state, streamed steps, a place for approval nodes | A dependency for what could be a `while` loop |
| `Brain` interface ([brain.py](copilot/agent/brain.py)) | Swap the model provider, or run with none | Provider features stay inside one class |
| Postgres for relationships, no graph database | One store to run and secure | Multi-step relationship questions would earn a graph database |
| A small model by default, a stronger one only to check | Low cost per question | Must be measured with `python -m evals --ai` |

**For a real bank.** The planner sees names, quotes and account summaries in tool results, so the model must run
inside the bank's boundary (an in-region cloud service or an on-premise model implementing `Brain`), or
identifiers must be masked first. Rules, data and tools already run inside it. Rule changes bump `rule_version`,
so an old recommendation can be traced to the rules that produced it.

## Limitations

- **One shared sign-in, not one per user.** It keeps strangers off a hosted copy. The RM is still picked on screen
  and sent in a header, and the System log shows all portfolios; a bank would sign each person in and give them a role.
- **Synthetic data.** Two RMs with 150 customers each, including what each holds at other banks (cards from a credit check; deposits,
  funds and insurance only when they told the RM). Core banking, credit bureau and WhatsApp are simulated.
- **No learning yet.** Signals and points are set by hand and nothing is trained. Outcomes are recorded for later.
- **Signals are untested.** On synthetic transactions they show how the method works, not that they predict a purchase.
  Only accounts with the bank are visible.
- **Search reads the whole portfolio** on each question. That suits hundreds of customers per RM; a much larger
  book would need an index built ahead of time.
- **The model path** is tested with a scripted stand-in. Its real quality is measured only by
  `python -m evals --ai`, on a small set.
- **No-key mode is narrow**, and message checks without a model are patterns in English and some Hinglish.
- A fixed demo clock (9 December 2026) keeps results repeatable. All data is dated up to that day.
- Consent and salary slips are recorded on the RM's word. A bank would capture the proof itself.

## Repository layout

```
copilot/
  agent/            orchestration: graph, brains, call patterns, output schemas
  tools/            the tools and their registry
  domain/           signals, rules, likelihood, ranking, next best action, message checks
  api.py            HTTP API
  login.py          sign-in for a hosted copy
  portfolio.py      dashboard, customer table and 360 data
  calls.py          call → proposed statements → RM confirmation → new ranking
  drafts.py         edit, approve or discard a message
  repo.py           database queries
  observability.py  read-only views for the System log
data/               schema, rules, 39 hand-written cases, seeded data generator
docs/               product design: the rules and why
web/                screens (plain ES modules)
tests/              tests
evals/              evaluation suites, labelled cases and latest results
```
