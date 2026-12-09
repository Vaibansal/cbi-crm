-- CBI Bank CRM: Postgres schema, version 1.
-- Three areas:
--   bank   = simulated core-banking feeds (read-only for the CRM)
--   config = settings that differ from bank to bank
--   crm    = what our product owns
-- Money is in rupees. Times are stored with time zone; the demo runs in Asia/Kolkata.

CREATE SCHEMA bank;
CREATE SCHEMA config;
CREATE SCHEMA crm;

-- ---------------------------------------------------------------- config

CREATE TABLE config.product (
  product_id        text PRIMARY KEY,            -- PL, TD, SAV, CC, MF, ...
  name              text NOT NULL,
  kind              text NOT NULL CHECK (kind IN ('deposit','investment','loan','card','insurance')),
  recommendable     boolean NOT NULL DEFAULT false, -- the assistant can rank it
  available         boolean NOT NULL DEFAULT true,
  duplicate_allowed boolean NOT NULL DEFAULT true
);

CREATE TABLE config.rule_set (
  rule_version   text PRIMARY KEY,
  effective_from date NOT NULL,
  approved_by    text NOT NULL,
  rules          jsonb NOT NULL                  -- the "rules" object in settings.json
);

CREATE TABLE config.product_rate (
  product_id      text NOT NULL REFERENCES config.product,
  min_days        integer NOT NULL,
  max_days        integer NOT NULL,
  annual_rate_pct numeric(5,2) NOT NULL,
  effective_from  date NOT NULL,
  PRIMARY KEY (product_id, min_days, effective_from),
  CHECK (min_days <= max_days)
);

-- ---------------------------------------------------------------- bank

CREATE TABLE bank.rm (
  rm_id text PRIMARY KEY,
  name  text NOT NULL
);

CREATE TABLE bank.rm_portfolio (
  rm_id          text NOT NULL REFERENCES bank.rm,
  portfolio_code text NOT NULL,
  valid_from     date NOT NULL,
  valid_to       date,
  PRIMARY KEY (rm_id, portfolio_code, valid_from)
);

-- Every person or business, whether or not they are a customer.
CREATE TABLE bank.party (
  party_id text PRIMARY KEY,
  kind     text NOT NULL CHECK (kind IN ('person','business')),
  name     text NOT NULL
);

-- A party with no current row here is never shown to any RM.
CREATE TABLE bank.party_portfolio (
  party_id       text NOT NULL REFERENCES bank.party,
  portfolio_code text NOT NULL,
  valid_from     date NOT NULL,
  valid_to       date,
  PRIMARY KEY (party_id, portfolio_code, valid_from)
);

CREATE TABLE bank.customer (
  customer_id        text PRIMARY KEY REFERENCES bank.party (party_id),
  preferred_name     text NOT NULL,
  date_of_birth      date NOT NULL,
  resident           boolean NOT NULL,
  retail_segment     text NOT NULL,
  work_type          text NOT NULL CHECK (work_type IN ('salaried','professional','business_owner','other')),
  preferred_language text NOT NULL CHECK (preferred_language IN ('en','hinglish')),
  kyc_valid_until    date,
  customer_since     date NOT NULL,
  holdings_reviewed_on date          -- when an RM last went through what they hold at other institutions
);

-- What a customer holds elsewhere. A credit check shows cards; the rest is known only if they told the RM.
CREATE TABLE bank.external_holding (
  holding_id  text PRIMARY KEY,
  customer_id text NOT NULL REFERENCES bank.customer,
  institution text NOT NULL,
  kind        text NOT NULL CHECK (kind IN ('credit_card','fixed_deposit','mutual_fund','life_insurance','health_insurance')),
  amount      numeric(14,2),        -- card limit, deposit or fund value, or sum assured
  source      text NOT NULL CHECK (source IN ('credit_bureau','told_to_rm')),
  recorded_on date NOT NULL
);

CREATE TABLE bank.salary_record (
  customer_id text NOT NULL REFERENCES bank.customer,
  verified_on date NOT NULL,
  employed    boolean NOT NULL,
  net_monthly numeric(14,2) NOT NULL CHECK (net_monthly >= 0),
  PRIMARY KEY (customer_id, verified_on)
);

CREATE TABLE bank.owner_income (
  customer_id     text NOT NULL REFERENCES bank.customer,
  tax_year        text NOT NULL,                 -- financial year, e.g. 2025-26
  post_tax_income numeric(14,2) NOT NULL,        -- the person's, never the company's
  verified_on     date NOT NULL,
  PRIMARY KEY (customer_id, tax_year)
);

