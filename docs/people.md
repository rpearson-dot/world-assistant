# People (core)

World Assistant's core knows who is using it. This is part of the core (`app/people/`), not an optional module,
because sign-in cannot depend on a module being on.

## What it does now (first step)
- Keeps a list of people: a display name, a role (`admin` or `user`) and the sign-in login that identifies them. Settings > People and access, or `/v1/people` (main token, the home network or a full client).
- Matches a request to a person when it came through this install's Tailscale sidecar and carried a signed-in login (`app/localnet.py` believes that header only from the sidecar's own address). Anything else is simply not matched.
- Writes the person on each audit-log entry for a change.
- Refuses nothing because of who it is. The last admin cannot be demoted or disabled.

## What is planned
Full users and admins, with admin rights gained for a short time by stepping up with a passkey or an authenticator code; finer control over actions that could stop the house working; recovery by another admin and a break-glass account that can only reset sign-in. It will roll out in shadow first (logging what it would have refused). The design lives outside this repository.

## For module authors
A module may ask who is acting or not care, and never keeps user details of its own (see docs/module-sdk.md, rule 3).

```python
from app.people import current_person   # declare Module(people="aware")

person = await current_person(request)  # a Person(id, name, role), or None when unknown
```

None means unknown: behave as you did before people existed.

## Nothing about a household in this repository
The repository is public. It holds the mechanism only. No names, logins, addresses, enrolment links or recovery details appear in code, tests, docs, the changelog or commit messages: examples use `Person A` and `a@example.test`. The people themselves live only in the database on your server and in its backups. `scripts/check-private-names.py` reads a private list of words from `WA_PRIVATE_DENYLIST` (a CI secret, comma or newline separated) and fails the build if any appear in a tracked file; with the variable unset it does nothing.
