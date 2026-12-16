# Houston Food Map

**Live map:** https://astro-mario.github.io/HangryHoustonianMap/

A map of every restaurant that [@hangryhoustonian](https://instagram.com/hangryhoustonian)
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
| `site/map.js`, `site/config.js` | The map itself: Google Maps if a key is set, else a free map. |
| `site/restaurants.json` | The places. The script writes it; the page reads it. |
| `site/images/` | Saved post photos. |
| `data/extra_posts.txt` | Older posts you pasted by hand. |
| `data/processed_posts.json` | Posts the script already read, so it does not pay to read them twice. |
| `.github/workflows/update-map.yml` | Runs the script every day. |
| `.github/workflows/publish-map.yml` | Puts `site/` online with GitHub Pages. |

## Where the posts come from

The script can get posts in three ways. It picks the first one that is set up:

1. **Instagram API (official).** Used when the secret `INSTAGRAM_ACCESS_TOKEN` is set.
   This needs the influencer's permission. See "Switch to the Instagram API" below.
2. **Business Discovery (official).** Used when the secret `INSTAGRAM_LOOKUP_TOKEN`
   is set. It uses *your own* Instagram account to read the influencer's public
   posts, up to the last 50. See "Add the last 50 posts" below.
3. **RSS feed (default).** Used when there is no Instagram token. Today this is
   an [rss.app](https://rss.app) feed of @hangryhoustonian. To use another
   feed, set the repository variable `FEED_URL`. An RSS feed only shows the
   newest few posts, and it cannot go back in time.

All ways give the same kind of post list, so nothing else changes when you switch.

The script also reads **`data/extra_posts.txt`** on every run. You can paste
older posts there by hand (see below). It always adds new posts to the places
already on the map. It never removes a place, and it reads each post only once.

```
  RSS feed or Instagram API ──┐
                              ├──► new posts only ──► Claude ──► restaurants.json
  data/extra_posts.txt ───────┘    (skips posts in
  (posts you pasted)                processed_posts.json)
```

## Add the last 50 posts

An RSS feed cannot get old posts. Use one of these two ways.
You only need to do it one time.

**Way A: paste the posts (no accounts, about 20 minutes).**

1. On GitHub, open `data/extra_posts.txt` and click the pencil (Edit).
2. For each post: paste its link (Share → Copy link), and under it paste the
   post's caption. Put a line with only `---` between posts.
3. Click "Commit changes". Then run Actions → "Update map" → Run workflow.

Pasted posts show on the map with no photo. The "See the post" link still works.

**Way B: Business Discovery (official API, about 30 minutes of setup).**

This reads the influencer's posts with your *own* account. You never share a
password, and the influencer does not need to do anything. Their account must
be a Business or Creator account.

1. Make your Instagram account a **professional** account (free):
   Instagram → Settings → Account type and tools → Switch to professional account.
2. Link it to a **Facebook Page** that you manage (Instagram → Settings →
   Accounts Center, or Page settings → Linked accounts).
3. At [developers.facebook.com](https://developers.facebook.com), make an app
   (type "Business") and add the product "Instagram API with Facebook Login".
   You are the app's admin, so you do not need App Review to use it yourself.
4. In the [Graph API Explorer](https://developers.facebook.com/tools/explorer/),
   pick your app, then "Get User Access Token" with these permissions:
   `instagram_basic`, `instagram_manage_insights`, `pages_show_list`,
   `pages_read_engagement`. Then use the Access Token Debugger to "Extend"
   it to a long-lived token (about 60 days).
5. Find your Instagram account id: in the Explorer, ask for
   `me/accounts?fields=instagram_business_account`. The number in
   `instagram_business_account.id` is your id.
6. In GitHub → Settings → Secrets and variables → Actions:
   - New **secret** `INSTAGRAM_LOOKUP_TOKEN` = the long-lived token.
   - New **variable** `INSTAGRAM_LOOKUP_ACCOUNT_ID` = your Instagram account id.
7. Run Actions → "Update map" → Run workflow.

After this, every daily run reads the last 50 posts and adds the new ones.
Make a new token before the old one ends (about every 60 days).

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

## Use Google Maps

The map uses **Google Maps** when you give it a Google key. With no key (or if
Google refuses the key), it uses the free OpenFreeMap map. So nothing breaks.

```
  key set? ── yes ──► Google Maps ── key refused? ── yes ──┐
     │                                                     ▼
     └──────────── no ───────────────────────────►  free OpenFreeMap map
```

**Cost:** Google gives 10,000 map loads free each month. You must add a
credit card, but a small site stays inside the free amount.

1. **Make a key.** Go to [console.cloud.google.com](https://console.cloud.google.com),
   make a project, and turn on billing. Then open
   [Google Maps Platform → Credentials](https://console.cloud.google.com/google/maps-apis/credentials)
   → Create credentials → API key.
2. **Lock the key to this site.** Anyone can see the key in the page, so this
   step is important. Open the key → Application restrictions → **Websites** →
   add `astro-mario.github.io/*`. Under API restrictions, choose
   **Maps JavaScript API**. Save.
3. **Give the key to GitHub.** In GitHub: Settings → Secrets and variables →
   Actions → **Variables** tab → New repository variable.
   Name: `GOOGLE_MAPS_KEY`. Value: the key.
4. **Publish.** Actions → "Publish map" → Run workflow. Now the map is Google Maps.

**Optional: a cleaner map with fewer shop icons.** In the Google console, open
Google Maps Platform → **Map Styles** → Create style. Turn off "Points of
interest", and save. Then open **Map Management** → Create Map ID (type:
JavaScript, Vector) and pick your style for it. Add the Map ID as a second
repository variable named `GOOGLE_MAP_ID`, and run "Publish map" again.
(Without your own Map ID, the map uses Google's normal look.)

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
| `INSTAGRAM_LOOKUP_TOKEN` | (none) | If set, read posts with Business Discovery (your own account). |
| `INSTAGRAM_LOOKUP_ACCOUNT_ID` | (none) | Your own Instagram professional account id. Needed with the token above. |
| `INFLUENCER_USERNAME` | `hangryhoustonian` | Whose posts Business Discovery reads. |
| `INSTAGRAM_MAX_POSTS` | `50` | How many recent posts to read from either Instagram API. |
| `FEED_URL` | the rss.app feed | RSS feed to read when there is no Instagram token. |
| `CITY` | `Houston, TX` | City used to find addresses and filter posts. |
| `CLAUDE_MODEL` | `claude-haiku-5-5` | Claude model that reads the posts. |
| `GOOGLE_MAPS_KEY` (variable) | (none) | If set, the map is Google Maps. See "Use Google Maps". |
| `GOOGLE_MAP_ID` (variable) | (none) | Your Google Map ID, for your own map style. |

## Old version

The first version (a Python server with a database) is still in the git
history, before the "Start fresh" commit.
