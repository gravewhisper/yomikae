# Design decisions

What Yomikae decided and what was tried and dropped. Read the matching entry before changing one of these behaviors.

## Lettering stays inside the bubble

**Decision.** English never runs past its bubble's outline. Text that won't fit in whole words at 75% of the page target is hyphenated, then set smaller, then shrunk inside the bubble.

**Why.** The owner compared contact sheets and chose a clean outline with smaller lettering over text squeezed or running onto the art.

**Tried and rejected.**

- A 14 px page floor: crammed bubbles, more hyphenation.
- The guide's stroked spill past the edge: the stroke covered bubble outlines.
- Redrawing tiny bubbles larger: looked off, and the case is rare.
- Squeezing the face narrower: see [Letters are never squeezed](#letters-are-never-squeezed).

## Only bursts and big lettering make a shout

**Decision.** A line is a shout (larger, in Bangers) only when its bubble is a spiky burst or its source lettering is clearly bigger than the page's, and the translation is short.

**Why.** Manga puts `！！` on calm lines. The burst detector needs a drawn outline, so speed-line backgrounds don't count; it reaches 0.89 precision and 0.69 recall on labelled bursts.

**Tried and rejected.**

- A `!!` ending or capitals as a shout: many calm bubbles got the shout face.
- Bursts from pointed lobes alone: 28% recall at 71% precision.

## A block is split per bubble, never per column

**Decision.** `detect.split_by_bubble` cuts a block only between bubbles or lobes. A light area counts as a bubble only when it holds at least 3 times its text's pixels.

**Why.** In a toned bubble only the white edge around each column is light, so each column became a tiny sliver block. Slivers held up to 2.4 times their text's pixels and real bubbles 3.8 times or more.

**Tried and rejected.**

- A rule from the median gray: toned bubbles vary too much, and white bubbles split too.

## A joined bubble is cut at its notches, and a block owns only its own text

**Decision.** When the distance map shows one lobe, the bubble is cut between its two deepest outline notches if both are deep enough; outlines with many notches (bursts, jagged boxes) are never cut. Only text inside the block's own box counts.

**Why.** A small lobe on a big one gives no second distance peak, so joined pairs were lettered in one lobe. The cut splits 43 of 51 labelled pairs, for 1 wrong split among 6 single bubbles.

**Tried and rejected.**

- Finer distance-map levels: found 3 of 51 pairs and changed every shared bubble.
- Flooding lobe seeds to the neck in detection: worse on every real page it touched.
- A 15% notch depth instead of 20%: 5 more wrong splits for 1 more pair.

## Text set side by side stays one block

**Decision.** A block stays whole when two parts sit side by side on one column grid with a gap under half the column width.

**Why.** Two real lobes have two margins and an outline between their texts, so the gap can't be that small; this fixed split captions and cut-off kana. Four wrong splits of single bubbles remain, and no shape feature tells them from real pairs.

**Tried and rejected.**

- Re-merging pieces that OCR reads as one sentence: real pairs often carry one sentence across, and no particle, punctuation or confidence rule separated them.

## Text sits at the bubble's centroid

**Decision.** Text is centred on the bubble interior's centroid. A layout more than 5% of the bubble's height off it is a fault, so a size up to 10% smaller at the centroid wins; points toward the inscribed circle's centre are tried within that 5% before falling back to it.

**Why.** The inscribed circle sits at the widest row, so in tapered or tailed bubbles text was set low. It halved the bubbles more than 10% off centre (97 to 49 of 1379).

**Tried and rejected.**

- Keeping whichever point lined better: text sat low in egg-shaped bubbles.
- Walking to the inscribed centre without the 5% limit: more bubbles placed worse.
- The fault without any walk: shrank more bubbles, left long names off centre.
- Allowing 20% or 30% smaller: barely more centred, more small bubbles.

## A big bubble whose text swims grows past the page band

**Decision.** Bubbles grow up to 1.2 times the page size. One of two or more lines still under 20% ink cover keeps growing to 20%, up to 1.5 times. A single line stays in the band.

**Why.** The cap left tall ovals at 13% cover. Lifting it for all would make roomy bubbles jump above their neighbours, and a short line blown up reads as shouting.

## Each lobe of a shared double bubble is its own region

**Decision.** When blocks share a balloon, typeset floods the splitter's seeds down the distance map so the cut follows the neck, and each part gets its own margin.

**Why.** Splitting by the nearer block box gave most of a small lobe to the big lobe's block and lettered the small lobe's text in a strip.

**Tried and rejected.**

- Cutting at the nearest seed: cut across the big lobe, since a seed is only its core.
- OpenCV's watershed: floods by colour, not height, and made rings.

## A missed line counts by its share inside a weak block

**Decision.** `detect.uncovered_lines` keeps a rescued line group when at least half its box lies inside a weak block candidate.

**Why.** IoU over 0.3, the old rule, punished a small line wholly inside a big candidate. On current pages the score gate decides first, so nothing visible changed yet.

## Honorifics are kept

**Decision.** Japanese honorifics stay romanized and hyphenated (Hiroya-kun), never Mr. or Teacher, and are added only where the Japanese has one. A family term is translated whole (big brother) or romanized whole (Onii-sama), never "Brother-sama".

**Why.** It keeps how characters address each other. The bare-name rule cut invented honorifics on OpenMantra from 28 lines to 11.

**Tried and rejected.**

- Naming kinship terms in the prompt: お姉ちゃん became Onii-chan, then sisters' names swapped.
- "Only names and honorifics are romanized": gave "Brother-sama".

## Korean reads through AnimeText and PaddleOCR and keeps address terms

**Decision.** With `source_lang=ko`, AnimeText finds lines, PaddleOCR reads them, all text is horizontal, and a Korean prompt is used. Each language is a `Language` record in `server/yomikae/language.py`; the pipeline never branches on a language code. Address terms (hyung, noona, -ssi, -nim) stay romanized, and he or she is written only when the gender is shown.

**Why.** comic-text-detector missed about 10 of 88 dialogue lines and called narrow Korean bubbles vertical; AnimeText missed 0 to 1. PaddleOCR read dialogue at 2.0% character error against Kemolate's 7.0%. The gender note halved gender mistakes. The path still misses its 85% goal, mostly from misreads and merged boxes.

**Tried and rejected.**

- Kemolate OCR: won on a one-series sample, lost on a wider one.
- A junk-block filter: not needed, junk was rare.
- Asking the model to infer speaker from earlier lines: no effect on gender mistakes.
- Sending the page image: no effect on gender mistakes.
- Reading look-alike misreads as the nearest word: within noise.
- Splitting merged boxes at row gaps: caption gaps can be smaller than line gaps.

## A whole page goes to the translator in one call

**Decision.** One call per page, with up to 2 earlier pages from the last 5, the name list with a source line per name, and lines already translated. A line already translated in the work is reused unless it has under 2 letters.

**Why.** Japanese splits sentences across bubbles, earlier pages settle speaker and tone, and the list keeps spellings stable. Bare English names made Gemma give a listed name to an unlisted character.

**Tried and rejected.**

- Listing a name only after two uses: the model drifted first.
- Reusing very short lines: one wrong `？` spread across a series.
- The next pages' Japanese as context: no gain, 14 to 28% more prompt.
- Dropping filler pages from context: within noise.

## Pages of one work are translated one at a time

**Decision.** Pages of one `context_key` are translated one at a time in arrival order. Detection, OCR and erasing still overlap, and other works don't wait.

**Why.** With 2 pages in flight, the second was translated before the first had English and lost its context, names and reuse.

**Tried and rejected.**

- One page at a time from the extension: a slow download would hold the only slot.

## A cut-off sound before the same sound is a stutter

**Decision.** A bubble of one kana, followed by a bubble starting with that sound, is lettered as a stutter of the next word ("D-"). It skips `！`/`？` endings, repeats like はは, and bare vowels.

**Why.** Gemma read the fragment as a word (ふっ as "Heh."). COMET scores right fragments low, so lines were judged by reading.

**Tried and rejected.**

- Counting bare vowels: あ before ありがとう became "Th-".
- A prompt line about stutters: within noise, added stray hyphen fragments.

## A bare うち is the speaker

**Decision.** The prompt says a bare うち is usually the speaker's "I" or home, and "we" only when clearly speaking for a group.

**Why.** It is common for girls and in Kansai speech; うちな had become the name "Uchina" in every run.

## Names come from a per-work list and printed furigana

**Decision.** Each work keeps a name list; entries have Japanese, reading, English, a source (`auto`, `furigana`, `user`) and a kind (`name` or `term`). `user` names always win. Printed furigana is read and sent as readings; multi-kanji readings the English spells are stored, one-kanji ones only with honorific evidence. [contract.md](contract.md#names-of-a-work) has the API.

**Why.** Gemma guesses kanji names (在藤 as Zaito, not Arifuji); with readings it matched the reference. Most one-kanji furigana words are ordinary words. A kind tie is `name`, since forcing either kind was within noise.

**Tried and rejected.**

- Only readings before an honorific: kept 1 of 1,120, as names appear bare.
- Storing every one-kanji name: mostly ordinary words.
- Searching above horizontal blocks for furigana: the box already holds it.
- Hiding `auto` names by any saved Japanese plus any honorific: hid other characters.

## Retranslating reads the page again

**Decision.** A retranslate reruns detection, OCR, furigana and erasing on the original image and matches bubbles by box overlap. The cache keeps only the rendered page and `result.json`, and a retranslated line wins in the line memory.

**Why.** Typesetting needs masks and balloon sharing, not just the erased page, and re-reading costs little beside the translate call.

**Tried and rejected.**

- Caching the erased page and masks: would cut cache capacity from about 9,600 pages to 3,600 for a rare action.

## The translator replies with a list of strings

**Decision.** The reply is `{"translations": [...]}`, one string per line in order. A bad count or JSON inside a string is retried in halves, stopping when both halves have no list.

**Why.** It cut translate time from about 2.4 s to 1.4 s per page, with scores within noise.

**Tried and rejected.**

- Id and text objects per line: half the tokens were ids and keys.
- Ordering for LM Studio's prompt cache: slower; cached prefixes cost as much.
- More than 2 pages in flight: each runs at half speed.

## Gemma 4 12B QAT stays the translator

**Decision.** Gemma 4 12B QAT at Q4_K_M is the development and recommended translator.

**Why.** Four challengers lost in scores and blind reads, and Claude Opus 5.5 was only about 0.008 COMET higher. Its name mix-ups came from the prompt and were fixed.

**Tried and rejected.**

- Hy-MT2-7B: faster, but nearly twice the major errors.
- Ministral-3-14B-Instruct-2512: adds quotes, markdown and content.
- Abliterated Gemma 4 12B Q6_K: answers lines with id tags.
- gpt-oss-20b: not run; too big for 16 GB beside the server, refuses often.

## Translation sends text, not the page image

**Decision.** The translator gets OCR'd text only, without the page image.

**Why.** The image left COMET within noise, lost a blind read 6 pages to 12, and was 27 to 53% slower. `translation_bench.py --image` can recheck future models.

**Tried and rejected.**

- The plain page image: mistranslated family terms and names.
- The image with tagged line ids: slightly lower, just as slow.

## The server renders the page and the extension swaps the image

**Decision.** The server returns the page with English lettered in, and the extension swaps it for the original.

**Why.** Erasing already makes a new image, the typesetter works in the page's own pixels, and the result shows the same at any size.

## Each site has a mode

**Decision.** Each site translates every page or only clicked images. X, pixiv and sites without an adapter start in click mode.

**Why.** Automatic mode on a timeline wastes GPU on photos; on a reader site it translates ahead.

## The app is public and site adapters can stay private

**Decision.** The repo carries adapters for platforms where artists publish their own work. Others go in `extension/adapters.local/` or `YOMIKAE_ADAPTERS` and are compiled in. See [adapters.md](adapters.md).

**Why.** Manifest V3 forbids remote code, so adapters must be compiled in.

## Only the extension may call the server, with no token

**Decision.** The server accepts only requests with a `chrome-extension://` `Origin` (or none, with no cross-site `Sec-Fetch-Site`), a loopback `Host`, from this machine. `YOMIKAE_EXTENSION_ID` can pin ids.

**Why.** Any page can `POST` to `127.0.0.1` without preflight, and DNS rebinding beats CORS; browsers set these headers and pages can't forge them. Other extensions can still `GET`, and hosts resolving to private addresses still pass.

**Tried and rejected.**

- A per-install token: must be pasted by hand after every reinstall, no gain against pages.
- Checking addresses via `chrome.webRequest`: wider permission, and the request is sent anyway.

## Uploads are decoded only as web image formats, with Pillow 13

**Decision.** Uploads open only with Pillow's JPEG, PNG, WebP, GIF and AVIF plugins, on Pillow 13 or newer, and over 40 million pixels are refused before decoding.

**Why.** Pillow 13 fixed 44 advisories, and hostile sites reach the decoder through the extension. The pixel cap bounds memory but allows 800x50000 webtoon strips.

## Local install only

**Decision.** You install the extension unpacked from your own build, not from the Chrome Web Store.

**Why.** It needs a local server and LLM, and a store build would lack your own adapters.

## MIT License

**Decision.** Yomikae is MIT. Code ported from manga-image-translator was replaced: `lama.py` re-ported from Apache-2.0 LaMa, the rest rewritten clean room.

**Why.** MIT allows reuse anywhere, and all other code had one author. Some numeric settings remain, and models aren't covered; see [credits.md](credits.md).

## Anime Ace when you have it, Shantell Sans otherwise

**Decision.** Dialogue uses Anime Ace 2 when `server/fonts/animeace2_reg.ttf` exists, else the bundled Shantell Sans Medium.

**Why.** Anime Ace is personal-use only. Shantell Sans was the closest open match of 34, at the same width, which decides line breaks.

**Tried and rejected.**

- Kalam Bold: weaker match, 13% narrower.

## Detection stays on the GPU

**Decision.** Detection and balloon segmentation run on the GPU with capped memory pools, releasing cached memory after each page. `YOMIKAE_DETECT_DEVICE=cpu` and `YOMIKAE_LOW_VRAM=1` move them.

**Why.** The CPU costs about 0.95 s more per page, and the caps fixed the memory growth that prompted a move.

**Tried and rejected.**

- CPU by default: briefly shipped, reversed for the 0.95 s.

## Lobe counting and punctuation-only lines rolled back

**Decision.** Both changes were reverted at the owner's request.

**Tried and rejected.**

- Counting a balloon's lobes once in page medians: shrank some bubbles.
- Returning punctuation-only lines without the model: OCR already drops them.

## Letters are never squeezed

**Decision.** Letters are always normal width; narrow bubbles get hyphenation, then smaller text.

**Why.** The owner found squeezed text too skinny.

**Tried and rejected.**

- Squeezing to 80% then 70% width: too skinny.

## A line whose translation has no words is asked again

**Decision.** A worded line answered with only symbols is asked again alone, then left in Japanese. Credit words (作, 画) outside balloons are dropped, and a word hyphen-split across two lines resends both.

**Why.** OCR fed a title and credit before `変態♡`, and the model moved the word out, leaving a heart.

**Tried and rejected.**

- Changing the reply format: every format moved the word.
- Reverting to v0.2.0: broke 8 of 10 times; the layout is the cause.

## A page the translator never answered fails instead of being saved

**Decision.** A page with no English and an unreadable reply fails with `translator_error` (500), quoting the reply, and isn't cached. Splitting stops when both halves have no list.

**Why.** A refusing model would otherwise cache Japanese pages silently. Full splitting took 2n−1 calls per Retry.

**Tried and rejected.**

- Answering 503: the extension would resend in a loop.
- Failing on any unreadable line: withholds readable pages.

## A cached page belongs to the translator that made it

**Decision.** `result.json` records the translator, and only that translator is served the page; others treat it as absent. Unrecorded pages count as `openai`.

**Why.** Cache keys ignored the translator, so switching served the old one's pages, lines and names.

**Tried and rejected.**

- Raising PIPELINE_VERSION: deletes every cached page.
- Treating unrecorded pages as absent: retranslates all of them.

## A version bump keeps the line memory

**Decision.** At startup, before deleting an old version folder, the server copies its `result.json` files forward to feed line memory and names. Pages with another `TRANSLATION_VERSION` aren't copied.

**Why.** Frequent bumps for lettering changes wiped names mid-work and cost retranslation.

**Tried and rejected.**

- Separate stage versions with re-lettering: needs every stage stored; line memory saves the costly call alone.

## A Claude subscription translates through `claude -p`

**Decision.** `YOMIKAE_TRANSLATOR=claude` runs `claude -p` per call with `--tools ""`, `--safe-mode`, no session, no image, and without the uncensored-content line. Default is Sonnet 5.5 at low effort. `codex` runs `codex exec` with its shell off.

**Why.** The reader has a subscription, not a key. Page text is untrusted, so no tools or settings; the uncensored line could read as evasion to a hosted model.

**Tried and rejected.**

- Haiku 5.5 default: won on Korean, unmeasured on Japanese.
- Opus 5.5: barely ahead of Gemma, too costly.
- Codex default setup: read local files, about 14,000 tokens a call.

## The server finishes a page after the reader's request gives up

**Decision.** After the extension's 180 s timeout, the server finishes and caches the page. Each call stops at 180 s, and lines are resent only in the first 120 s.

**Why.** Retry then hits the cache instead of paying twice.

**Tried and rejected.**

- An extension deadline per call: needs contract changes; only if hangs appear.

## One translator per server, with no fallback

**Decision.** A server runs one translator, and a refused page fails.

**Why.** Fallback pages wouldn't count as cached for the main translator, and a cloud fallback sends text where the reader didn't choose.

## A signed-out or used-up command line translator waits instead of failing

**Decision.** A signed-out or rate-limited `claude` or `codex` gives `translator_unavailable`, and health reports it for 60 seconds.

**Why.** Pages failed one by one while health said fine. Health remembers, or the extension would loop.

## `google_free` was removed

**Decision.** `google_free` was removed; setting it fails at startup.

**Why.** It used an undocumented endpoint, sent text to Google without warning, and no cached page used it.
