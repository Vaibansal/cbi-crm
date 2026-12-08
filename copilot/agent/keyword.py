"""A planner with no language model: it reads keywords and drives the same tools.

It is what runs when AI is switched off or unreachable. It understands far less than the model,
and says so, but every list, rule and draft it returns is the same."""
from __future__ import annotations

import re

from .brain import Step, ToolCall, Turn

PRODUCT_WORDS = {"TD": r"term deposit|fixed deposit|\bfds?\b", "OD": r"overdraft|against (a |the |their )?deposit",
                 "AL": r"\b(auto|car|vehicle) loans?\b|\b(buy|new) (a )?car\b", "HL": r"home loans?|housing loans?|mortgage",
                 "CC": r"credit cards?", "PL": r"personal loan|\bloan\b"}
NOT_OFFERED = r"gold loan|insurance|mutual fund|\bsip\b|business loan|education loan|demat"
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10, "fifteen": 15, "twenty": 20}
STOP_WORDS = {"What", "Who", "Show", "Give", "Find", "Draft", "Create", "Tell", "Same", "Only", "And", "The", "Should",
              "Can", "Calculate", "Personal", "Loan", "Term", "Deposit", "WhatsApp", "Search", "Today", "My", "Make",
              "How", "Is", "Are", "For", "With", "Top", "List", "Do", "Please", "Customers", "Overdraft", "Monday", "January",
              "Why", "Which", "Does", "Policy", "Rule", "May", "Message", "Anyone", "Whom"}
CAN_RANK = "I can rank personal loans, auto loans, home loans, credit cards, term deposits and overdrafts."
HELP = ("I couldn't follow that. Try: \"top 5 for an auto loan with messages\", \"what should I do today\", "
        "\"only business owners\", "
        "\"what should I discuss with <name>\", \"why isn't <name> on my list\", \"what are my tasks today\" "
        "or \"who else is worth exploring\".")


def product_of(text: str) -> str | None:
    return next((p for p, pattern in PRODUCT_WORDS.items() if re.search(pattern, text, re.I)), None)


