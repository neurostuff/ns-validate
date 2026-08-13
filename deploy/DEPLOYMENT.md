# How validate.neurostore.xyz got deployed, and why it looks like this

[RUNBOOK.md](RUNBOOK.md) is the operating instructions. This is the reasoning behind
them: what the host turned out to provide, what in this repo did not fit it, and the
four findings that changed the pipeline rather than the deployment. It is written for
whoever next has to change any of it and would otherwise have to rediscover the same
things.

---

## 1. The host

`128.83.207.2`, hostname `PSYC-A13523`. Docker 27.1.2, Compose v2.29.1 (plugin only —
`docker-compose` v1 is not installed). 1.3 T free, ~126 G RAM, one TITAN X (Pascal) that
nothing here uses.

It already runs 45 containers: the neurostore dev and staging stacks, `expert_match`,
`neurovlm_demo`, and — the part that matters — a shared reverse proxy in
`/var/www/proxy`:

| | |
|---|---|
| proxy | `nginxproxy/nginx-proxy:1.0.1`, container `nginx-proxy` |
| certificates | `nginxproxy/acme-companion:2.1.3`, container `letsencrypt-proxy` |
| network | external bridge named exactly **`nginx-proxy`** |
| certs / vhost.d | docker volumes `proxy_letsencrypt-{certs,vhost-d,html}` |
| body size | `config/client_max_body_size.conf` → `client_max_body_size 500m` |

`nginx-proxy` is the only thing on the machine that binds a host port: `0.0.0.0:80` and
`0.0.0.0:443`, v4 and v6, four `docker-proxy` processes and no others. Every other
container on the box uses `expose` and is reached over a shared docker network.

Two details of this particular proxy are worth knowing before debugging it:

- `config/nginx.tmpl` is a **modified** upstream template. Its first block is
  `listen 80 default_server; return 444;` and an `ssl_reject_handshake on` twin for 443,
  so a hostname the proxy has never heard of gets its connection killed rather than a
  503. DNS pointing at this box therefore serves *nothing* until a container registers
  the vhost. A silent connection reset is the expected symptom of a missing
  `VIRTUAL_HOST`, not a sign the proxy is broken.
- `client_max_body_size 500m` is set globally, which already covers the ~400 KB
  value-task imports that the deleted Caddyfile's `request_body max_size 64MB` was
  protecting. Nothing was lost by dropping it.

### The house pattern

Three sibling apps agree, so this repo copies them rather than inventing a fourth way:

| app | file | shape |
|---|---|---|
| `expert_match` | `deploy/server/docker-compose.prod.yml` | base compose knows nothing about the proxy; a production overlay adds `VIRTUAL_HOST`/`LETSENCRYPT_*` and the external network |
| `neurovlm_demo` | `docker-compose.yml` | compose *default* network renamed to the external `nginx-proxy`; a second `internal` bridge carries db traffic |
| `neurostore` | `store/`, `compose/` | `VIRTUAL_HOST=${V_HOST}` plus a `proxy_shared` external network per environment |

Distilled: **one edge container per app, `expose` and never `ports`, joined to its
app-private network plus the external `nginx-proxy` network, carrying `VIRTUAL_HOST`
(+ `VIRTUAL_PORT` when not 80) and `LETSENCRYPT_HOST`/`LETSENCRYPT_EMAIL` when it needs
its own certificate.** `/var/www/proxy` is never edited to add a site.

## 2. What had to change here

`deploy/docker-compose.yml` shipped a `caddy` service binding `80:80` and `443:443`, and
`deploy/RUNBOOK.md` said "the only prerequisite outside this directory is DNS". On this
host that is false twice over: the ports are taken, so `docker compose up -d` fails to
bind at all; and DNS alone gets you a 444.

So `caddy` and `Caddyfile` are gone, and `labelstudio` — which already had `expose: 8080`
— now carries `VIRTUAL_HOST`, `VIRTUAL_PORT: "8080"`, `LETSENCRYPT_HOST` and
`LETSENCRYPT_EMAIL`, and joins `default` plus the external `nginx-proxy`.

`VIRTUAL_PORT` is the one that is easy to omit and silently wrong: it defaults to 80,
Label Studio listens on 8080, and the generated vhost would point at a closed port.

Everything that made the Caddy arrangement correct is still correct. `LABEL_STUDIO_HOST`
and `CSRF_TRUSTED_ORIGINS` both read `${PUBLIC_URL}` with its scheme, and nginx-proxy
sets `X-Forwarded-Proto` itself, which is what stops Django bouncing an already-secure
request back to http.

### No new host ports, as an invariant

The constraint on this deployment was that nothing may be exposed beyond what
nginx-proxy already exposes. That is now a property of the file — it contains no
published-port mapping at all — and it is checked rather than assumed:

