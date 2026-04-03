import requests
import json
import re

#from ollama import chat

#Configuration
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "gemma3:1b"       #qwen3:4b was too slow on my machine and qwen2:0.5b and qwen2:1.5b was too weak 


# Part 0: Core Ollama helper
def ollama_chat(messages: list[dict], model: str = MODEL_NAME) -> str:
    #Sends a list of chat messages to local Ollama and return the reply text
    payload = {
    "model": model,
    "messages": messages,
    "stream": False
}
    r = requests.post(OLLAMA_URL, json=payload, timeout=120)
    r.raise_for_status()
    data = r.json()
    return data["message"]["content"]


# Web search helpers (Task 2 and Task 3)
def search_web(query: str, k: int = 5) -> list[dict]:
    #Returns up to k search results as dicts with title, url, snippet
    from ddgs import DDGS
    with DDGS() as ddgs:
        results = ddgs.text(query, max_results=k)
        return [
            {
                "title": r.get("title", ""),
                "url": r.get("href", ""),
                "snippet": r.get("body", ""),
            }
            for r in results
        ]


def build_context(results: list[dict], k: int = 3) -> str:
    #Concatenates the top-k search results into a numbered context block
    return "\n\n".join(
        f"[{i}] {x['title']}\nURL: {x['url']}\nSnippet: {x['snippet']}"
        for i, x in enumerate(results[:k], 1)
    )

#shared JSON schema description (same for all system prompts)
JSON_SCHEMA = """
{
  "destination":    "<short destination or city name>",
  "query_type":     "<one of: DestinationInfo | TripPlanning | Transport | Weather | Safety | General>",
  "answer":         "<2-4 sentences>",
  "travel_tips":    ["<tip 1>", "<tip 2>", "..."],
  "source_titles":  ["<source 1>", "..."],
  "grounded":       <true | false>
}
""".strip()


# Task 1: Baseline (ungrounded) system prompt (Prompt v1)
SYSTEM_BASELINE = f"""
You are a knowledgeable travel assistant.
Answer the user's travel question from your own knowledge.
Rules:
- Output STRICT JSON only. No markdown fences, no extra text, no commentary.
- Use exactly this schema:
{JSON_SCHEMA}
- Set grounded to false because no external context is provided.
- source_titles should list any well-known sources you drew on (e.g. "Lonely Planet", "Wikipedia").
- Do NOT invent specific prices, transport schedules, or visa requirements you are uncertain about.
""".strip()


def answer_travel_question_v1(user_query: str) -> dict:
    #Baseline local travel QA no web retrieval
    messages = [
        {"role": "system", "content": SYSTEM_BASELINE},
        {"role": "user",   "content": user_query},
    ]
    raw = ollama_chat(messages)
    return _safe_json_parse(raw, user_query)


# Task 2: Web-grounded system prompt  (Prompt v2)
SYSTEM_GROUNDED_V2 = f"""
You are a grounded travel assistant.
You are given retrieved web context. Use ONLY that context for factual claims.
Rules:
- Output STRICT JSON only. No markdown fences, no extra text, no commentary.
- Use exactly this schema:
{JSON_SCHEMA}
- Set grounded to true only when the context contains relevant facts.
- If context is missing, insufficient, or contradictory, set grounded to false and say so in the answer field.
- Do NOT invent weather forecasts, prices, opening hours, transport rules, or visa details.
- Populate source_titles from the titles in the provided context snippets.
""".strip()


def answer_travel_question_v2(user_query: str) -> dict:
    #Web-grounded QA retrieves snippets then answers with grounding
    results = search_web(user_query + " official tourism transport weather", k=5)
    ctx = build_context(results, k=3)
    messages = [
        {"role": "system", "content": SYSTEM_GROUNDED_V2},
        {
            "role": "user",
            "content": f"Question: {user_query}\n\nContext:\n{ctx}",
        },
    ]
    raw = ollama_chat(messages)
    return _safe_json_parse(raw, user_query)


# Task 3: Mini RAG pipeline  (final answer_travel_question function)
SYSTEM_GROUNDED = f"""
You are a grounded travel assistant.
Use ONLY the provided context for factual claims.
If context is missing or insufficient, say so clearly and set grounded to false.
Output JSON only with the required schema and absolutely nothing else.
Schema:
{JSON_SCHEMA}
""".strip()

REPAIR_PROMPT = """
The previous response was not valid JSON. Return only the corrected JSON with no extra text.
The required schema is:
{schema}
Previous response:
{raw}
""".strip()


def _safe_json_parse(raw: str, user_query: str) -> dict:
    # Strip accidental markdown fences
    cleaned = re.sub(r"```(?:json)?|```", "", raw).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # ---- Repair attempt ------------------------------------------------
        repair_msg = REPAIR_PROMPT.format(schema=JSON_SCHEMA, raw=cleaned)
        repaired_raw = ollama_chat(
            [
                {"role": "system", "content": "You are a JSON repair assistant. Output only valid JSON."},
                {"role": "user",   "content": repair_msg},
            ]
        )
        repaired_cleaned = re.sub(r"```(?:json)?|```", "", repaired_raw).strip()
        try:
            return json.loads(repaired_cleaned)
        except json.JSONDecodeError:
            # Last-resort fallback: return a safe error dict
            return {
                "destination": "unknown",
                "query_type": "General",
                "answer": "Could not parse model response as JSON.",
                "travel_tips": [],
                "source_titles": [],
                "grounded": False,
                "_raw": repaired_cleaned,
            }


def answer_travel_question(user_query: str) -> dict:
    """
    Pipeline (from lab description):
      1. Receive user travel question
      2. Call search_web() to retrieve candidate snippets
      3. Keep the top-3 most relevant snippets (simple positional top-k)
      4. Build prompt: system instructions + user question + retrieved context
      5. Call local Ollama model
      6. Parse and validate JSON and repair once if needed
    """
    #Retrieve and select top-k snippets
    raw_results = search_web(user_query + " official tourism transport weather", k=5)
    ctx = build_context(raw_results, k=3)

    #Build messages
    messages = [
        {"role": "system", "content": SYSTEM_GROUNDED},
        {
            "role": "user",
            "content": f"Question: {user_query}\n\nContext:\n{ctx}",
        },
    ]

    #Generate grounded answer
    raw = ollama_chat(messages)

    #Validate JSON (repair if needed)
    return _safe_json_parse(raw, user_query)


# Test runner
TEST_QUERIES = [
    "Plan a 2-day first-time trip to Istanbul with a moderate budget.",
    "How can I get from Istanbul Airport to Sultanahmet?",
    "What should I pack for Cairo this weekend?",
    "Are museums in Paris open late on Tuesdays?",
]


def run_tests():
    #Runs all test queries for v1, v2, and Task 3 and saves results to results.json
    output = {
        "v1_baseline": {},
        "v2_grounded": {},
        "task3_rag":   {},
    }

    for q in TEST_QUERIES:
        key = q[:60]
        print(f"\n{'='*60}")
        print(f"Query: {q}")

        print("  → v1 (baseline)...")
        output["v1_baseline"][key] = answer_travel_question_v1(q)

        print("  → v2 (grounded)...")
        output["v2_grounded"][key] = answer_travel_question_v2(q)

        print("  → Task 3 (RAG pipeline)...")
        output["task3_rag"][key] = answer_travel_question(q)

    with open("results.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print("\nResults saved to results.json")
    return output


if __name__ == "__main__":
    run_tests()
