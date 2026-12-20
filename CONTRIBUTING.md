# Contributing

An issue is enough to start. Include the API, an invented body and the smallest series of events that shows the problem. State which counters should agree and cite the provider's documentation. Omit credentials, request IDs, prompts, personal data and production logs.

For a new pair, choose a stable ID in `vectors.py`. Write the expected counts independently of the parser. Keep the previous IDs and field meanings intact. Update the table in [CASES.md](CASES.md), both guides, and the tests. Include a counterexample that fails with the old behavior.

Run `python -B -m unittest discover -v` with Python 3.10+ and Node 22+. Mention what you ran and any checks you skipped. Changes to the suite should keep offline execution and avoid third-party runtime dependencies.

Contributions are welcome in English or Brazilian Portuguese. This project was developed with assistance from OpenAI Codex.
