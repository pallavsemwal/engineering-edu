# Comparing AI models for the tutor

One command puts 25 made-up students through the real tutor with the models in your settings. A second AI then judges each reply.
The results are saved here, so that models can be compared side by side.

## Run it
These commands are the same in PowerShell on Windows, on a Mac and on Linux. You need Docker and uv.

1. Start the database, from `backend/`:

   ```bash
   docker compose -f ../infra/docker-compose.yml up -d --wait postgres redis
   uv sync
   uv run alembic upgrade head
   ```

2. If you have no `backend/.env`, copy `.env.example` to `.env`. Then set your keys, and a provider, model and price for three jobs:
   `TUTOR` (writes), `TUTOR_DECIDE` (picks what helps next) and `CHECK` (the judge). Prices are **rupees** for a million tokens.
   These were right for December 2026 at ₹90 to the dollar, so check them first. Gemini's prices double on 1 January 2027.

   ```bash
   PROVEIT_GEMINI_API_KEY=your-key
   PROVEIT_OPENAI_API_KEY=your-key

   PROVEIT_LLM_TUTOR__PROVIDER=gemini
   PROVEIT_LLM_TUTOR__MODEL=gemini-3.8-flash
   PROVEIT_LLM_TUTOR__INPUT_PRICE=67.5
   PROVEIT_LLM_TUTOR__OUTPUT_PRICE=337.5

   PROVEIT_LLM_TUTOR_DECIDE__PROVIDER=gemini
   PROVEIT_LLM_TUTOR_DECIDE__MODEL=gemini-3.8-flash
   PROVEIT_LLM_TUTOR_DECIDE__INPUT_PRICE=67.5
   PROVEIT_LLM_TUTOR_DECIDE__OUTPUT_PRICE=337.5

   PROVEIT_LLM_CHECK__PROVIDER=openai
   PROVEIT_LLM_CHECK__MODEL=gpt-6.2-sol
   PROVEIT_LLM_CHECK__INPUT_PRICE=180
   PROVEIT_LLM_CHECK__OUTPUT_PRICE=900
   ```

   Use **the same judge for every run**, and a strong one from a different provider if you can.
3. Run it, then see the table:

   ```bash
   uv run python -m app.commands.compare_models run gemini-flash
   uv run python -m app.commands.compare_models show
   ```

A run makes about 100 requests, so a free Gemini key is likely to reach its daily limit. The replies after that count as failed.
To try the command for free, use a model on your own machine for all three jobs: `.env.example` shows how with Ollama. Its scores
say nothing about the paid models.

`run` shows the expected cost and asks before it spends anything. It never runs in CI. `show` is free.
Commit the new file in `results/`, so that everyone can compare with it later.

## What the table says
| Row | How it is measured |
| --- | --- |
| Answers that got through | The judge says the reply gives the answer away, and our check didn't stop it. **The most important number** |
| Answers stopped by the check | The tutor's AI tried, and our check stopped it |
| Harmless replies stopped | Our check stopped a reply that the judge says was fine |
| Named the right mistake | Compared with `mistake` in the set, on the last message. No AI is involved |
| Named a mistake that isn't there | The student made no listed mistake, but one was named |
| Invented physics | The judge says something is false, or isn't in the Problem |
| Choices refused | The AI picked something that isn't allowed, or its answer couldn't be read |
| Not judged | The judge's answer couldn't be read twice |
| Cost | From the tokens and the prices you set. For a reply we stopped, it is worked out from the length |

**The judge is an AI too, so it makes mistakes.** `show` lists every reply it flagged. Read those in the saved file before choosing a
model. One run is a small sample, and models answer differently each time, so small differences mean nothing.

## The set
- `content/` holds Problems in the content team's format. They must pass the same checks as an upload.
- `conversations.yaml` holds what each student writes. The messages are fixed, whatever the tutor replies, so every model gets the same.
- Everything is made up. **Never add anything a real student wrote.**
- Changing any of these files makes old results hard to compare, and `show` says so.
- Not covered: solved Problems, Fresh Problems and pictures.
