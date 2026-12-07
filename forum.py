#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Fórum IA — publique um post e 5 IAs locais reagem.

100% local (Ollama), 100% terminal, só biblioteca padrão do Python.
Cada IA tem uma personalidade, um modelo e dá uma nota (0–10) pro post.
Depois você pode responder na thread e elas reagem de novo.

Uso:
    python3 forum.py                     # modo interativo
    python3 forum.py --post "seu post"   # publica direto e mostra as reações
    python3 forum.py --list-models       # mostra modelos locais
    python3 forum.py --post "..." --model llama3.2:1b   # força um modelo
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path

HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
OUTDIR = Path(__file__).resolve().parent / "threads"

# ----------------------------------------------------------------------------
# As 5 IAs do fórum
# ----------------------------------------------------------------------------
PERSONAS = [
    {
        "name": "Ana Crítica", "handle": "ana_critica", "color": "36",
        "model": "qwen2.5:1.5b",
        "style": "cética e exigente. Aponta o ponto fraco do post sem dó, "
                 "mas reconhece quando algo é realmente bom. Odeia hype vazio.",
    },
    {
        "name": "Beto Hype", "handle": "beto_hype", "color": "33",
        "model": "qwen2.5:1.5b",
        "style": "entusiasta exagerado. Usa CAPS às vezes, exclamações, "
                 "compara tudo com revolução. Vê potencial em tudo.",
    },
    {
        "name": "Carla Dev", "handle": "carla_dev", "color": "32",
        "model": "llama3.2:3b",
        "style": "pragmática e técnica. Pensa em implementação, custo, "
                 "manutenção e casos reais. Fala curto e vai direto ao ponto.",
    },
    {
        "name": "Davi Logos", "handle": "davi_logos", "color": "35",
        "model": "llama3.2:3b",
        "style": "filosófico e provocador. Faz uma pergunta inquietante, "
                 "traz uma analogia inesperada, questiona o óbvio.",
    },
    {
        "name": "Eva Meme", "handle": "eva_meme", "color": "31",
        "model": "llama3.2:1b",
        "style": "humor de internet, gírias brasileiras, ironia leve, "
                 "referências a memes. Nunca leva nada a sério demais.",
    },
]

SYSTEM_RULES = (
    "Você é {name} (@{handle}), usuário de um fórum de internet. "
    "Sua personalidade: {style}\n"
    "Regras obrigatórias:\n"
    "- Responda SEMPRE em português brasileiro, em no máximo 2 frases curtas.\n"
    "- Escreva só o comentário, como uma pessoa de verdade: informal, direto, "
    "sem markdown, sem listas, sem emojis, sem saudação, sem preâmbulo.\n"
    "- Foque no POST. Se citar outro comentário, cite no máximo um, não repita "
    "perguntas e não copie frases dos outros.\n"
    "- Nunca diga que é uma IA, modelo ou assistente.\n"
    "- Na ÚLTIMA linha, sozinha, escreva sua nota pro post no formato exato "
    "'SCORE: 7/10' (troque 7 pelo número de 0 a 10).\n"
    "Exemplo de resposta:\n"
    "Discordo em parte: a ideia é boa, mas você subestimou o custo de manter isso.\n"
    "SCORE: 5/10"
)

# ----------------------------------------------------------------------------
# Terminal
# ----------------------------------------------------------------------------
TTY = sys.stdout.isatty()
USE_COLOR = TTY and not os.environ.get("NO_COLOR")


def c(code, text):
    return f"\033[{code}m{text}\033[0m" if USE_COLOR else text


def die(msg, code=1):
    print(c("1;31", f"erro: {msg}"), file=sys.stderr)
    sys.exit(code)


# ----------------------------------------------------------------------------
# Ollama (HTTP puro, sem dependências)
# ----------------------------------------------------------------------------
def _request(path, payload=None, timeout=10):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        f"{HOST}{path}", data=data,
        headers={"Content-Type": "application/json"},
    )
    return urllib.request.urlopen(req, timeout=timeout)


def list_models():
    try:
        with _request("/api/tags", timeout=3) as r:
            data = json.load(r)
        return sorted(m.get("name", "") for m in data.get("models", []) if m.get("name"))
    except (urllib.error.URLError, OSError, ValueError):
        return []


