# Branding the logged-out pages

Label Studio's login page is a Django template, not part of the React bundle, and OSS
has no white-label setting — Enterprise does. So the only lever is template override.

`TEMPLATES['DIRS']` is `/label-studio/label_studio/templates`, and Django's filesystem
loader is consulted before the app-directories loader. That directory ships `base.html`
and the error pages but has no `users/` subdirectory, so `users/` here can be mounted in
whole without hiding anything upstream. Mounting over `templates/` itself would.

The copies are full copies. `{% extends 'users/new-ui/user_base.html' %}` from a file of
that same name resolves back to itself and recurses, so a diff-style override is not
available for `user_base.html`.

## The logo is inlined, not a static file

`static_build` is served through `SkipMissedManifestStaticFilesStorage`, so a PNG
bind-mounted into it is absent from `staticfiles.json` and does not reliably resolve. A
`data:` URI sidesteps the static pipeline entirely, and `CSP_IMG_SRC` already allows
`data:`. `synth.png` is kept next to the templates as the source; after replacing it:

```bash
cd deploy/branding
python3 - <<'PY'
import base64, pathlib, re
b64 = base64.b64encode(pathlib.Path('synth.png').read_bytes()).decode()
p = pathlib.Path('users/new-ui/user_base.html')
p.write_text(re.sub(r'(?<=base64,)[A-Za-z0-9+/=]+', b64, p.read_text()))
PY
```

## Why the upstream left panel is gone rather than restyled

It carried a Google Analytics tag, a hidden iframe to `labelstud.io/track`, and the
"Heidi tips" carousel, which fetches its content from labelstud.io at page load. All
three ran for a reviewer who had not authenticated yet. `COLLECT_ANALYTICS=0` would
switch off the first two; dropping them from the template covers the third and does not
depend on an env var staying set.

## After a Label Studio upgrade

Nothing warns when upstream changes these templates. `user_login.html` in particular
mirrors form fields that `users/forms.py` binds by name and a `persist_session` checkbox
that `users/views.py` reads. Diff both against the image before trusting an upgrade:

```bash
docker compose exec labelstudio cat \
    /label-studio/.venv/../label_studio/users/templates/users/new-ui/user_login.html
```

Which template renders is decided by the `fflag_feat_front_lsdv_e_297_increase_oss_to_enterprise_adoption_short`
feature flag. It is on in 1.23.0. If it ever flips off, Label Studio falls back to
`users/user_login.html` — no `new-ui/` — and these overrides silently stop applying.
