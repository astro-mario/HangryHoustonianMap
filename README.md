# Houston Food Map

**Live map:** https://astro-mario.github.io/HangryHoustonianMap/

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
   Instagram API)       2. Claude reads each post and finds the restaurants
                        3. OpenStreetMap finds each address on the map
                        4. save the post photo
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
| `site/index.html`, `site/app.js`, `site/style.css` | The map page. |
| `site/restaurants.json` | The places. The script writes it; the page reads it. |
| `site/images/` | Saved post photos. |
| `data/processed_posts.json` | Posts the script already read, so it does not pay to read them twice. |
| `.github/workflows/update-map.yml` | Runs the script every day. |
| `.github/workflows/publish-map.yml` | Puts `site/` online with GitHub Pages. |

## Where the posts come from

The script can get posts in two ways. It picks one for you:

1. **Instagram API (official).** Used when the secret `INSTAGRAM_ACCESS_TOKEN` is set.
   This needs the influencer's permission. See "Switch to the Instagram API" below.
2. **RSS feed (default).** Used when there is no Instagram token. Today this is
   an [rss.app](https://rss.app) feed of @houstonsgotspice. To use another
   feed, set the repository variable `FEED_URL`.

Both ways give the same kind of post list, so nothing else changes when you switch.

## Set up (one time)

1. **Add your Claude API key.** In GitHub: Settings → Secrets and variables →
   Actions → New repository secret. Name: `ANTHROPIC_API_KEY`. Get a key at
   [console.anthropic.com](https://console.anthropic.com).
2. **Fill the map the first time.** In GitHub: Actions → "Update map" →
   Run workflow. After it finishes, `site/restaurants.json` has places in it.
3. **Put the map online (free).** In GitHub: Settings → Pages → Source:
   choose **GitHub Actions**. The "Publish map" workflow then publishes the
   `site/` folder after each run. The map is at
   `https://astro-mario.github.io/<repository name>/`.

## Switch to the Instagram API (when the influencer says yes)

1. At [developers.facebook.com](https://developers.facebook.com), make an app
   and add the product "Instagram API with Instagram Login".
2. The influencer logs in through that app and approves it. This gives an
   access token for their account. (Their account must be a Business or
   Creator account.)
3. Add the token as a repository secret named `INSTAGRAM_ACCESS_TOKEN`.

That is all. On the next run the script uses the API instead of the RSS feed.
Note: long-lived tokens last about 60 days, so they must be refreshed.

## Run it on your own computer

```bash
pip install -r scripts/requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...      # Windows: set ANTHROPIC_API_KEY=sk-ant-...
python scripts/update_map.py             # update the data
python -m http.server 8000 -d site       # then open http://localhost:8000
```

## Settings

All are optional, except `ANTHROPIC_API_KEY`.

| Name | Default | What it does |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | (none) | Lets the script ask Claude to read posts. |
| `INSTAGRAM_ACCESS_TOKEN` | (none) | If set, read posts from the Instagram API. |
| `INSTAGRAM_MAX_POSTS` | `100` | How many recent posts to read from the API. |
| `FEED_URL` | the rss.app feed | RSS feed to read when there is no Instagram token. |
| `CITY` | `Houston, TX` | City used to find addresses and filter posts. |
| `CLAUDE_MODEL` | `claude-haiku-5-5` | Claude model that reads the posts. |

## Old version

The first version (a Python server with a database) is still in the git
history, before the "Start fresh" commit.
