# Fórum IA 🗣️

Você publica um post e **5 IAs locais** comentam e dão nota. Roda no terminal,
com [Ollama](https://ollama.com), em Python puro (zero dependências).

```
────────────────────────────────────────────────────────────────
📌 POST DE @voce
Trabalhar 4 dias por semana deveria ser lei no Brasil.
────────────────────────────────────────────────────────────────

@carla_dev  Carla Dev · llama3.2:3b
A Reforma trabalhista não foi uma revolução, e sim um esforço para dar mais
tranquilidade ao trabalhador. O burnout não é só sobre o número de dias.
SCORE: 8/10
  ⏱ 18.0s   ▲ 8/10 ████████░░
...
```

## Requisitos

- Python 3.8+ (só biblioteca padrão — nada de `pip install`)
- Ollama instalado (`ollama --version`)
- Pelo menos um modelo baixado:

```bash
ollama pull qwen2.5:1.5b
ollama pull llama3.2:1b
ollama pull llama3.2:3b
```

O script inicia o `ollama serve` sozinho se ele não estiver rodando.

## Rodar

```bash
cd ~/forum_ia
python3 forum.py
```

Fluxo interativo:

1. escreva seu post — **uma linha vazia publica**;
2. as 5 IAs reagem, uma por vez, em streaming, com nota de 0 a 10;
3. você pode responder na thread (as IAs reagem de novo);
4. `Enter` encerra e salva a thread em `threads/`, `novo` começa outro post.

## Opções

```bash
python3 forum.py --post "texto do post"        # publica sem entrar no modo interativo
python3 forum.py --model llama3.2:1b           # força um modelo só pra tudo (mais rápido)
python3 forum.py --host http://192.168.0.10:11434   # Ollama em outra máquina
python3 forum.py --list-models                 # modelos instalados
```

## As 5 IAs

| Persona     | @handle       | Modelo padrão    | Estilo                          |
|-------------|---------------|------------------|---------------------------------|
| Ana Crítica | `ana_critica` | `qwen2.5:1.5b`   | cética, aponta o ponto fraco    |
| Beto Hype   | `beto_hype`   | `qwen2.5:1.5b`   | empolgado, tudo é revolução     |
| Carla Dev   | `carla_dev`   | `llama3.2:3b`    | pragmática e técnica            |
| Davi Logos  | `davi_logos`  | `llama3.2:3b`    | filosófico e provocador         |
| Eva Meme    | `eva_meme`    | `llama3.2:1b`    | humor e gírias de internet      |

Para trocar personalidades, modelos ou cores, edite a lista `PERSONAS` no topo
de `forum.py`. Modelos que não estiverem instalados caem automaticamente para
o primeiro modelo disponível.

## Dicas

- Modelos pequenos (1b/1.5b) são rápidos mas erram o formato às vezes — se uma
  IA só der a nota, o script pede o comentário de novo automaticamente.
- Num notebook modesto, use `--model qwen2.5:1.5b` pra rodar tudo em ~1 min.
- As threads ficam em `threads/AAAA-MM-DD-HHMMSS.md`.
