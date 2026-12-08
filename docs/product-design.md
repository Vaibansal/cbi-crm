# Product design: who to talk to, about what, and why

Status: **built.** All thresholds are our own starting values for CBI Bank.

## 1. The job

A relationship manager (RM) has about 500 customers and a few useful conversations a day. The question is not
"who asked for a loan?", which an inbox answers. It is "**who is worth speaking to now, about what, and how do I
open the conversation?**"

The first version listed a customer only if they said something. In the demo RM's 55 high-value customers that gave
7 personal loan leads, no deposit leads and nothing at all for products such as auto loans.

## 2. Principles

1. **Eligibility is a rule, never a guess.** A model or a pattern cannot make an ineligible customer eligible.
2. **A pattern is a reason to ask, not a fact.** We never tell a customer what we think they are planning.
3. **Every name on a list can be explained** in the RM's words, with the records behind it.
4. **What a customer said beats what we inferred.**
5. **Service comes before selling.**
6. **No false precision.** Without purchase history there is no real probability, so we show none.

## 3. How a customer reaches a list

| Step | Question | Fails when |
|---|---|---|
| 1. Eligible | Does the bank's policy allow it? | Age, credit score, late payments, income, repayments |
| 2. Open | Is it reasonable to raise it now? | Declined, asked to wait, application open, already holds it |
| 3. Reason | Is there something that says now? | Neither asked nor enough signals |
| 4. Reachable | May we contact them this way? | No WhatsApp consent (the RM is told to call) |

Everyone who fails after having a reason is listed with why and what to do next.

## 4. Two kinds of lead

- **Asked:** the customer said so, in a confirmed statement. Scored as today.
- **Likely:** nothing said, but their records show a pattern.

A signal is **strong** (it points at this purchase) or **supporting** (it makes the purchase easier or more
plausible). A Likely lead needs **one strong signal, or two supporting ones**. A single supporting signal never
puts anyone on a list.

| Part | Points |
|---|---|
| Strong signal | 30 |
| Supporting signal | 12 |
| Most a Likely lead can score | 60 |

| Shown as | Likely | Asked (unchanged) |
|---|---|---|
| High | never | asked in the last 30 days, or a promise is open |
| Medium | 35 to 60 | mentioned a need in the last 90 days |
| Low | 24 to 34 | |

This gives two behaviours that can be said in one line each:

- A customer who asked recently (at least 66 points) **always** ranks above a pattern (at most 60).
- A strong pattern (two strong signals, 60) ranks above an old passing mention (at most 51).

A signal counts only inside its time window. Ties go to the most recent signal, then to relationship value.

## 5. Products and their signals

"Added" marks behaviour the demo data had to be extended to hold.

### Personal loan

Eligibility: as built.

| Signal | Strength | Window | Why it matters | Data |
|---|---|---|---|---|
| Wedding, home, education or moving payments of ₹50,000 or more | Strong | 90 days | A large plan is under way and may need more money | Have |
| Card balance above 40% of monthly income, two months running | Strong | 60 days | Costly debt a loan could replace | Added |
| A loan repayment finished | Supporting | 45 to 120 days | Monthly room has opened up | Have |
| Salary up 10% or more | Supporting | 6 months | Can carry more | Added |

Medical payments **never** count. Inferring a loan need from someone's illness is not acceptable.

### Auto loan (new)

Eligibility: age 21 or more and 65 or less when the loan ends; score 700+; no payment 30 days late; salary
₹30,000 a month or filed income ₹4,00,000 a year; all instalments within half of income; ₹1 lakh to ₹50 lakh over
12 to 84 months. Not if an auto loan is running with us.

| Signal | Strength | Window | Why it matters | Data |
|---|---|---|---|---|
| Payment to a car dealer | Strong | 90 days | A booking or test of the market | Added |
| A vehicle loan finished | Strong | 45 to 180 days | Natural time to change the car | Partly |
| Cab spend of ₹6,000 or more a month, three months | Supporting | 90 days | Travels a lot without a car | Added |
| Salary up 10% or more | Supporting | 6 months | Can carry an instalment | Added |

Fuel spend is deliberately **not** a signal: it says they already drive, not that they want another car.

### Home loan (new)

Eligibility: age 23 or more, 65 or less at the end; score 730+; no late payment; salary ₹50,000 a month or filed
income ₹6,00,000 a year; instalments within half of income. Not if a home loan is running with us.

| Signal | Strength | Window | Why it matters | Data |
|---|---|---|---|---|
| Payment to a builder, or a property booking or registration fee | Strong | 180 days | Buying has started | Added |
| Rent paid every month | Supporting | 6 months | Already carries a housing cost | Have |
| Salary up 10% or more | Supporting | 6 months | Borrowing capacity has grown | Added |
| Savings up by six months' income | Supporting | 6 months | A down payment may be building | Added |

### Credit card (new)

Eligibility: age 21 to 65; score 740+; no late payment; salary ₹30,000 a month or filed income ₹4,00,000 a year.
Not if they hold our card.

