import os
from dotenv import load_dotenv

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
MODEL = os.getenv("MODEL", "openai/gpt-oss-20b")
MAX_TOKENS = int(os.getenv("MAX_TOKENS", "1024"))
REASONING_EFFORT = os.getenv("REASONING_EFFORT", "low")
TIMEOUT_S = float(os.getenv("TIMEOUT_S", "5"))
LATENCY_TARGET_MS = int(os.getenv("LATENCY_TARGET_MS", "800"))
LOG_FILE = os.getenv("LOG_FILE", "logs/route_intent.log")