def person_in(text: str, rm_name: str) -> str | None:
    """A capitalised name in the sentence, skipping words that merely start it."""
    for match in re.finditer(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b", text):
        words = [w for w in match.group(0).split() if w not in STOP_WORDS]
        if words and " ".join(words) not in rm_name:
            return " ".join(words)
    return None


class KeywordBrain:
    name = "keyword"
    model = None

    def __init__(self, rm_names: list[str] | None = None):
        self.rm_names = rm_names or []
        self.usage = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}

    def _call(self, turn: Turn, name: str, args: dict) -> Step:
        call = ToolCall(f"kw_{len(turn.history)}_{len(turn.results)}", name, args)
        return Step(calls=[call], content=[{"type": "tool_use", "id": call.id, "name": name, "input": args}])

    def _say(self, text: str) -> Step:
        return Step(text=text, content=[{"type": "text", "text": text}])

    def next_step(self, turn: Turn) -> Step:
        text, low = turn.question, turn.question.lower()
        done = {r["name"]: r for r in turn.results}
        failed = next((r for r in turn.results if not r["result"]["ok"]), None)
        if failed:
            return self._say(failed["result"]["message"])

        other = next((n for n in self.rm_names if n != turn.rm["name"] and n.split()[0].lower() in low), None)
        refine = bool(turn.memory.get("lead_filters")) and re.search(
            r"business owner|salaried|professional|only|instead|make it|same|again|all customers|high likelihood|top \w+|all tiers|term deposit|overdraft|(auto|car|home) loan|credit card", low)
        wants_list = bool(re.search(r"\btop\b|\blist\b|customers|leads|likely|who (should|can|do) i", low)) or bool(refine)
        # "Who might want a home loan?" is a list too: a product is named and no one in particular.
        wants_list = wants_list or bool(product_of(low) and re.search(r"^(who|anyone|which)\b", low))
        wants_messages = bool(re.search(r"message|whatsapp|draft", low))
        person = person_in(text, turn.rm["name"])

        if found := re.search(NOT_OFFERED, low):
            return self._say(f"I can't rank {found.group(0)}. {CAN_RANK}")
        if re.search(r"what should i do|my day|who needs me|next best action|today'?s plan", low) and not person:
            return self._plan(turn, done)
        why = re.search(r"^why\b|\bwhy (is|isn|can|does|not|was)|not (on|in) (the|my) list", low)
        if why and (person or turn.memory.get("customer")):
            return self._why(turn, done, person, product_of(low) or "PL")
        if re.search(r"explore|who else|no stated need", low):
            return self._explore(done, turn)
        if re.search(r"\btasks?\b|promises?|due today|follow.?ups?", low) and not person:
            return self._tasks(done, turn)
        if re.search(r"\bemi\b|instal?ment", low) and (found := self._amount_and_term(low)):
            if "calculate_emi" not in done:
                return self._call(turn, "calculate_emi", {"amount": found[0], "months": found[1]})
            d = done["calculate_emi"]["result"]["data"]
            return self._say(f"{d['emi']} a month at {d['annual_rate_pct']}% a year, {d['total_repaid']} in total. Illustration, not an approval.")
        if other:
            if "find_leads" not in done:
                return self._call(turn, "find_leads", {"product": product_of(low) or "PL", "portfolio_owner": other})
        if wants_list and not (person and not refine and re.search(r"discuss|about|offer", low)):
            return self._leads(turn, done, low, wants_messages)
        if person or (turn.memory.get("customer") and re.search(r"\b(her|him|them|they|she|he)\b", low)):
            return self._customer(turn, done, person, wants_messages)
        if wants_messages and turn.memory.get("lead_ids"):
            return self._leads(turn, done, low, True)
        return self._say(HELP)

    # ---------------------------------------------------------------- the few things it knows

    def _why(self, turn: Turn, done: dict, person: str | None, product: str) -> Step:
        customer_id = None if person else turn.memory.get("customer")
        if person:
            if "find_customer" not in done:
                return self._call(turn, "find_customer", {"name": person})
            matches = done["find_customer"]["result"]["data"]["matches"]
            if len(matches) != 1:
                return self._say("Which one: " + ", ".join(m["name"] for m in matches) + "?" if matches
                                 else f"I can't find {person} in your portfolio.")
            customer_id = matches[0]["customer_id"]
        if "recommend_products" not in done:
            return self._call(turn, "recommend_products", {"customer_id": customer_id})
        advice = done["recommend_products"]["result"]["data"]
        found = next(p for p in advice["products"] if p["product"] == product)
        name, what = advice["name"], found["name"].lower()
        best = found.get("next_best")
        if found["status"] != "recommendable":
            told = f" {' '.join(best['facts'])} Next: {best['next']}" if best else ""
            return self._say(f"{name} is not suggested for a {what}: {found['reason'].lower()}.{told}")
        if found.get("held_back"):
            told = f" Next: {best['next']}" if best else ""
            return self._say(f"{name} suits a {what}, but is not on this month's list: {found['held_back'].lower()}.{told}")
        return self._say(f"{name} does qualify for a {what} ({found['band']} likelihood): {found['reason']}.")

    def _amount_and_term(self, low: str):
        amount = re.search(r"(\d+(?:\.\d+)?)\s*(lakh|lac)", low) or re.search(r"(?:rs\.?|₹)\s*([\d,]{5,})", low)
        term = re.search(r"(\d+)\s*(year|month)", low)
        if not amount or not term:
            return None
        value = float(amount.group(1).replace(",", "")) * (100000 if amount.lastindex == 2 else 1)
        return value, int(term.group(1)) * (12 if term.group(2) == "year" else 1)

    def _filters(self, turn: Turn, low: str) -> dict:
        filters = dict(turn.memory.get("lead_filters") or {"product": "PL"})
        filters.pop("portfolio_owner", None)
        if product := product_of(low):
            filters["product"] = product
        count = re.search(r"(?:top|make it|list|give me|show me)\s+(\d+|%s)\b" % "|".join(NUMBER_WORDS), low)
        if count:
            filters["limit"] = int(count.group(1)) if count.group(1).isdigit() else NUMBER_WORDS[count.group(1)]
        kinds = [k for k, p in {"business_owner": r"business", "salaried": r"salaried", "professional": r"professional"}.items()
                 if re.search(p, low)]
        if kinds:
            filters["work_types"] = kinds
        if re.search(r"everyone|any work|all work", low):
            filters.pop("work_types", None)
        if re.search(r"all tiers|not just high.value|any value|all customers", low):
            filters["high_value_only"] = False
        if re.search(r"high.likelihood|most likely only|only high band", low):
            filters["only_high_likelihood"] = True
        return filters

    def _leads(self, turn: Turn, done: dict, low: str, wants_messages: bool) -> Step:
        if "find_leads" not in done:
            return self._call(turn, "find_leads", self._filters(turn, low))
        data = done["find_leads"]["result"]["data"]
        ids = [lead["customer_id"] for lead in data["leads"]]
        drafting = wants_messages or turn.memory.get("wants_messages")
        if drafting and ids and "draft_messages" not in done:
            return self._call(turn, "draft_messages", {"customer_ids": ids, "product": data["filters"]["product"]})
        asked = data["filters"]["limit"]
        if not ids:
            return self._say(f"No one qualifies on those filters. {data['left_out_total']} customers with something on record were left out, with reasons.")
        parts = [f"{len(ids)} of your customers {'qualifies' if len(ids) == 1 else 'qualify'}" + (f", fewer than the {asked} you asked for" if len(ids) < asked else "")
                 + f". First is {data['leads'][0]['name']}: {data['leads'][0]['why']}."]
        if drafting:
            ready = sum(d["status"] == "draft" for d in done["draft_messages"]["result"]["data"]["drafts"])
            parts.append(f"{ready} {'message is' if ready == 1 else 'messages are'} ready for your approval; nothing is sent.")
        if noted := [lead["name"] for lead in data["leads"] if lead["notes"]]:
            parts.append(f"Check the private note for {', '.join(noted)} first.")
        return self._say(" ".join(parts))

    def _customer(self, turn: Turn, done: dict, person: str | None, wants_messages: bool) -> Step:
        customer_id = None if person else turn.memory.get("customer")
        if person:
            if "find_customer" not in done:
                return self._call(turn, "find_customer", {"name": person})
            matches = done["find_customer"]["result"]["data"]["matches"]
            if not matches:
                return self._say(f"I can't find {person} in your portfolio.")
            if len(matches) > 1:
                return self._say("Which one: " + ", ".join(m["name"] for m in matches) + "?")
            customer_id = matches[0]["customer_id"]
        if "recommend_products" not in done:
            return self._call(turn, "recommend_products", {"customer_id": customer_id})
        if "get_transaction_insights" not in done:
            return self._call(turn, "get_transaction_insights", {"customer_id": customer_id})
        advice = done["recommend_products"]["result"]["data"]
        pitch = [p for p in advice["products"] if p["status"] == "recommendable"]
        if wants_messages and pitch and "draft_messages" not in done:
            return self._call(turn, "draft_messages", {"customer_ids": [customer_id], "product": pitch[0]["product"]})
        parts = []
        if advice["promises_due"]:
            parts.append(f"Start with your promise to {advice['name']}: {advice['promises_due'][0]['what']}.")
        if pitch:
            parts.append("Discuss " + ", then ".join(f"{p['name'].lower()} ({p['reason']})" for p in pitch) + ".")
        else:
            parts.append(f"There is nothing to pitch to {advice['name']} right now.")
            payments = done["get_transaction_insights"]["result"]["data"]["larger_payments"]
            if payments:
                parts.append(f"Their account shows a recent payment to {payments[0]['payee']}, which is worth a question, not a pitch.")
        parts += [note["text"] for note in advice["rm_notes"]]
        return self._say(" ".join(parts))

    def _plan(self, turn: Turn, done: dict) -> Step:
        if "plan_my_day" not in done:
            return self._call(turn, "plan_my_day", {})
        rows = done["plan_my_day"]["result"]["data"]["actions"]
        if not rows:
            return self._say("Nothing needs you right now.")
        listed = "; ".join(f"{r['name']}: {r['title']}" for r in rows[:3])
        return self._say(f"Start here. {listed}.")

    def _tasks(self, done: dict, turn: Turn) -> Step:
        if "get_todays_tasks" not in done:
            return self._call(turn, "get_todays_tasks", {})
        tasks = done["get_todays_tasks"]["result"]["data"]["tasks"]
        if not tasks:
            return self._say("You have no open promises or follow-ups.")
        listed = "; ".join(f"{t['name']}: {t['description']} ({t['urgency'].replace('_', ' ')})" for t in tasks[:5])
        return self._say(f"{len(tasks)} open. {listed}.")

    def _explore(self, done: dict, turn: Turn) -> Step:
        if "find_worth_exploring" not in done:
            return self._call(turn, "find_worth_exploring", {"limit": 5})
        rows = done["find_worth_exploring"]["result"]["data"]["customers"]
        listed = " ".join(f"{r['name']}: {r['signal']}. Ask: {r['question']}" for r in rows[:3])
        return self._say(f"These are not leads, only people worth a question. {listed}")

