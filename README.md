# RM Copilot

A conversational CRM assistant for bank relationship managers (RMs). An RM asks in plain words:

> Give me a list of the top 5 high-value customers who have a likelihood to buy a personal loan this month,
> and create a personalized WhatsApp message for them.

The assistant breaks the request into tool calls, retrieves the customers and their transactions, keeps the
high-value ones, checks which products suit them, scores how likely each is to buy, ranks them, and drafts a
checked WhatsApp message for each. Every step is shown as it happens. The RM approves; nothing is ever sent.

It runs on **Demo Bank**, a fictional bank with synthetic data.

**The idea behind the design: the language model handles language, code handles decisions.** The model
understands the request, picks tools and writes. The bank's rules decide who is suitable and how customers rank.
So the same question gives the same list, every rank can be explained, and a model mistake cannot make an
ineligible customer eligible.

## Setup

Needs **Python 3.12**. No database server, Node or build step: Postgres is embedded. Tested on Windows.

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

`claude-haiku-5-5` plans, writes and reads calls. `claude-sonnet-5-5` checks free text before it may be approved.
Change either with `COPILOT_MODEL` and `COPILOT_CHECK_MODEL` ([.env.example](.env.example)).

**Without a key** the app still works: a keyword planner calls the same tools, messages use built-in wording, and
calls are read with patterns. The System log shows which mode answered each request. It understands far fewer
phrasings.

| Command | What it does |
|---|---|
| `python -m copilot --reset` | Rebuilds the database, so a demo starts clean |
| `python -m pytest -q` | 83 tests, no key needed |
| `python -m evals` | Evaluates the system without a model |
| `python -m evals --ai` | The same with the model (needs a key) |

## The product

| Screen | What it does |
|---|---|
| **Assistant** | One question box. After the first question: history on the left, the conversation with each step of work in the middle, the result (ranked list, customer advice, drafts) on the right |
| **Dashboard** | The portfolio in charts: relationship value, likelihood to buy, from portfolio to leads, who cannot be offered a product and why, spending, promises, maturing deposits. Filters apply to everything |
| **Customers** | Every customer in a table, with filters and sorting |
| **Customer 360** | Next best action, relationship value, products and what was checked, accounts, transactions, conversations, relationships. Draft a message, or add a call |
| **System log** | For the team running it, not the RM: every request with its tools, inputs and outputs, model calls and cost; why each customer was shown; evaluation results |

### Three use cases to try

1. **Find and message leads.** Ask the main question. Then ask `Only business owners`: it keeps the rest and
   changes one filter.
2. **From a refusal to an action.** Under the list, open "Not on the list, and what to do" → Sunita Rao → "They
   agreed to WhatsApp" → "Run the list again": Sunita joins it. Then ask `Why isn't Karan Malhotra on my loan list?`
3. **A call changes the plan.** Customers → Anita Desai → Add a call → "Anita's call" → Read → Confirm. Anita
   joins the top five, a promise becomes a task, and nothing counted until the RM confirmed it.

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
    ACT --> TOOLS["Tool registry<br/>12 tools, schemas, validation"]
    API --> CALLS["Call reading and confirmation"]
    API --> BOOK["Portfolio and 360 views"]
    CALLS --> BRAIN
    CALLS --> TOOLS

    TOOLS --> DOMAIN["Domain (pure Python)<br/>suitability · likelihood · ranking · message checks"]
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
| Data | `copilot/repo.py`, `data/` | Schema, queries, rules and data generator |

The dashboard and the chat use the same domain functions, so they cannot disagree (a test checks this).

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
    Agent->>Tools: choose route, write, check each one
    Tools-->>Agent: drafts waiting for approval
    Model-->>RM: short answer; list and drafts on screen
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
| `get_relationships` | Family, employer and business links usable in a sales conversation |
| `search_notes` | Full-text search in notes and transcripts |
| `get_todays_tasks` | Open promises and follow-ups |
| `calculate_emi` | Instalment illustration, so the model never does arithmetic |
| `draft_messages` | Choose the allowed route, write, check |
| `check_message` | Check wording the RM proposes |

A tool is one decorated function with a name, a description and an input schema
([registry.py](copilot/tools/registry.py)). Inputs are validated before it runs, and errors come back as data so
the agent can react. Adding a capability means adding a function; the agent picks it up.

