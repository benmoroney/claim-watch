# Claim Watch

Finds open US class action settlements and helps people file the ones they truly
qualify for. Free, no account, no server.

**Site:** https://benmoroney.github.io/claim-watch/

**This is not legal advice.** Facts are collected automatically and can be wrong or
out of date. The official settlement site always wins. Claim forms are usually
signed under penalty of perjury, so file only if you fit the official definition.

## How it works

- `scanner/` runs about once an hour on GitHub Actions and writes `data/settlements.json`.
  It uses only the Python standard library.
- `site/` is a static page on GitHub Pages that reads that file. Answers and filed
  claims stay in the visitor's browser.
- New settlements and deadline reminders go to a public [ntfy](https://ntfy.sh) topic.

## Set up your own copy (under 10 minutes)

1. Fork this repo and keep it public. GitHub turns Actions off in forks, so open the
   **Actions** tab and enable them.
2. Open **Settings > Pages** and set **Source** to **GitHub Actions**.
3. Change the address in `USER_AGENT` in `scanner/fetch.py` to your repo, so site
   owners can reach you.
4. Open **Settings > Secrets and variables > Actions**:
   - Variable `NTFY_TOPIC`: your own public alert topic, such as `my-claims-8f2k`.
   - Secret `NTFY_OPS_TOPIC` (optional): a hard-to-guess topic that tells you when a
     source fails three times in a row or lists nothing.
5. Open **Actions > scan > Run workflow**. The site is live when it finishes.

The first full read of ClaimDepot takes about half a day. New-settlement alerts start
after that, so the backlog does not arrive as news.

## Share it

Send the site link. On a phone, "Add to Home Screen" makes it open like an app. For
alerts, install the ntfy app and subscribe to the topic shown at the bottom of the
site. ntfy topics are open: anyone who knows the name can also post to it.

## Sources

| Source | Status |
| --- | --- |
| Top Class Actions | On, through its RSS feed |
| ClaimDepot | On |
| FTC refunds | Written but off: ftc.gov refuses requests from GitHub's servers |
| classaction.org, openclassactions.com | Not used: their terms restrict automated access |

The scanner follows robots.txt, names itself, waits at least 5 seconds between
requests, reads a page at most once an hour, and never works around a refusal. It
stores facts and links, not article text.

## Add a source

1. Read the site's robots.txt and terms. If they rule out automated access, stop.
2. Copy `scanner/sources/topclassactions.py`. Set `NAME` and write `scan()`, which
   returns a `Result` with the records it read and how many items the site listed.
   Leave anything the page does not state as `"unknown"`.
3. Add the module to `all_sources()` in `scanner/sources/__init__.py`, and give it a
   place in `ORDER` in `scanner/merge.py`.
4. Add a small made-up page to `tests/fixtures/` that copies the real markup, and test
   the parser against it. Do not commit real articles.

## Run it locally

    python3 -m unittest discover -s tests     # scanner tests
    node --test tests/match.test.mjs          # matching tests
    python3 -m scanner                        # one scan
    mkdir -p _site && cp -r site/. data .cache/status.json _site/
    mv _site/status.json _site/data/ && python3 -m http.server -d _site

## Email check

The breach lookup sends the address from the visitor's browser straight to
[XposedOrNot](https://xposedornot.com). Claim Watch never receives or stores it. The
free service allows 25 checks an hour per visitor and is meant for low-volume use.