```bash
grep -nE '^\s*ports:' deploy/docker-compose.yml    # must print nothing
docker compose ps                                   # PORTS: "8080/tcp", not "0.0.0.0:8080->"
docker port ns-validate-labelstudio-1               # must print nothing
ps -eo args | grep '[d]ocker-proxy'                 # only nginx-proxy's 80/443, four lines
```

`db` in particular stays unpublished; `pg_dump` and `psql` go through
`docker compose exec -T db`. The README's local-development
`docker run -p 8080:8080 …` block is for a throwaway instance on a laptop and must not
be used on this host.

### Verified after deploy

`https://validate.neurostore.xyz/version` → 200 on a Let's Encrypt certificate
(`CN=validate.neurostore.xyz`, issuer `YR2`, valid to 2026-11-09), `http://` → 301, and
`dev.`/`staging.neurostore.xyz` still answer unchanged.

`neurostore.xyz` and `synth.neurostore.xyz` do *not* verify — they have no certificate in
the proxy volume at all and fall back to the self-signed default. That predates this work
(their containers set `VIRTUAL_HOST` without `LETSENCRYPT_HOST`) and was left alone.

## 3. Label Studio 1.23 rejects the only auth `ls.py` can speak

`ls.py` authenticates as `Authorization: Token <key>` (`lsapi.py:94`). On 1.23 every
call comes back:

```
401  Authentication token no longer valid:
     legacy token authentication has been disabled for this organization
```

