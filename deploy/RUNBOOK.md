# Deploying validate.neurostore.xyz

The stack is Label Studio, postgres and Caddy. Caddy gets the certificate itself,
so the only prerequisite outside this directory is DNS.

Nothing here targets a specific host yet. What follows is what a host has to
provide and what has to be true before reviewers are let in.

## Before the first deploy

1. **DNS.** An A record for `validate.neurostore.xyz` pointing at the host, and
   ports 80 and 443 reachable from the internet. Caddy's ACME challenge needs 80;
   answering 443 alone is not enough.
2. **The submodule.** `git submodule update --init`. `record.py` reads the
   extraction schema and the priority inventory out of it, so a checkout without it
   cannot even generate a config.
3. **The input.** `data/` is what this repo reviews and none of it is in git.
   `data/records/` holds one schematized study per paper; `data/texts/` holds the
   text each record's offsets address. Without the texts every task points at a URL
   that 404s and the paper pane renders empty.

   ```bash
   python study-schema/review/sync_texts.py  --out   data/texts
   python study-schema/review/build_text.py  --texts data/texts
   # then put the records wherever your extraction writes them:
   rsync -a <wherever>/*.extraction.json data/records/
   ```

   `ls.py export` reads `data/records/` by default; `--records-dir` and `--record`
   override it.
4. **`deploy/.env`.** Copy `.env.example` and fill it in. `POSTGRE_PASSWORD` and
   `ADMIN_PASSWORD` want `openssl rand -base64 32`.

## First deploy

```bash
cd deploy
docker compose up -d
docker compose logs -f labelstudio        # first boot runs migrations, ~90s
```

Then, from the repo root, against the live instance:

```bash
export LABEL_STUDIO_URL=https://validate.neurostore.xyz
export LABEL_STUDIO_API_KEY=<from Account & Settings > Access Token>

python ls.py config
python ls.py lint --against-server
python ls.py export
python ls.py deploy
python ls.py verify
```

`verify` is the check that matters. It asserts the text URL serves 200 and is
byte-identical to the staged file, that every stored offset addresses the served
text, that `maximum_annotations` is what each project's overlap says, and that
registering the local-files storage imported no phantom tasks. A green `verify` is
the difference between "the page loads" and "the review works".

## Letting reviewers in

Signup is closed: `DISABLE_SIGNUP_WITHOUT_LINK=true` means the public signup form
refuses anyone without an invitation link.

1. Log in as the bootstrap admin and **change its password**, then delete
   `ADMIN_EMAIL`/`ADMIN_PASSWORD` from `.env` so a later `up` cannot recreate an
   account you removed.
2. **Organization → People → Invite**, and send each reviewer the link.
3. Each reviewer takes their own token from **Account & Settings → Access Token**
   if they need to run anything from the CLI. Do not share one token: the
   annotation's `completed_by` is the whole basis of the two-reviewer overlap, and
   a shared token attributes everyone's work to one account.

Open source has **no project-membership gate** — everyone in the organization sees
every project and every task. That is deliberate here (reviewers are meant to see
each other's coverage through the "Annotated by" column) but it does mean the
invitation is the whole access-control story.

## The one thing that will bite you

**A project config cannot be changed once anyone has answered it.**
`PATCH /api/projects/<id>/` re-validates the entire config against every existing
annotation *and draft*, whatever the change was — a CSS-only edit trips it
identically. Every Repeater-generated control name is permanently unknown to that
validator, so one draft touching one of them freezes that project's config for
good.

The way through is `python ls.py deploy --force`, which exports the answers,
deletes them, pushes the config, and re-creates them over the API, snapshotting to
`backup/` before the first delete. Do it when nobody has the project open, or the
editor will auto-save a draft back mid-flight.

In practice: **get the config right before the first reviewer starts**, and batch
config changes.

## Backups

Two things are irreplaceable and neither is in git.

```bash
# annotations, drafts, projects, users
docker compose exec -T db pg_dump -U "$POSTGRE_USER" "$POSTGRE_NAME" | gzip > ls-$(date -I).sql.gz

# the SECRET_KEY, uploads and exports. Losing this logs everyone out and
# invalidates every issued token.
docker run --rm -v ns-validate_lsdata:/data -v "$PWD:/out" alpine \
    tar czf /out/lsdata-$(date -I).tar.gz -C /data .
```

Annotations are **hard-deleted** by Label Studio and `core_deletedrow` is not
populated for them, so there is no recovering one from the database after the fact.
That is why every destructive path in `ls.py` snapshots to `backup/` first, and why
the database dump is worth a cron entry rather than a good intention.

`ls_files/` and `data/texts/` are regenerable — `ls.py export` rewrites the first
from the records, and the second is re-syncable — so they do not need backing up,
only re-running.

## Upgrading Label Studio

Pin `LABEL_STUDIO_VERSION` and move it deliberately. An upgrade that changes the
labeling-config schema hits exactly the wall above: the config can no longer be
pushed while answers exist. Check a new version against a copy first:

```bash
python ls.py lint --against-server        # 204 from every expanded variant
```

`Repeater` is marked for deprecation upstream (`tags/visual/Repeater.js:47`) and is
load-bearing here, so it is the tag to watch in a release note.
