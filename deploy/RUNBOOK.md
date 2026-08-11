# Deploying validate.neurostore.xyz

The stack is Label Studio and postgres. TLS is not its job: the host runs a shared
`nginx-proxy` + `acme-companion` pair that already holds 80 and 443 for every site
on the box, and `labelstudio` advertises itself to it. See
[DEPLOYMENT.md](DEPLOYMENT.md) for why it is arranged that way.

This targets a host that already runs that proxy. What follows is what such a host
has to provide and what has to be true before reviewers are let in.

## Before the first deploy

1. **DNS.** An A record for `validate.neurostore.xyz` pointing at the host. Ports 80
   and 443 must be reachable from the internet for the ACME challenge, but this
   stack does not bind them and must not: `nginx-proxy` already has them.
2. **The proxy.** The external network must already exist —
   `docker network ls --filter name=nginx-proxy` has to return a row. This stack
   joins it; it does not create it, and nothing in `/var/www/proxy` needs editing to
   add a site.
3. **The submodule.** `git submodule update --init`. `record.py` reads the
   extraction schema and the priority inventory out of it, so a checkout without it
   cannot even generate a config.
4. **The input.** `data/` is what this repo reviews and none of it is in git.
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
5. **`deploy/.env`.** Copy `.env.example` and fill it in. `POSTGRE_PASSWORD` and
   `ADMIN_PASSWORD` want `openssl rand -base64 32`. Pin `LABEL_STUDIO_VERSION` to a
   real version rather than leaving it at `latest`.

## First deploy

```bash
cd deploy
docker compose up -d
docker compose logs -f labelstudio        # first boot runs migrations, ~90s
```

Confirm the stack published nothing. `nginx-proxy` is the only thing on the host
that may bind a port, and everything here reaches it over the shared network:

```bash
docker compose ps                 # PORTS reads "8080/tcp", never "0.0.0.0:8080->8080/tcp"
docker port ns-validate-labelstudio-1    # must print nothing at all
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

### If every one of those 401s

```
Authentication token no longer valid: legacy token authentication has been
disabled for this organization
```

`ls.py` authenticates as `Authorization: Token <key>` (`lsapi.py:94`) and Label
Studio 1.23 turns that off per organization by default. The compose file sets
`LABEL_STUDIO_ENABLE_LEGACY_API_TOKEN=true`, but that is read **only** by
`create_organization` (`organizations/functions.py:20`) on the boot that creates the
org — so it fixes a fresh deploy and does nothing for one that already exists. For
an existing deployment, flip the row:

```bash
docker compose exec -T labelstudio python - <<'PY'
import django, os, sys
sys.path.insert(0, "/label-studio/label_studio")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings.label_studio")
django.setup()
from jwt_auth.models import JWTSettings
print("updated", JWTSettings.objects.update(legacy_api_tokens_enabled=True))
PY
```

The token itself is on **Account & Settings → Access Token** in the UI, or out of
the database if you would rather not click:

```bash
docker compose exec -T labelstudio python - <<'PY'
import django, os, sys
sys.path.insert(0, "/label-studio/label_studio")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings.label_studio")
django.setup()
from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
for u in get_user_model().objects.all():
    print(u.email, Token.objects.get_or_create(user=u)[0].key)
PY
```

## The reviewer's chat

Off by default: it is the one part that costs money per question, and every other
part works without it. Three steps, and `ls.py deploy` does none of them.

```bash
cd deploy && docker compose --profile chat up -d --build chat
docker compose exec -T labelstudio curl -s http://chat:9090/health   # {"status": "UP", ...}
```

Then register it on every project. **`http://chat:9090`, not
`host.docker.internal:9090`** — the README's address is for the throwaway `docker
run` instance, which has no compose network to resolve a service name on. Label
Studio calls the backend server-side, so nothing is published and the port stays
internal:

```bash
for pid in 1 2 3 4 5; do
  curl -sS -X POST -H "Authorization: Token $LABEL_STUDIO_API_KEY" \
    -H "Content-Type: application/json" \
    -d "{\"project\":$pid,\"url\":\"http://chat:9090\",\"title\":\"ns-chat\",\"is_interactive\":true}" \
    "$LABEL_STUDIO_URL/api/ml"
done
```

`is_interactive` is the whole mechanism: without it Label Studio never sends the
question. Confirm with `GET /api/ml?project=1` returning `"state": "CO"`.

Each reviewer then switches on **Auto-Annotation** in the labeling view. Without
it `smartEnabled` is false and nothing is ever sent — a question typed with the
toggle off is recorded and never answered, with no error, which is the first thing
to check when the chat looks dead.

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