| Signal | Strength | Window | Why it matters | Data |
|---|---|---|---|---|
| Pays a card at another bank every month | Strong | 90 days | Already uses cards, not ours | Added |
| Travel bookings of ₹20,000 or more | Supporting | 90 days | Card benefits are relevant | Have |
| Salary credited to us | Supporting | 3 months | Easy to serve and repay | Have |

### Term deposit

Eligibility: as built.

| Signal | Strength | Window | Why it matters | Data |
|---|---|---|---|---|
| A deposit matured into savings | Strong | 30 days | Money is sitting with no plan | Have |
| One credit of three months' income or more, not salary | Strong | 30 days | New money to place | Added |
| Savings above twelve months' income for three months | Supporting | 90 days | Idle money earning little | Spread realistically |
| Savings rising three months in a row | Supporting | 90 days | A habit of putting money aside | Added |

### Overdraft against deposit

Eligibility: as built; needs a deposit in their sole name without a lien. It takes the personal loan signals,
because it is the cheaper way to meet the same need. Without such a deposit there is no overdraft lead.

### Anything else

For a product we do not offer or cannot rank (gold loan, insurance, mutual funds), the assistant says so and
names what it can rank. It does not substitute a different product silently. Investments and insurance are left
out on purpose: they need a suitability assessment we do not have.

## 6. Next best action

One action for every customer, chosen in this fixed order. The first that applies wins; up to two more are shown.

| Order | Situation | Action |
|---|---|---|
| 1 | A promise is due or overdue | Keep it |
| 2 | An application is waiting | Help finish it |
| 3 | KYC or a deposit ends within 30 days | Renew |
| 4 | Asked, and can be offered | Discuss that product |
| 5 | Asked, but something is missing | Get it: slips, consent, credit check |
| 6 | Likely lead | Open with a discovery question |
| 7 | No contact for 90 days | Check in |

Each action carries **what, why (the records) and how (call or message)**, with a button to set a reminder or record
what was received. A promise needs none: it is already on the task list.

"What should I do today?" lists these across the book in the same order, then by relationship value, with at most
three of any one kind so a pile of renewals cannot hide the people who asked.
"What should I discuss with Anita?" is the same engine for one person.

## 7. Messages

| | Asked | Likely |
|---|---|---|
| Written from | What they told us, past conversations | The occasion their records suggest, past conversations |
| Never mentions | Balances, income, rates, approval, health, family | The same, **and anything seen in their account** |
| Consent | Marketing, or service for a promised reply | Marketing only |
| RM sees | The quote | The signals, and a question to ask |

The first version used one approved wording per product, so every Likely message read the same. Messages are now
written one by one. Example for an auto loan Likely lead: "Hi Arvind, Neha here from CBI Bank. Hope the tomatoes on
the balcony are doing well. If a new car has been on your mind, shall I show you what an auto loan could look like?"

The occasion is used, the evidence is not: "a new car" is allowed, "your payment to the dealer" is not. The demo
assumes any wording may be sent. Real WhatsApp requires approved templates outside a 24-hour reply window, so a bank
would register a few template shapes with the personal parts as variables.

No second marketing message within 14 days of an approved one.

## 8. What the AI does and does not do

| Task | Done by | Why |
|---|---|---|
| Understand the question, including product and filters | AI | Language |
| Eligibility, signals, score, next best action | Rules | Must be repeatable and explainable |
| Message wording | AI, then code checks and a second AI check | Language, with limits |
| Read a call | AI, then the RM confirms | Misreads happen |
| Send, approve, record | The RM | Accountability |

## 9. Learning later, without pretending now

The signals and points above are judgement, not learned. To earn a model:

1. Every suggestion is already saved with its reasons.
2. The RM records the outcome on each lead: spoke, interested, not interested, bought.
3. With enough outcomes, a model replaces the points in one function. Eligibility stays as rules.

Step 2 is part of this build, so the loop exists from the start.

## 10. How we know it is right

| Check | Target |
|---|---|
| Hand-labelled customers per product, expected result and reason | All pass |
| A customer with no signal and no statement | Never on a list |
| A Likely message that reveals a signal | Never |
| Leads per product among 55 high-value customers | Enough for a top five, well short of everyone (about 6 to 15). Overdraft is smaller, at 3, because it needs a free deposit |

In a real bank the measures would be conversion of Likely against Asked and against a random sample, how often
RMs act on a suggestion, and opt-outs.

## 11. Demo data

- Behaviour is generated at general rates across all customers. Names are not picked to answer a question.
- The demo RM keeps two Asked personal loan leads, so a top five shows two Asked and three Likely.
- The other hand-written cases stay. Three who had asked for a personal loan moved to the second RM.

## 12. Limits

- Synthetic transactions: they show how the method works, not that these signals predict anything.
- Only accounts with us are visible. Money held elsewhere is unknown.
- Points and thresholds are untested starting values.

## 13. Build order (all four stages done)

| Stage | Contents | Done when |
|---|---|---|
| 1 | Signal engine, Asked and Likely, personal loan, deposit, overdraft, auto loan, data | Each returns a sensible list with reasons |
| 2 | Home loan and credit card | Added mostly through settings |
| 3 | Next best action on customer page, dashboard and chat | Every customer has one |
| 4 | Outcome capture, evaluation, README, demo script | Checks in section 10 pass |
