# Grant Scout

**Should I spend this afternoon on a bounty?** Grant Scout builds a shortlist for one developer and explains what still needs checking. It never claims an issue, comments, opens a PR, handles money, or treats a price label as proof of funding.

**Built for Fly.io Hack-mas 2026.** It runs on a [Fly Sprite](https://fly.io/sprites/) and reads GitHub through a Sprites connector, so no GitHub token ever enters the Sprite.

[40-second video](https://kelapa8.github.io/grant-scout/demo.mp4) · [Dated copy of a real run](https://kelapa8.github.io/grant-scout/)

On 27 December 2026 the agent, on its Sprite, screened 151 public listings through the connector: 61 were only proposals, 6 issues were checked live, and it confirmed funding for none of them. That zero is the point: a price label is a lead, not money.

## Why use it?

A public listing can still be a proposal, have an open PR, or require membership. Grant Scout reads the [public index](https://github.com/krishi-shah/dailybugbounties/blob/main/data/bounties.json), removes unavailable work and separates title-only rewards. It ranks leads using reported history, eligibility flags and a preference for tasks near $100. It checks up to six issues per run, including one proposal when possible.

A live check compares the GitHub issue with the listing: state, assignment, lock, identity and price labels. **Look at maintainer comments yourself.** The index may miss restrictions. For example, [this open issue](https://github.com/ubiquity-os/ubiquity-os-kernel/issues/261) carried a price label alongside a historical restriction on outside contributors. The agent deliberately makes no claim of verified payment.

## Run on a laptop

Python 3.10+, standard library only. From this directory:

```sh
python3 -B -m unittest discover -s tests -v
python3 -B scout.py --mode public --once
python3 -B scout.py --mode public
```

The last command starts the [loopback dashboard](http://127.0.0.1:8080). Public mode is a development tool and cannot satisfy Sprite readiness. The scan on startup repeats hourly while the process is awake. A sleeping Sprite need not run on schedule. SQLite retains the most recent 100 attempts. If a scan fails, the UI warns about cached results.

## Private deployment on Sprites 2

1. Confirm Fly **Free**, remaining allowance and capacity first. Stop if a card, paid organization, overage or upgrade is needed. Use one fresh private Sprite named `grant-scout`. Keep HTTP authentication set to `sprite`.
2. Connect one GitHub account through Fly. Limit access to this Sprite and public reads. The gateway needs only the fixed index contents, public repository metadata, and public issue lookups by number via GET. Authorize GitHub with no OAuth scopes, which is read-only access to public data. Reject any added scope: `public_repo` includes write access. Limit the connector policy to the name prefix `grant-scout` and the endpoint `/repos/*`. Do not pass credentials in environment variables, source files or build context.
3. Transfer only the reviewed runtime and tests to a new directory. The service does not need a checkout, account credentials or a public URL. From that directory run `sh sprite-private.sh --register` on a Sprite with no existing http service. To check the connector without registration, use `sh sprite-private.sh`.
4. Confirm the registered service using `sprite-env service status http`. Keep the URL private. The check reads the actual dashboard and API locally. To repeat against an existing service use `python3 -B verify_sprite.py 1970-01-01T00:00:00+00:00` inside its directory. This checks the latest recent scan. The initial installation requires a scan newer than registration.

## How to tell the connector worked

Connector mode uses `sprite-env connectors find github`, then makes GET requests through the returned gateway. On Sprites 2 that is `http://sprite.internal/v1/gateway/github/...`, a host only the Sprite can reach; any other plain HTTP address is refused. There is no automatic public fallback and no app-supplied Authorization header. Repository visibility is checked before issue reads. The owner's namespace is excluded. These checks supplement provider permissions. They cannot narrow a broad access grant on GitHub.

| Path | What it shows |
| --- | --- |
| `/` | Review cards, sources, issue links and current scan status |
| `/health` | Handler responds, even if GitHub is unavailable |
| `/ready` | 200 only for a recent, complete connector scan, otherwise 503 |
| `/api/status` | Source revision, generated time, review reasons and successful read counts |

The readiness check requires a GitHub blob SHA, one index read, public repository checks and issue responses for every selected item, at least one checked review, an index no more than 24 hours old, and a scan no more than 75 minutes old. No account identity or credential is included in that evidence. Verify the Fly connection owner and policy separately. The checks are operational evidence, not a cryptographic attestation.

[Fly connector docs](https://docs.fly.io/sprites/sprites-2/connectors) · [Sprite services](https://docs.fly.io/sprites/concepts/services) · [Hack-mas](https://fly.io/hackmas/)
