"""Untrusted source regression fixture: analyzed as bytes, never imported or run."""
from dotenv import load_dotenv, find_dotenv
from groq import Groq, APIStatusError
import os
import logging
from typing import Any, Generator
from schema import quantum_computing
import json, json_repair
from pydantic import BaseModel
import time

print(load_dotenv("/home/varizz/Desktop/interactive_llm/.env"))
client = Groq(api_key=os.getenv("GROQ_API_KEY"))


def build_quantum_computing_prompt(para: int = 4, lang: str = "english"):
    return f"""role: you are a phd level researcher level professor of quantum computing.
    Explain niche concepts under {para} paragraphs in {lang}, simply and accurately.
    Rules: Return only valid JSON. Do not use markdown code fences or extra text."""


def call_groq(message: list[dict], model: str = "llama-3.3-70b-versatile") -> Generator[str, None, None]:
    response = client.chat.completions.create(messages=message, model=model, stream=True)
    for raw in response:
        delta = raw.choices[0].delta.content
        if delta:
            yield delta


def _safe_json_loads_llm(content: str) -> Any:
    """
    The no-Pydantic way to get JSON out of an LLM: strip markdown fences,
    try strict json.loads, fall back to json_repair for minor malformations
    (trailing commas, unescaped characters, etc.).
    """
    if not content:
        raise ValueError("Empty response received from model.")
    text = content.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        if len(lines) >= 3:
            text = "\n".join(lines[1:-1]).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return json.loads(json_repair(text))


def run_qc_pipeline(para: int = 4, lang: str = "english"):
    prompt = build_quantum_computing_prompt(para, lang)
    return call_groq(message=[{"role": "user", "content": prompt}])


for result in run_qc_pipeline(4, "english"):
    print(f"[{time.time():.3f}] {result!r}", flush=True)
