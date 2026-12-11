# Houston Food Map

A map of every restaurant that [@houstonsgotspice](https://instagram.com/houstonsgotspice)
recommends on Instagram. It updates by itself every day.

## How it works

There are only two parts: a **data script** and a **map page**.

```
                 every day at 6 AM (GitHub Actions)
                               │
                               ▼
  Instagram posts ──►  scripts/update_map.py
  (RSS feed, or the     1. get new posts
   Instagram API)       2. Claude reads each post and finds the places
                           (only allowed venue types are kept)
                        3. OpenStreetMap finds each address and neighborhood
                        4. save the post photo
                        5. retry earlier failures (self-heal)
                               │
                               ▼
                      site/restaurants.json   (the list of places)
                               │
                               ▼
                      site/index.html         (the map page people visit)
```

There is no server and no database. The list of places is one file,
`site/restaurants.json`. You can open it and read it.

| File | What it is |
| --- | --- |
| `scripts/update_map.py` | The data script. Each step has a comment. |
| `scripts/import_old_db.py` | One-time move of the old version's places into this one. |
| `.env.example` | Copy to `.env` and fill in your keys (for your own computer). |
| `site/index.html`, `site/app.js`, `site/style.css` | The map page. |
| `site/restaurants.json` | The places. The script writes it; the page reads it. |
| `site/images/` | Saved post photos. |
| `data/processed_posts.json` | Posts the script already read, so it does not pay to read them twice. |
| `.github/workflows/update-map.yml` | Runs the script every day. |
| `netlify.toml` | Tells Netlify to put the `site/` folder online. |

## Where the posts come from

The script can get posts in two ways. It picks one for you:

1. **Instagram API (official).** Used when the secret `INSTAGRAM_ACCESS_TOKEN` is set.
   This needs the influencer's permission. See "Switch to the Instagram API" below.
2. **RSS feed (default).** Used when there is no Instagram token. Today this is
   an [rss.app](https://rss.app) feed of @houstonsgotspice. The feed URL is a
   secret: keep it only in `.env` and in the GitHub secret `FEED_URL`.

Both ways give the same kind of post list, so nothing else changes when you switch.

## What goes on the map (curation rule)

Only restaurants, bars, coffee shops, groceries, and markets. Personal chefs
and everything else are cut. Claude gives each place a `venue_type`, and the
script drops any type that is not in `ALLOWED_VENUE_TYPES` in
`scripts/update_map.py`. To change the rule, change that one line (and the
list in the prompt below it).

## Set up (one time)

1. **Add the secrets.** In GitHub: Settings → Secrets and variables →
   Actions → New repository secret. Add `ANTHROPIC_API_KEY` (get a key at
   [console.anthropic.com](https://console.anthropic.com)) and `FEED_URL`.
   On the "Variables" tab, add `NOMINATIM_USER_AGENT`, for example
   `hou-food-map/2.0 (you@example.com)`. OpenStreetMap asks for this.
2. **Fill the map the first time.** Move the old version's places in (see
   "Move the old data in" below), or in GitHub: Actions → "Update map" →
   Run workflow.
3. **Put the map online (free).** At [netlify.com](https://www.netlify.com),
   choose "Import from Git" and pick this repository. Netlify reads
   `netlify.toml` and publishes the `site/` folder. Each time the script saves
   new places, Netlify updates the site.

## Switch to the Instagram API (when the influencer says yes)

1. At [developers.facebook.com](https://developers.facebook.com), make an app
   and add the product "Instagram API with Instagram Login".
2. The influencer logs in through that app and approves it. This gives an
   access token for their account. (Their account must be a Business or
   Creator account.)
3. Add the token as a repository secret named `INSTAGRAM_ACCESS_TOKEN`.

That is all. On the next run the script uses the API instead of the RSS feed.
Note: long-lived tokens last about 60 days, so they must be refreshed.

## Run it on your own computer (Windows)

Open PowerShell in the project folder, then:

```powershell
pip install -r scripts\requirements.txt
copy .env.example .env                   # then open .env and fill in the values
python scripts\update_map.py             # update the data
python -m http.server 8000 -d site       # then open http://localhost:8000
```

The script also reads `backend\.env` (where the old version kept it), so your
old file works too.

## Move the old data in (one time)

The old version kept its 40 places in `backend\data\restaurants.db`. That file
was never in git, so it is only on your computer. To copy those places, their
saved photos, and the list of read posts into the new files:

```powershell
python scripts\import_old_db.py
git add site data
git commit -m "Import places from the old version"
git push
```

It does not call Claude or OpenStreetMap. Old places get `venue_type`
`restaurant`; change it in `site\restaurants.json` for bars or coffee shops.

## Settings

Put these in `.env` on your computer, or in GitHub secrets / variables.
`ANTHROPIC_API_KEY` and `FEED_URL` are required (or `INSTAGRAM_ACCESS_TOKEN` in place of `FEED_URL`).

| Name | Default | What it does |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | (none) | Lets the script ask Claude to read posts. |
| `INSTAGRAM_ACCESS_TOKEN` | (none) | If set, read posts from the Instagram API. |
| `INSTAGRAM_MAX_POSTS` | `100` | How many recent posts to read from the API. |
| `FEED_URL` | (none, secret) | RSS feed to read when there is no Instagram token. |
| `NOMINATIM_USER_AGENT` | `hou-food-map/2.0` | Name and contact sent to OpenStreetMap. Add your email. |
| `HEAL_GEOCODES_PER_RUN` | `10` | Max old places with no map location to retry each run. |
| `CITY` | `Houston, TX` | City used to find addresses and filter posts. |
| `CLAUDE_MODEL` | `claude-haiku-5-5` | Claude model that reads the posts. |

## Old version

The first version (a Python server with a database) is still in the git
history, before the "Start fresh" commit.
