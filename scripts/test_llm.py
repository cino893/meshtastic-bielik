import sys, time
sys.path.insert(0, ".")
from src.llm_client import LLMClient

c = LLMClient()
qs = [
    "Stolica Francji? Krotko.",
    "Co to jest LoRa? Krotko.",
    "Kto napisal Pana Tadeusza? Krotko.",
]
tps_all = []
for q in qs:
    r, s = c.chat(q)
    tps_all.append(s["tokens_per_sec"])
    print(f"Q: {q}")
    print(f"A: {r}")
    print(f"   lat={s['latency_s']:.2f}s tok={s['completion_tokens']} tps={s['tokens_per_sec']:.2f}")
    print()
print(f"Sredni tps: {sum(tps_all)/len(tps_all):.2f}")