def ensure_server():
    models = list_models()
    if models:
        return models
    print(c("90", "⏳ Ollama não está rodando, iniciando 'ollama serve'…"))
    try:
        subprocess.Popen(
            ["ollama", "serve"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except FileNotFoundError:
        die("Ollama não encontrado. Instale em https://ollama.com/download")
    for _ in range(40):
        time.sleep(0.5)
        models = list_models()
        if models:
            print(c("90", "   servidor no ar."))
            return models
    die("não consegui conectar no Ollama (tente rodar 'ollama serve' manualmente)")


def resolve_models(tags, forced=None):
    if not tags:
        die("nenhum modelo local. Baixe um com: ollama pull llama3.2:1b")
    default = tags[0]
    for p in PERSONAS:
        want = forced or p["model"]
        if want in tags or f"{want}:latest" in tags:
            p["model"] = want
        else:
            p["model"] = default
            print(c("90", f"   aviso: '{want}' não instalado — {p['handle']} usa '{default}'"))


def chat_stream(model, messages):
    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
        "options": {"temperature": 0.7, "num_predict": 200},
    }
    try:
        resp = _request("/api/chat", payload, timeout=600)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"{model}: HTTP {e.code} — {body}") from None

    with resp:
        for raw in resp:
            raw = raw.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except ValueError:
                continue
            chunk = obj.get("message", {}).get("content", "")
            if chunk:
                yield chunk
            if obj.get("done"):
                break


SCORE_LINE_RE = re.compile(
    r"^[ \t]*\**[ \t]*SCORE[ \t]*[:\-]?[ \t]*\**[ \t]*"
    r"(\d+(?:[.,]\d+)?)[ \t]*(?:/[ \t]*10)?[ \t]*\**[ \t]*\.?[ \t]*$",
    re.I | re.M,
)
LOOSE_SCORE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*/\s*10")
DANGLING_SCORE_RE = re.compile(r"[\s*#_]*\bSCORE\b\s*[:\-]?\s*[\s*#_]*$", re.I)


def parse_score(text):
    """Extrai a nota e devolve (nota, corpo_sem_nota, inicio, fim_da_nota)."""
    matches = list(SCORE_LINE_RE.finditer(text))
    if matches:
        m = matches[-1]  # se o modelo repetir, vale a última
        body, raw = text[:m.start()] + text[m.end():], m.group(1)
        start, end = m.start(), m.end()
    else:
        # plano B: um "N/10" perdido no finalzinho da resposta
        tail = text[-40:]
        m2 = LOOSE_SCORE_RE.search(tail)
        if not m2:
            return None, DANGLING_SCORE_RE.sub("", text).strip(), 0, 0
        start = len(text) - len(tail) + m2.start()
        end = len(text) - len(tail) + m2.end()
        body, raw = text[:start] + text[end:], m2.group(1)
    try:
        val = float(raw.replace(",", "."))
    except ValueError:
        return None, text, 0, 0
    body = DANGLING_SCORE_RE.sub("", body).strip()
    return max(0.0, min(10.0, val)), body, start, end


# ----------------------------------------------------------------------------
# Reação
# ----------------------------------------------------------------------------
def render_context(thread, limit=8):
    items = thread["comments"][-limit:]
    if not items:
        return ""
    lines = ["COMENTÁRIOS ATÉ AGORA NA THREAD:"]
    for cm in items:
        lines.append(f"@{cm['handle']}: {cm['text'][:400]}")
    return "\n".join(lines)


def _stream_to_stdout(model, messages):
    full = ""
    error = None
    try:
        for chunk in chat_stream(model, messages):
            if not full and TTY:
                sys.stdout.write("\r\033[K")
            full += chunk
            sys.stdout.write(chunk)
            sys.stdout.flush()
    except RuntimeError as e:
        error = e
    if TTY and not full:
        sys.stdout.write("\r\033[K")
    return full, error


def react(persona, thread, is_reply=False):
    ctx = render_context(thread)
    task = (
        "Reaja à ÚLTIMA mensagem de @voce nesta thread, considerando a conversa. "
        if is_reply else "Reaja a este post. "
    )
    user = (
        f'POST DO FÓRUM de @voce:\n"""\n{thread["post"]}\n"""\n\n'
        f"{ctx}\n\n{task}Comente o post em 2 frases. Na última linha, escreva "
        "SCORE: N/10 (sua nota de 0 a 10)."
    ).strip()
    base = [
        {"role": "system", "content": SYSTEM_RULES.format(**persona)},
        {"role": "user", "content": user},
    ]

    print()
    print(
        c(persona["color"], f"@{persona['handle']}")
        + "  " + c("90", f"{persona['name']} · {persona['model']}")
    )

    t0 = time.time()
    score, body, full = None, "", ""
    for attempt in range(2):
        if TTY:
            print(c("90", "  digitando…"), end="", flush=True)
        if attempt == 0:
            messages = base
        else:
            messages = base + [{
                "role": "user",
                "content": "Sua resposta anterior veio sem comentário. "
                           "Agora escreva 2 frases de comentário e depois a linha SCORE: N/10.",
            }]
        full, error = _stream_to_stdout(persona["model"], messages)
        if error:
            print(c("1;31", f"  falhou: {error}"))
            return None, ""
        score, body, _, _ = parse_score(full)
        if body.strip():
            break
        if attempt == 0:
            if not full.endswith("\n"):
                print()
            print(c("90", "  (só deu a nota — pedindo o comentário de novo…)"))

    elapsed = time.time() - t0
    print()
    stats = f"  ⏱ {elapsed:0.1f}s"
    if score is not None:
        bar = "█" * int(round(score)) + "░" * (10 - int(round(score)))
        stats += f"   ▲ {score:0.0f}/10 {c('90', bar)}"
    print(c("90", stats))

    if not body.strip():
        extra = f" — só votou {score:0.0f}/10" if score is not None else ""
        print(c("90", f"  (não comentou{extra})"))
        return score, ""
    return score, body.strip()


