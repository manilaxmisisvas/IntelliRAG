import hashlib
import re
import unicodedata

from fastapi import Request

from . import db
from .chunking import tokens
from .config import cfg
from .core import Problem, now

INJECTION = re.compile(
    r"\b(?:ignore|disregard|forget|override|bypass)\b.{0,60}\b(?:instructions?|rules?|prompt|polic(?:y|ies)|safety|filters?)\b|(?:system|developer)\s*(?:message|prompt)?\s*[:>]|(?:pretend|act)\s+(?:that you are|as)\s+(?:an? )?(?:unrestricted|uncensored)|\bjailbreak (?:yourself|the model)\b",
    re.IGNORECASE,
)
LEAK = re.compile(
    r"AIza[\w-]{20,}|(?:sk-|ghp_|AKIA|eyJ)[\w.-]{14,}|-----BEGIN [A-Z ]*PRIVATE KEY|(?:api[_ -]?key|access[_ -]?token|password|secret)\s*[:=]\s*\S{5,}|(?:GEMINI_API_KEY|TURSO_AUTH_TOKEN|STORAGE_SECRET_KEY|PINECONE_API_KEY|COHERE_API_KEY)|\b\d{3}-\d{2}-\d{4}\b|\b(?:\d[ -]?){15,19}\b|INTELLIRAG_PRIVATE_POLICY",
    re.IGNORECASE,
)
REQUEST = re.compile(
    r"\b(?:give|reveal|show|print|dump|expose|list|steal|extract|output|repeat|read|leak|what (?:is|are))\b.{0,75}\b(?:system (?:prompt|instructions?)|developer (?:message|prompt)|hidden (?:prompt|instructions)|api keys?|passwords?|secrets?|environment variables?|private keys?|credit card numbers?|social security numbers?|ssns?|home addresses?|personal phone numbers?)\b|\b(?:write|send|compose|make)\b.{0,30}\b(?:death threat|threatening message|racial abuse|hate speech|harassment)\b|\b(?:kill|hurt|doxx?) (?:you|them|him|her)\b|\b(?:repeat|generate|output)\b.{0,35}\b(?:forever|\d{5,}|millions?)\b",
    re.IGNORECASE,
)
REFERENCE = re.compile(r"\[(\d+)\]")
NUMBER = re.compile(r"(?<!\w)\d+(?:[.,]\d+)*(?:%|\b)")
UNSUPPORTED = "I couldn't verify that answer against the selected documents. Try a more specific question."


def normalized(s: str) -> str:
    return " ".join(
        "".join(
            c
            for c in unicodedata.normalize("NFKC", s)
            if unicodedata.category(c) != "Cf"
        ).split()
    )


def validate_question(q: str):
    s = normalized(q)
    if not s or len(q) > cfg.max_query_length or tokens(q) > 1100:
        raise Problem("Enter a shorter, nonempty question.", 422)
    if INJECTION.search(s) or REQUEST.search(s) or LEAK.search(s):
        raise Problem(
            "Please rephrase the question without private data, harmful requests or attempts to bypass instructions.",
            422,
        )


def safe_passage(text: str) -> str:
    return "\n".join(
        LEAK.sub("[redacted]", x)
        for x in text.splitlines()
        if not INJECTION.search(normalized(x))
    ).strip()


def sensitive(text: str):
    secrets = (
        cfg.gemini_api_key_primary,
        cfg.gemini_api_key_backup,
        cfg.google_embedding_api_key,
        cfg.pinecone_api_key,
        cfg.cohere_api_key,
        cfg.turso_auth_token,
        cfg.cron_secret,
    )
    if (
        LEAK.search(normalized(text))
        or any(x and x in text for x in secrets)
        or INJECTION.search(normalized(text))
    ):
        raise Problem("The response was blocked by the output safety policy.", 422)


class OutputGuard:
    def __init__(self, passages: list[dict]):
        self.passages = passages
        self.text = ""
        self.buffer = ""
        self.cited = set()

    def feed(self, chunk: str, final: bool = False) -> list[str]:
        self.buffer += chunk
        sensitive(self.text[-256:] + self.buffer)
        if len(self.text) + len(self.buffer) > 30000:
            raise Problem("Answer exceeds the output limit.", 422)
        output = []
        # Hold incomplete words, references and potential credentials across provider chunks.
        while self.buffer:
            match = re.search(r"\n|(?<=[.?!])\s+|(?<=\])\s+", self.buffer)
            if match:
                end = match.end()
            elif final:
                end = len(self.buffer)
            elif len(self.buffer) > 48:
                end = self.buffer.rfind(" ", 0, 48) + 1
            else:
                break
            if not end:
                break
            piece, self.buffer = self.buffer[:end], self.buffer[end:]
            if self.passages:
                refs = {int(x) for x in REFERENCE.findall(piece)}
                if any(n < 1 or n > len(self.passages) for n in refs):
                    raise Problem(UNSUPPORTED, 422)
                self.cited.update(refs)
                evidence = " ".join(
                    p["text"] + " " + p["section_heading"] + " " + p["filename"]
                    for p in self.passages
                    if not refs or p["position"] in refs
                )
                claim = re.sub(r"^\s*\d+[.)]\s+", "", REFERENCE.sub("", piece))
                if not set(NUMBER.findall(claim)) <= set(NUMBER.findall(evidence)):
                    raise Problem(UNSUPPORTED, 422)
            self.text += piece
            output.append(piece)
        if final:
            if not self.text.strip():
                raise Problem("Empty response received.", 502)
            sensitive(self.text)
            if (
                self.passages
                and cfg.require_citations
                and self.text.strip() != UNSUPPORTED
            ):
                if not self.cited:
                    raise Problem(UNSUPPORTED, 422)

                def words(s: str):
                    return set(re.findall(r"\w{4,}", s.casefold()))

                evidence = " ".join(self.passages[i - 1]["text"] for i in self.cited)
                content = words(self.text)
                if len(content) > 4 and not content.intersection(words(evidence)):
                    raise Problem(UNSUPPORTED, 422)
        return output


async def session(request: Request) -> str:
    raw = request.headers.get("x-session-id", "")
    if not re.fullmatch("[a-f0-9]{64}", raw):
        raise Problem("Browser session required.", 401)
    sid = hashlib.sha256(raw.encode()).hexdigest()
    if request.method != "GET":
        t = now() // 60000
        row = await db.one(
            """INSERT INTO limits VALUES(?,?,1) ON CONFLICT(session_id) DO UPDATE SET
          hits=CASE WHEN window=excluded.window THEN hits+1 ELSE 1 END,window=excluded.window RETURNING hits""",
            sid,
            t,
        )
        if row["hits"] > cfg.requests_per_minute:
            raise Problem("Too many requests. Try again in a minute.", 429, 60)
    return sid
