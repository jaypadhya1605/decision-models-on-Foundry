# Contributing

Keep this accelerator generic, synthetic, reproducible and cheap to run.

- Never submit customer or organization names, people's names, patient or personal data, real endpoint or resource names, subscription or tenant IDs, populated `.env` files, credentials, or live run folders. Only `results/sample-run/` (synthetic) is published.
- Use only synthetic events and generic placeholders such as `<your-foundry-resource>`. Strip image metadata and redact endpoint names before adding screenshots or GIFs.
- Keep customer-specific copies of the deck or one-pagers outside this repository. If you change `docs/*.html`, re-render the PDFs with `scripts\render_onepagers.ps1` and keep each to one page.
- Do not generate, copy or export certificate, private-key or SSH files. Use Microsoft Entra ID, managed identities, Key Vault references or environment variables instead.
- Every number in `evidence.json`, the one-pagers and the README needs a public source and a retrieval date. Benchmarks and prices change; update all of them together.
- Keep the honest notes: where hosted Jev wins, that the run is synthetic and small, and that HIPAA BAA coverage must be confirmed before using patient data.
- Add focused standard-library tests for behavior changes and run the checks below before opening a pull request.

```powershell
python -B -m unittest discover -s tests
python -B scripts\check_repository.py
```

The MIT license covers this repository's code and documentation only. Microsoft-Decision-1.1, OpenJev, Jev, Gemma and Qwen keep their own licenses and terms.

Report a reproducible, non-sensitive issue with the command, expected behavior and observed error. Do not include tokens, private URLs or raw logs. Use the [security policy](SECURITY.md) for sensitive findings.