CREATE TABLE bank.owner_history (
  customer_id text PRIMARY KEY REFERENCES bank.customer,
  started_on  date NOT NULL                      -- practice or business start
);

CREATE TABLE bank.credit_check (
  customer_id           text NOT NULL REFERENCES bank.customer,
  checked_on            date NOT NULL,
  score                 integer NOT NULL CHECK (score BETWEEN 300 AND 900),
  max_days_late_12m     integer NOT NULL CHECK (max_days_late_12m >= 0),
  monthly_debt_payments numeric(14,2) NOT NULL CHECK (monthly_debt_payments >= 0),
  PRIMARY KEY (customer_id, checked_on)
);

CREATE TABLE bank.account (
  account_id       text PRIMARY KEY,
  product_id       text NOT NULL REFERENCES config.product,
  opened_on        date NOT NULL,
  matures_on       date,
  closed_on        date,
  close_reason     text CHECK (close_reason IN ('repaid','matured_to_savings','renewed','other')),
  has_lien         boolean NOT NULL DEFAULT false,
  CHECK (closed_on IS NULL OR closed_on >= opened_on),
  CHECK ((closed_on IS NULL) = (close_reason IS NULL))
);

CREATE TABLE bank.account_holder (
  account_id text NOT NULL REFERENCES bank.account,
  party_id   text NOT NULL REFERENCES bank.party,
  role       text NOT NULL CHECK (role IN ('primary','joint')),
  PRIMARY KEY (account_id, party_id)
);
CREATE UNIQUE INDEX one_primary_holder ON bank.account_holder (account_id) WHERE role = 'primary';

-- Money in is positive, money out negative. Kept for the demo RMs' customers.
-- A pattern here explains or orders a lead. It never proves a need.
CREATE TABLE bank.txn (
  txn_id       text PRIMARY KEY,
  account_id   text NOT NULL REFERENCES bank.account,
  posted_on    date NOT NULL,
  amount       numeric(14,2) NOT NULL CHECK (amount <> 0),
  category     text NOT NULL,
  counterparty text NOT NULL
);

CREATE TABLE bank.month_end_balance (
  account_id text NOT NULL REFERENCES bank.account,
  month_end  date NOT NULL,
  balance    numeric(16,2) NOT NULL,
  PRIMARY KEY (account_id, month_end)
);

CREATE TABLE bank.application (
  application_id text PRIMARY KEY,
  customer_id    text NOT NULL REFERENCES bank.customer,
  product_id     text NOT NULL REFERENCES config.product,
  opened_on      date NOT NULL,
  status         text NOT NULL CHECK (status IN ('open','completed','declined','cancelled')),
  closed_on      date,
  case_owner     text NOT NULL,
  next_action    text,
  CHECK ((status = 'open') = (closed_on IS NULL))
);

-- Links between parties. "guarantees" points at an account instead of a party.
CREATE TABLE bank.relationship (
  relationship_id   text PRIMARY KEY,
  from_party_id     text NOT NULL REFERENCES bank.party,
  link              text NOT NULL CHECK (link IN ('owns','works_for','family_of','referred_by','guarantees')),
  to_party_id       text REFERENCES bank.party,
  to_account_id     text REFERENCES bank.account,
  source            text NOT NULL,
  permitted_purpose text NOT NULL CHECK (permitted_purpose IN ('sales_context','service_only')),
  valid_from        date NOT NULL,
  valid_to          date,
  CHECK ((link = 'guarantees') = (to_account_id IS NOT NULL)),
  CHECK ((to_party_id IS NULL) <> (to_account_id IS NULL)),
  CHECK (link NOT IN ('guarantees','referred_by') OR permitted_purpose = 'service_only')
);

-- The newest row for a customer, channel and purpose wins. No row means no permission.
CREATE TABLE bank.contact_permission (
  customer_id text NOT NULL REFERENCES bank.customer,
  channel     text NOT NULL CHECK (channel IN ('whatsapp','phone','email')),
  purpose     text NOT NULL CHECK (purpose IN ('marketing','requested_service')),
  recorded_at timestamptz NOT NULL,
  granted     boolean NOT NULL,
  wording     text NOT NULL,
  PRIMARY KEY (customer_id, channel, purpose, recorded_at)
);

-- ---------------------------------------------------------------- crm

