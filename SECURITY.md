# Security policy

This is a synthetic, non-production community accelerator, not a certified security or compliance solution.

For a suspected vulnerability, use the repository's private vulnerability reporting if enabled, or your organization's established secure contact process. Do not publish exploitable details or confidential evidence in a public issue.

Provide a minimal synthetic reproduction, the affected file, the impact and a suggested mitigation. Exclude credentials, customer information, people's names, subscription or tenant identifiers, private endpoint URLs, and unredacted logs or screenshots.

How the kit handles access:

- Authentication to Microsoft Foundry is keyless by default (Microsoft Entra ID through `azure-identity` or `az account get-access-token`). `.env` holds endpoint and deployment names only, and is ignored by git.
- `app.py` binds to `127.0.0.1`, rejects other `Host` and `Origin` headers, limits request size and never sends API keys or tokens to the browser.
- Run folders under `results/` contain event text and are ignored by git, except the synthetic `results/sample-run/`.

Before using real events: run the kit inside the customer's environment, keep run folders there, and confirm HIPAA Business Associate Agreement (BAA) coverage for Microsoft-Decision-1.1 with the Microsoft account team before sending any protected health information.

If a key may have been exposed, rotate it in the Azure portal, remove it from `.env`, and prefer Entra ID authentication.