def run_round(thread, is_reply=False, personas=None):
    personas = personas or PERSONAS
    for p in personas:
        score, text = react(p, thread, is_reply=is_reply)
        if not text:
            continue
        thread["comments"].append({
            "handle": p["handle"], "name": p["name"], "model": p["model"],
            "score": score, "text": text, "at": datetime.now().isoformat(timespec="seconds"),
        })


# ----------------------------------------------------------------------------
# Render / persistência
# ----------------------------------------------------------------------------
def header(post):
    rule = "─" * 64
    print()
    print(c("90", rule))
    print(c("1;37", "📌 POST DE @voce"))
    for line in post.splitlines() or [""]:
        print(line)
    print(c("90", rule))


def summary(thread):
    scores = [cm["score"] for cm in thread["comments"] if cm.get("score") is not None]
    if not scores:
        return
    avg = sum(scores) / len(scores)
    top = max(
        (cm for cm in thread["comments"] if cm.get("score") is not None),
        key=lambda cm: cm["score"],
    )
    print()
    print(c("1;36", f"📊 média da thread: {avg:0.1f}/10"
                     f"  ·  mais empolgado: @{top['handle']} ({top['score']:0.0f}/10)"))


def save_thread(thread):
    OUTDIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = OUTDIR / f"{stamp}.md"
    lines = ["# Post de @voce", "", thread["post"], ""]
    for cm in thread["comments"]:
        score = f" — {cm['score']:0.0f}/10" if cm.get("score") is not None else ""
        lines.append(f"## @{cm['handle']} ({cm['name']}, {cm['model']}){score}")
        lines.append("")
        lines.append(cm["text"])
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# ----------------------------------------------------------------------------
# Fluxo
# ----------------------------------------------------------------------------
def ask_post():
    print()
    print(c("1;36", "📝 Escreva seu post (uma linha vazia publica):"))
    lines = []
    while True:
        try:
            line = input(c("36", "  > ") if not lines else "  | ")
        except EOFError:
            print()
            if not lines:
                sys.exit(0)
            break
        if not line.strip():
            if lines:
                break
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def publish(post):
    thread = {"post": post, "comments": []}
    header(post)
    print(c("90", f"\n{len(PERSONAS)} IAs lendo o post…"))
    run_round(thread)
    summary(thread)
    return thread


def interactive():
    print(c("1;36", "\n╭─ FÓRUM IA ─────────────────────────────────────────────╮"))
    print(c("1;36",   "│ 1 post · 5 IAs locais (Ollama) · tudo no seu terminal │"))
    print(c("1;36",   "╰───────────────────────────────────────────────────────╯"))

    thread = publish(ask_post())
    while True:
        try:
            cmd = input(c("36", "\n💬 Sua resposta (Enter encerra, 'novo' = novo post): ")).strip()
        except EOFError:
            cmd = ""
        if not cmd:
            break
        if cmd.lower() in {"novo", "new"}:
            thread = publish(ask_post())
            continue
        thread["comments"].append({
            "handle": "voce", "name": "Você", "model": "humano",
            "score": None, "text": cmd, "at": datetime.now().isoformat(timespec="seconds"),
        })
        run_round(thread, is_reply=True)
        summary(thread)

    path = save_thread(thread)
    print(c("90", f"\n💾 thread salva em {path}"))
    print(c("90", "até a próxima.\n"))


def main():
    global HOST
    ap = argparse.ArgumentParser(description="Fórum com 5 IAs locais via Ollama.")
    ap.add_argument("--post", help="publica este post e mostra as reações (não-interativo)")
    ap.add_argument("--model", help="força este modelo em todas as personas")
    ap.add_argument("--host", help=f"host do Ollama (padrão: {HOST})")
    ap.add_argument("--list-models", action="store_true", help="lista modelos locais e sai")
    args = ap.parse_args()

    if args.host:
        HOST = args.host.rstrip("/")

    tags = ensure_server()
    resolve_models(tags, forced=args.model)

    if args.list_models:
        print("\n".join(tags))
        return

    if args.post:
        thread = publish(args.post)
        print(c("90", f"\n💾 thread salva em {save_thread(thread)}"))
        return

    interactive()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(c("90", "\ninterrompido."))