Legacy tokens are now per-organization and off by default. The compose file sets
`LABEL_STUDIO_ENABLE_LEGACY_API_TOKEN=true`, but that flag is read **only** by
`create_organization` (`organizations/functions.py:20`) on the boot that creates the org —
so it fixes a fresh deploy and does nothing for an existing one, which needs
`JWTSettings.objects.update(legacy_api_tokens_enabled=True)`. Both are written out in
[RUNBOOK.md](RUNBOOK.md#if-every-one-of-those-401s).

This is the thing most likely to break on the next Label Studio upgrade, and the deeper
fix is for `lsapi.py` to speak JWT.

---

## 4. Findings that changed the pipeline, not the deployment

### 4a. Luna cannot do function-calling at low reasoning effort

The ask was to move every model pass to `gpt-5.6-luna` at low effort. Stages 2–4 were
already there. Stage 1 — `review/parse_tables.py`, which splits each coordinate table
into the analyses it reports — was on `gpt-5-mini-2025-08-07`, and moving it is not a
model-string change. Probing the live Portkey gateway:

| request | result |
|---|---|
| luna + legacy `functions` , no effort | ✗ `Function tools with reasoning_effort are not supported for gpt-5.6-luna in /v1/chat/completions. To use function tools, use /v1/responses or set reasoning_effort to 'none'.` |
| luna + modern `tools`, effort `low` | ✗ same error |
| luna + `functions`, effort `none` | accepted, but returned neither a function call nor content |
| luna + strict `response_format: json_schema`, effort `low` | ✓ |
| luna + `tools` on `/v1/responses`, `reasoning.effort: low` | ✓ |
| gpt-5-mini + legacy `functions` | ✓ (the existing behaviour) |

autonima's `CoordinateParsingClient.parse_analyses` uses exactly the rejected form. Of
the two working routes, `parse_tables.py` takes the first: a `_StructuredCoordinateClient`
subclassing autonima's own client and overriding the one call to ask for the same
Pydantic schema as a strict `response_format`. autonima is untouched, so its other
callers on `gpt-4o-mini` keep working, and the schema and sanitizer are imported rather
than copied so the shim cannot drift from what `parse_single_table` expects back.

Strict mode is stricter than function parameters were — every property in `required`,
`additionalProperties: false` everywhere — so `strict_schema()` tightens pydantic's
output, making fields **required and nullable** rather than optional. That is what
`Optional[X] = None` already meant; it is just said the way the API demands.

Checked against a real two-header MNI table (`22tWySz8otsp` table 2): 2 analyses,
24 points, unicode minus and em-dash "no data" cells handled — identical to the parse
already in the pond.

### 4b. The extraction was reading a different file than the review shows

`run_extraction.py` hardcoded `processed/pubget/text.txt`. But ns-validate's
`ls.py:_paper_text` prefers `processed/local/text.tables.txt` — the variant
`build_text.py` rebuilds with each coordinate table inlined as markdown — and
`staging.stage` refuses to write a text whose sha256 does not equal the record's
`source_text_hash`.

So the two disagreeing is not a degradation, it is a hard export failure on every
paper. And the built variant is the only one with the table rows in it at all, which is
the entire reason for the `enh/keep_references_option` pubget fork. Both now try the
same two paths in the same order, and `run_extraction.py` prints which one it used.

### 4c. Stage 4 was not running at low effort

`add_evidence.py` had no `--effort` and sent no `reasoning_effort`, so the evidence pass
ran at the model's default while the other three ran at low. It takes one now, defaulting
to `low`, and the driver passes it through.

### 4d. Every validator error was a shape error

Ten papers produced 54 `validate_record.py` errors and **not one was a wrong value** —
all four causes were the model mis-forming an `ExtractedValue`, or the builder not doing
a job the schema had assigned it. Detail and counts in [PAPERS.md](PAPERS.md); the
important part is that all four are deterministic to repair, so they are repaired in
`build_record.py` and reported per paper rather than re-prompted. Rebuilding ten records
from payloads already on disk costs nothing, where re-extracting them costs an hour and
real money.

The collapsed-wrapper case is the one to remember: `"extraction_status": 0.05` instead of
`{"extraction_status": "extracted", "value": 0.05}`. It is invalid against the schema
*and* it breaks `ls.py export`, whose task contract requires `llm_status` to be a string —
one paper failed to export at all until it was fixed.

### 4e. The corpus is heterogeneous

`sync_texts.py` wants `source/pubget/article.xml`, `source/pubget/tables/`, and
`processed/pubget/{text,tables,analyses,coordinates,metadata}`. Across all 39,270 studies
in `beast:/data/alejandro/projects/ns-pond/data`, **11,579 have the complete set**. The
rest are ACE- or Elsevier-sourced, or are pubget studies missing `tables.jsonl` and
`analyses.jsonl`. Paper selection was constrained to those 11,579.

Two smaller traps in the same data: abstracts and keywords are `null` in
`processed/db/metadata.json` and populated only in `processed/pubget/metadata.json`; and
`analyses.jsonl` records coordinates under `coordinates`, not `points`.

---

## 5. Choosing the ten papers

The three baseline papers were picked for being clean — "a failure here is an extraction
defect, not a schema gap". This set is picked for the opposite property: to reach the
parts of the schema that nothing has been extracted into. `select_papers.py` is the
reproducible record of how, in three stages, cheapest first.

**Axes.** Fifteen, each named for the schema surface it is a proxy for — clinical
cohorts, medication status, intervention arms, longitudinal timepoints, factorial
interactions, resting-state connectivity, multimodal acquisition, non-BOLD measures,
multivariate analyses, ROI provenance, continuous predictors, inference settings,
mediation, external datasets, non-human species. The full term lists are in `AXES` in
`select_papers.py`, next to the slots they stand for.

**Stage 1 — index (free).** Walk the corpus, keep the 11,579 complete studies, emit
title/abstract/keywords/counts as `data/candidates.jsonl`.

**Stage 2 — keyword screen (free).** Restrict to tractable papers — text 20k–120k chars
(well under `extract_record --max-chars 200000`), ≥2 analyses, ≥5 coordinate points,
a real abstract — leaving 8,064. Score each against every axis by distinct whole-word
term matches, and take the top 15 *per axis* rather than the top N overall, so that the
best resting-state candidate is not crowded out by fourteen better clinical ones. 221
unique papers.

**Stage 3 — model screen (costs money).** One structured call per shortlisted paper on
Luna at low effort, over title + keywords + abstract, returning a per-axis boolean with a
justification and an overall `richness` 0–3. Instructed to be strict: an abstract that
does not mention medication does not establish that the cohort was unmedicated.

**Stage 4 — pick.** Greedy set cover over the axes, tie-broken by richness then analysis
count, then remaining slots filled with the richest papers. Coverage beats quality
deliberately: a tenth good factorial paper is worth less than the only mediation one.

The resulting set, its axis matrix and what the extraction produced are in
[PAPERS.md](PAPERS.md).

Six more were added afterwards, on a different target: three aimed at the slots the ten
*extracted into* rather than the axes they were screened for, and three drawn at random as
a control. [PAPERS-6.md](PAPERS-6.md) is that set, and its §1 is the argument for why
covering an axis and filling a slot are not the same thing.

---

## 6. Known loose ends

- **The `study-schema` branch is local only.** The three fixes in §4 are committed to
  `enh/luna-stage1` in the submodule, but there are no push credentials on this host, so
  the branch is not on `neurostuff/study_schema` and ns-validate's submodule pin is
  deliberately left at `85b31f5`. Bumping it to a SHA nobody else can fetch would break
  every other clone. Push the branch, then bump the pin.
- **`lsapi.py` speaks only legacy tokens.** See §3.
- **The `chat` profile is not running.** It costs money per reviewer question and the
  review works without it. When it is switched on, connect it as `http://chat:9090` over
  the compose network — the README's `host.docker.internal:9090` is for the throwaway
  local instance and would need a published port here.
