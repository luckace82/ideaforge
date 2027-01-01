# IdeaForge user guide

1. [Install](#1-install)
2. [Choose your AI](#2-choose-your-ai)
3. [Find ideas](#3-find-ideas)
4. [Judge an idea](#4-judge-an-idea)
5. [Check whether it already exists](#5-check-whether-it-already-exists)
6. [Organize your vault](#6-organize-your-vault)
7. [Run discovery on a schedule](#7-run-discovery-on-a-schedule)
8. [Back up, move and uninstall](#8-back-up-move-and-uninstall)
9. [When something goes wrong](#9-when-something-goes-wrong)

The pictures use sample data.

## 1. Install

### Linux

On Ubuntu 24.04 or later, download the `.deb` from
[Releases](https://github.com/luckace82/ideaforge/releases/latest) and run `sudo apt install ./ideaforge_*_amd64.deb`.

To build it yourself, you need [uv](https://docs.astral.sh/uv/), which also provides Python.

    git clone https://github.com/luckace82/ideaforge.git
    cd ideaforge
    uv venv --python 3.12 .venv
    uv pip install --python .venv/bin/python -r requirements-dev.txt
    packaging/build.sh
    packaging/install-user.sh

Open **IdeaForge** from your applications menu. To update, run `git pull` and then every command after `cd ideaforge` again, except `uv venv`. Your ideas are kept.

### Mac

On a Mac with Apple silicon (M1 or later), download the zip from
[Releases](https://github.com/luckace82/ideaforge/releases/latest), open it and move **IdeaForge** to Applications. To
build it yourself, for example on an Intel Mac, you need [uv](https://docs.astral.sh/uv/):

    git clone https://github.com/luckace82/ideaforge.git
    cd ideaforge
    uv venv --python 3.12 .venv
    uv pip install --python .venv/bin/python -r requirements-dev.txt
    packaging/build-mac.sh
    cp -R dist/IdeaForge.app /Applications/

Open **IdeaForge** from Applications. If you copied the app from another Mac or downloaded it, macOS blocks it the first
time because it isn't signed by a registered Apple developer. Open **System Settings > Privacy & Security** and choose
**Open Anyway**.

To update, delete IdeaForge from Applications and download the new version. If you built it yourself, run `git pull`, then repeat the last three commands.

On a Mac, these parts of the guide differ:
- Use Command instead of Ctrl in shortcuts.
- Your ideas and the log are in `~/Library/Application Support/IdeaForge` instead of `~/.local/share/ideaforge`.
- API keys are kept in the Keychain. After an update, macOS may ask you to allow access again.
- To check the setup, run `/Applications/IdeaForge.app/Contents/MacOS/ideaforge --check`.
- To uninstall, delete the app from Applications.

## 2. Choose your AI

Open **Settings** and choose a **Provider**. You can switch at any time without losing anything.

| Provider | Cost | Your ideas go to | Good for |
|---|---|---|---|
| Ollama | Free | Nobody | Privacy, working offline |
| Claude Code | Counts towards your Claude plan's limits | Anthropic | Better ideas with no API key |
| Claude API | Pay per answer | Anthropic | Better ideas without using up your plan |
| OpenRouter | Depends on the model | OpenRouter and the model's maker | Trying other models |

![Claude Code settings](images/settings_claude_code.png)

### Claude Code, with your Claude plan
No API key is needed. IdeaForge runs the `claude` program you already have.

1. In **Provider**, choose **Claude Code, with your Claude plan**.
2. In **Claude Code account**, choose which sign-in to use. **Default** is the one in `~/.claude`. Others, such as
   `~/.claude-second`, appear by folder name.
3. In **Model**, keep **Automatic** or choose one. `sonnet` is a good start; `opus` uses your limits faster.
4. Wait for **Signed in**. If it says you aren't signed in, run `claude` in a terminal, type `/login`, then choose
   **Check connection**. For another account, start it with its folder:
   `CLAUDE_CONFIG_DIR=~/.claude-second claude`

Good to know:
- Discovery, evaluation and research share your plan's limits with your coding. If you reach a limit, IdeaForge shows
  Claude Code's message, and you can switch to Ollama meanwhile.
- If an account belongs to your employer, your ideas are sent through that organization's account.
- Claude gets text only. It can't use tools, read your files or load your Claude Code instructions.
- This is for your own use. Anthropic
  [doesn't allow apps](https://code.claude.com/docs/en/legal-and-compliance) to send other people's requests through
  their Claude plans. If you ever share IdeaForge, have those people use the Claude API.

### Claude API
This needs a [Claude Console](https://platform.claude.com) account with credit. It is billed separately from your Claude plan, though some
plans include monthly API credits that you can claim on claude.ai.

1. Give IdeaForge access in one of two ways:
   - Sign in from a terminal: `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`
   - Or create an API key in the Console, paste it in **Settings > API key** and choose **Save key**. It is stored in
     your system keyring, not in a file.
2. In **Provider**, choose **Claude API, in the cloud**.
3. Choose **Check connection**. The **Model** list then shows what your account offers.

The default model is `claude-opus-5-6`. Anthropic keeps data sent to this model for 30 days. If Claude declines a
request for safety reasons, it is passed to another Claude model automatically.

What it costs, from one measured run with Sonnet at January 2027 prices:

| Action | Sonnet 5.6, measured | Opus 5.6, estimated at twice the price |
|---|---|---|
| Find and evaluate one idea | about $0.03 | about $0.06 |
| Research one idea | about $0.04 | about $0.08 |

Your costs will vary. Set a spending limit in the Console to be safe.

### Ollama
Install [Ollama](https://ollama.com) and get a model:

    ollama pull llama3.1:8b
    ollama pull nomic-embed-text    # optional: recognizes repeats that use different words

IdeaForge starts Ollama when needed and stops it when you close the app. Only Ollama can compare meaning. With the
other providers, repeats are recognized by their wording.

### OpenRouter
Choose **OpenRouter**, save your key, choose **Check connection** and then pick a model.

## 3. Find ideas

![Discover](images/discover.png)

1. Open **Discover** and choose what you are looking for:
   - **Things to build:** products one developer could start.
   - **Unsolved problems:** the problem matters more than the solution.
   - **New technology:** reads recent papers and discussions first.
   - **Cross-industry:** uses a method from one field in another.
2. Choose one or more fields, or add your own.
3. Choose how many and select **Find ideas**. Progress is shown at the bottom, where you can also stop. Ideas appear one
   by one, and those already found are kept if you stop.
4. **Save** what you like and **Dismiss** the rest. Dismissed ideas won't be suggested again.

Tip: one or two fields at a time give more specific ideas than many.

## 4. Judge an idea

Select an idea's title to open it, then the **Evaluation** tab.

![Evaluation](images/detail_evaluation.png)

The score out of 100 combines impact (30%), feasibility (25%), novelty (20%), monetization (15%) and ease of
building (10%). From 70 it says "Worth a closer look", from 50 "Promising, with open questions".

The ratings are an AI's opinion. Use them to decide what to read first, and read **Biggest risk** before you get excited.

## 5. Check whether it already exists

**For a saved or suggested idea:** open it and choose **Research**. IdeaForge searches websites, GitHub, Hacker News,
arXiv and journals, compares what it finds and updates the evaluation.

![Research](images/detail_findings.png)

- **Evidence against:** reasons not to build it. Read this first.
- **Verified findings:** the quote was found word for word in the source. Open the link to check the context.
- **Hypotheses:** guesses by the AI, for you to check.

**Reading a source:** select its title. The page opens inside IdeaForge.

![Built-in browser](images/browser.png)

- **Back to IdeaForge** returns to where you were. **‹** and **›** move between pages you have visited.
- **Open in default browser** is for anything you want to keep, sign in to or download. Files such as PDFs can't be shown
  inside the app.
- Cookies and history are forgotten when you leave the page, so sites may ask about cookies every time.
- To always use your default browser, switch off **Settings > Research sources > Open links inside IdeaForge**.

**For a quick look at anything:** open **Research**, describe it and choose **Search**. This works without any AI. Choose
**Save as an idea** to keep it.

"Nothing close was found" means these searches found nothing. It doesn't prove that nobody has built it.

## 6. Organize your vault

- **Find:** type in the search box, or filter by status, category, tag and score.
- **Status:** open an idea and set it to shortlisted, researching, planned, building or rejected. Shortlisted ideas also
  show on the dashboard.
- **Tags and text:** choose **Edit**. Separate tags with commas.
- **Notes:** the **Notes** tab saves as you type.
- **Your own ideas:** choose **Add your own idea**, then evaluate and research them like any other.
- **Share:** **Export** writes everything about an idea to a Markdown file.
- **Undo a dismissal:** filter by **Dismissed suggestions** and choose **Bring back**.

Shortcuts: Ctrl+1 to Ctrl+6 open the pages, Ctrl+F searches the vault, Ctrl+N adds an idea, Ctrl+Q quits.

## 7. Run discovery on a schedule

![Schedule](images/schedule.png)

Open **Schedule** and choose **New schedule**. Pick every day, chosen days or every few hours, then the fields and the
number of ideas. IdeaForge has to be open at that time. If it wasn't, it catches up once the next time you open it, unless
you switch that off.

With Claude Code, Claude API or OpenRouter, every scheduled run uses your limits or money. Start with a small number.

## 8. Back up, move and uninstall

- **Back up:** Settings > **Back up now**.
- **Restore or move to another computer:** close IdeaForge and copy the backup to
  `~/.local/share/ideaforge/ideaforge.db`. If files ending in `-wal` or `-shm` are beside it, delete those two first.
  API keys aren't included, so enter them again.
- **Uninstall:** `packaging/install-user.sh --remove`. Your ideas stay in `~/.local/share/ideaforge`.

## 9. When something goes wrong

Run `~/.local/bin/ideaforge --check` to see what is working.

| Message | What to do |
|---|---|
| Ollama has no chat model yet | Run `ollama pull llama3.1:8b` |
| Claude Code isn't signed in | Run `claude` in a terminal and use `/login`. Check that the right account is chosen |
| Claude Code reported: … limit … | Wait until your limit resets, or switch the provider |
| Claude rejected the API key | Save the key again, and check in the Console that it is still active |
| Your Claude Console account has no credit left | Add credit under Billing in the Console |
| The AI model's answer wasn't usable | Try again. If it keeps happening, choose a larger model |
| Everything … was too close to ideas you've already seen | Choose other fields or another kind of discovery |
| Links open in your default browser although the setting is on | Run `ideaforge --check-browser` to see what is missing |
| Not searched: DuckDuckGo … | It sometimes blocks automated searches. Try again later; the other sources still work |

Details are in `~/.local/share/ideaforge/ideaforge.log`.