-- An inbound WhatsApp row opens the 24-hour reply window.
CREATE TABLE crm.interaction (
  interaction_id text PRIMARY KEY,
  customer_id    text NOT NULL REFERENCES bank.customer,
  rm_id          text NOT NULL REFERENCES bank.rm,
  channel        text NOT NULL CHECK (channel IN ('call','whatsapp','branch','email')),
  direction      text NOT NULL CHECK (direction IN ('inbound','outbound')),
  occurred_at    timestamptz NOT NULL,
  language       text NOT NULL CHECK (language IN ('en','hinglish')),
  body           text NOT NULL                   -- note, message or transcript
);

-- What a customer said. Only confirmed rows count as evidence.
CREATE TABLE crm.fact (
  fact_id        text PRIMARY KEY,
  customer_id    text NOT NULL REFERENCES bank.customer,
  interaction_id text NOT NULL REFERENCES crm.interaction,
  kind           text NOT NULL CHECK (kind IN
                   ('interest','need','refusal','deferral','withdrawal','secured_preference','enquiry_closed')),
  product_id     text NOT NULL REFERENCES config.product, -- for a need: the product it matches
  stated_at      timestamptz NOT NULL,
  quote          text NOT NULL,                  -- exact words from interaction.body
  purpose        text,                           -- home_repairs, wedding, course_fees, moving, ...
  use_of_funds   text CHECK (use_of_funds IN ('personal','business')),
  amount         numeric(14,2),
  term_months    integer,
  needed_on      date,
  lump_sum       boolean,                        -- term deposits: null = not yet known
  defer_until    date,
  status         text NOT NULL CHECK (status IN ('proposed','confirmed','rejected')),
  decided_by     text REFERENCES bank.rm,
  decided_at     timestamptz,
  proposed_value jsonb,                          -- what the AI first extracted, if the RM changed it
  model_version  text,                           -- null when an RM entered the fact
  CHECK ((status = 'proposed') = (decided_by IS NULL)),
  CHECK ((status = 'proposed') = (decided_at IS NULL)),
  CHECK (kind <> 'deferral' OR defer_until IS NOT NULL)
);

-- Promises and other work for the RM.
CREATE TABLE crm.task (
  task_id        text PRIMARY KEY,
  customer_id    text NOT NULL REFERENCES bank.customer,
  rm_id          text NOT NULL REFERENCES bank.rm,
  product_id     text REFERENCES config.product,
  kind           text NOT NULL CHECK (kind IN ('promise','follow_up')),
  description    text NOT NULL,
  due_on         date NOT NULL,
  status         text NOT NULL CHECK (status IN ('open','done','cancelled')),
  interaction_id text REFERENCES crm.interaction,
  confirmed_at   timestamptz NOT NULL,
  closed_at      timestamptz,
  CHECK ((status = 'open') = (closed_at IS NULL))
);

CREATE TABLE crm.value_tier (
  customer_id   text NOT NULL REFERENCES bank.customer,
  as_of_month   date NOT NULL,
  relationship_value numeric(16,2),   -- everything held with or owed to the bank at that month end
  tier          text NOT NULL CHECK (tier IN ('1','2','3','insufficient_history')),
  PRIMARY KEY (customer_id, as_of_month),
  CHECK ((tier = 'insufficient_history') = (relationship_value IS NULL))
);

CREATE TABLE crm.query_run (
  run_id        text PRIMARY KEY,
  rm_id         text NOT NULL REFERENCES bank.rm,
  asked_at      timestamptz NOT NULL,
  query_text    text NOT NULL,
  filters       jsonb NOT NULL,                  -- as shown to the RM, after any correction
  rule_version  text NOT NULL REFERENCES config.rule_set,
  model_version text                             -- null when AI is switched off
);

CREATE TABLE crm.recommendation (
  recommendation_id text PRIMARY KEY,
  run_id            text NOT NULL REFERENCES crm.query_run,
  customer_id       text NOT NULL REFERENCES bank.customer,
  product_id        text NOT NULL REFERENCES config.product,
  disposition       text NOT NULL CHECK (disposition IN
                      ('service_existing','exclude','defer','no_current_recommendation','needs_information','recommendable')),
  reason_code       text NOT NULL,
  band              text CHECK (band IN ('high','medium','low')),
  position          integer CHECK (position > 0), -- null when not in the returned list
  left_out_reason   text,                         -- why a recommendable customer is not in the list
  rm_notes          text[] NOT NULL DEFAULT '{}', -- cheaper_option, borrow_and_deposit
  explanation       jsonb NOT NULL DEFAULT '{}',  -- rules checked and points, as they stood when shown
  UNIQUE (run_id, customer_id, product_id),
  CHECK ((disposition = 'recommendable') = (band IS NOT NULL))
);

