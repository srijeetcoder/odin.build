# Contributing to Odin

Odin is proprietary software (see LICENSE). Issues and suggestions are
welcome; code contributions are accepted only with the maintainer's
prior written agreement.

## Running the tests

```bash
python -m unittest discover -s tests
npm test
```

Every change should keep the full test suite green and add a test for
new behaviour. Test the exact installed flow where possible, not only
the repository copy.

## Ground rules

- The core AI is the local model plus RAG. Teacher APIs are used only
  to make training data, research, and evaluate tests - never as the
  runtime brain, and never with a weak fallback: if no strong teacher
  is available, the job pauses instead of degrading.
- Product text is English. Menu options are vertical and numbered;
  `exit` returns to the main menu from every panel.
- Never commit API keys, tokens, or OAuth secrets. Key entry stays
  masked, and status must be visible where the user already looks.
- Fixes must be general (any random question, every AI), never patches
  for one example question. Report exact question and exact answer
  when claiming answer quality.