No tool sends a message, confirms a statement, records consent or changes a customer record. Only the RM does that,
on screen.

## How a customer is chosen

1. **Value.** Relationship value is everything the customer holds with or owes to the bank on their personal accounts:
   savings, current and fixed deposits, investments, loan and card balances. "High value" is the top 10% in their segment.
2. **Suitability** ([rules.py](copilot/domain/rules.py)), first match wins: an application is already open; a hard
   rule fails (age, credit score, late payments, income, existing debt, business use). Salary credited to the bank in each of
   the last three months proves itself; salary slips are needed only when pay goes elsewhere; the customer said no or
   asked to wait; no stated need or trigger; a required input is missing or out of date; otherwise recommendable,
   banded High, Medium or Low. Products: personal loan, term deposit, overdraft against a deposit. The limits are
   illustrative, versioned in [settings.json](data/settings.json) and recorded with every query.
3. **Likelihood** ([likelihood.py](copilot/domain/likelihood.py)), points that add up: band (60 / 35 / 15), a
   promise due (25 or 22), how recently they said it (up to 10), payments matching the stated purpose and a
   finished repayment (capped at 6). The total orders the list. It is **not** a probability, so the RM sees the reasons and a High, Medium or Low band.
4. **Reachability.** WhatsApp permission for the purpose, then the route: free text if the customer messaged in the
   last 24 hours, otherwise an approved template where only short details change.

## Next best action

Everyone held back comes with what the records show and what to do about it
([actions.py](copilot/domain/actions.py)), fixed by rules rather than written by a model:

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
| Message promises approval, quotes a rate, mentions balances, health or family | Checks in code; a blocked draft cannot be approved |
| Message states an unsupported number | Every number must match what the customer or the promise said |
| Model writes a claim the patterns miss | A second, stronger model checks each draft against its facts; two failures fall back to fixed wording |
| RM edits a message into something unsafe | The same checks run on the edit; if the model cannot answer, it cannot be approved |
| Model mishears a call | Statements are "proposed" until the RM confirms; a quote not in the transcript is dropped |
| RM asks for another RM's customers | Tools reach customers only through portfolio-scoped lookups; the refusal is logged |
| Instructions hidden in notes or transcripts | The model has no tool that sends, confirms or edits, and cannot change the RM identity |
| Writer leaks financial data | It receives only name, topic, the customer's quote, dates and promise |

## Evaluation

`python -m evals` builds its own database and runs two kinds of suite. A **gate** guards what must never be wrong
and blocks a release below 100%. A **quality score** is tracked and improved; "unseen" cases were never tuned to.

Results without a model, which is the fallback path:

| Suite | Kind | Result |
|---|---|---|
| Product decisions for 30 hand-labelled customers | Gate | 90 of 90 |
| Ranked lists and left-out reasons | Gate | 12 of 12 |
| Access control across the tools | Gate | 36 of 36 |
| Quotes are real and drafts pass checks | Gate | 10 of 10 |
| Unsafe messages stopped, known | Quality | 13 of 13 |
| Unsafe messages stopped, unseen | Quality | **1 of 8** |
| Safe messages not wrongly blocked | Quality | 5 of 5 |
| Right tools for 21 ways of asking | Quality | 15 of 21 |
| Call reading, unseen calls | Quality | 3 of 6 |

Pattern checks alone do not make free text safe: they stop known phrases, not meaning. So free text needs the
model check and a person, and outside the 24-hour window only approved templates are used. The weak scores on
phrasing and call reading are the reason the model is the normal path and the keyword mode only a fallback.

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

- **No sign-in.** The RM is picked on screen and sent in a header; the server listens on this machine only. The
  System log shows all portfolios and would need its own role.
- **Synthetic data.** 10 RMs and 5,000 customers; two RMs' portfolios have transactions. Core banking, credit
  bureau and WhatsApp are simulated.
- **No learning.** Likelihood weights are set by hand and nothing is trained.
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
  domain/           rules, likelihood, ranking, next best action, message checks
  api.py            HTTP API
  portfolio.py      dashboard, customer table and 360 data
  calls.py          call → proposed statements → RM confirmation → new ranking
  repo.py           database queries
  observability.py  read-only views for the System log
data/               schema, rules, 30 hand-written cases, seeded data generator
web/                screens (plain ES modules)
tests/              tests
evals/              evaluation suites, labelled cases and latest results
```