CREATE TABLE crm.recommendation_fact (
  recommendation_id text NOT NULL REFERENCES crm.recommendation,
  fact_id           text NOT NULL REFERENCES crm.fact,
  PRIMARY KEY (recommendation_id, fact_id)
);

CREATE TABLE crm.message_draft (
  draft_id          text PRIMARY KEY,
  recommendation_id text NOT NULL REFERENCES crm.recommendation,
  language          text NOT NULL CHECK (language IN ('en','hinglish')),
  based_on          jsonb NOT NULL,
  body              text NOT NULL,
  edited_body       text,
  check_results     jsonb NOT NULL,
  status            text NOT NULL CHECK (status IN ('draft','blocked','approved','simulated_sent','discarded')),
  model_version     text,
  created_at        timestamptz NOT NULL
);

CREATE TABLE crm.rm_action (
  action_id         text PRIMARY KEY,
  recommendation_id text NOT NULL REFERENCES crm.recommendation,
  rm_id             text NOT NULL REFERENCES bank.rm,
  action            text NOT NULL CHECK (action IN ('accepted','overridden','dismissed','simulated_send')),
  reason            text,
  acted_at          timestamptz NOT NULL
);

-- What happened after a suggestion. This is the record a trained model would later learn from.
CREATE TABLE crm.outcome (
  outcome_id        text PRIMARY KEY,
  recommendation_id text NOT NULL REFERENCES crm.recommendation,
  rm_id             text NOT NULL REFERENCES bank.rm,
  outcome           text NOT NULL CHECK (outcome IN ('spoke','interested','not_interested','bought')),
  recorded_at       timestamptz NOT NULL
);

CREATE TABLE crm.audit_event (
  event_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  occurred_at timestamptz NOT NULL,
  rm_id       text REFERENCES bank.rm,
  event       text NOT NULL,                     -- access_denied, fact_corrected, draft_blocked, ai_switched_off, ...
  details     jsonb NOT NULL
);

-- One row for every question put to the assistant: what it did, how long it took, what it cost.
CREATE TABLE crm.agent_run (
  run_id        text PRIMARY KEY,
  session_id    text NOT NULL,
  rm_id         text NOT NULL REFERENCES bank.rm,
  asked_at      timestamptz NOT NULL,
  question      text NOT NULL,
  answer        text NOT NULL,
  steps         jsonb NOT NULL,                 -- tool calls in order, with inputs and a result summary
  model_version text,                           -- null when the keyword planner answered
  input_tokens  integer NOT NULL DEFAULT 0,
  output_tokens integer NOT NULL DEFAULT 0,
  cost_usd      numeric(10,5) NOT NULL DEFAULT 0,
  duration_ms   integer NOT NULL,
  kind          text NOT NULL DEFAULT 'question' CHECK (kind IN ('question','call','edit')),
  mode          text NOT NULL DEFAULT 'keyword',   -- claude, keyword (no model) or fallback
  rule_version  text,
  trace         jsonb NOT NULL DEFAULT '[]',       -- every planning decision, model call, tool call and check, in order
  results       jsonb NOT NULL DEFAULT '[]',       -- what the tools returned, so a conversation can be reopened
  memory        jsonb NOT NULL DEFAULT '{}'        -- what a follow-up refers back to, after this question
);

CREATE INDEX ON bank.party_portfolio (portfolio_code);
CREATE INDEX ON bank.account_holder (party_id);
CREATE INDEX ON crm.interaction (customer_id, occurred_at);
CREATE INDEX ON crm.fact (customer_id, product_id, stated_at);
CREATE INDEX ON crm.task (rm_id, status, due_on);
CREATE INDEX ON bank.txn (account_id, posted_on);
CREATE INDEX ON bank.application (customer_id);
CREATE INDEX ON bank.relationship (from_party_id);
CREATE INDEX ON bank.relationship (to_party_id);
CREATE INDEX ON crm.task (customer_id);

-- Every screen reads by customer or account; without these each read scans the whole table.
CREATE INDEX ON bank.party_portfolio (portfolio_code);
CREATE INDEX ON bank.account_holder (party_id);
CREATE INDEX ON bank.txn (account_id, posted_on);
CREATE INDEX ON crm.interaction (customer_id, occurred_at);
CREATE INDEX ON crm.fact (customer_id);
CREATE INDEX ON crm.task (customer_id);
