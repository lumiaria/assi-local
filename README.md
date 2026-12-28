# Assi Local

A Linux terminal assistant for local [Ollama](https://ollama.com/) models. Chat in memory, turn text into trilingual study drafts, check each quotation and save an Anki TSV when you are ready.

![Dark theme with Chat, Study and Models shortcuts](docs/images/start.png)

[Install from a signed Linux repository](docs/INSTALL.md) · [Light theme](docs/images/light.png) · [Memory tools](docs/MEMORY_PRIVACY.md) · [Releases](https://github.com/lumiaria/assi-local/releases)

## Get started

Install the `assi-local` package using the [APT, DNF or Pacman instructions](docs/INSTALL.md). Alternatively, from this source directory on Linux with Python 3.11 or later, use a dedicated environment.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
assi-local --version
assi-local
```

The interface, language selection, themes, help and empty memory template work offline without a model. For inference, start a trusted local Ollama server on `127.0.0.1:11434` with a chat model installed. Run `/models` and choose one by number or name, such as `/model 1`. The app does not download weights. Card drafting needs structured output and a model that understands all three languages.

| Action | How |
| --- | --- |
| Browse shortcuts | **F7** opens search. Confirm to fill the editor, then review and press **Enter** to send. |
| Select the interface language | **F9** or a single sentence such as “把界面改成中文”, “Bitte auf Deutsch umstellen” or “Switch the interface to English”. English is the initial default. |
| Edit a message | **Alt+Enter** adds a line. **Esc** returns from a menu or requests cancellation of a running generation. |
| Read longer answers | **Page Up** and **Page Down** move through the conversation. |
| Change colors | `/theme paper`, `/theme bauhaus` or `/theme forest`. |
| End a session | Export any drafts you need first. Use `/new` to clear the current session or `/quit` to exit. |

For a line-by-line chat, use `assi-local --plain`. For one question, use `assi-local --ask "Why does a longer pendulum swing more slowly?"`. In chat, type `/help` for more commands.

## Study from a source

Start a message with `/cards ` and paste text, or use `/cards @` followed by a local path. For example, try this inside the app.

```text
/cards @lecture notes.md
/drafts
/export review.tsv
```

The same task from the shell can show all drafts and write a new file in one command.

```sh
assi-local --cards "lecture notes.md" --output review.tsv
```

- Input is UTF-8 text or Markdown up to 512 KiB. Long sources are split into overlapping sections. The model may suggest up to five drafts per section.
- Each draft needs English, German and Simplified Chinese fields and a quotation found in that section. The app drops malformed entries and duplicate question text. It shows the source line and the number of sections that yielded no new cards.
- **Review every draft.** A matching quotation cannot guarantee that a claim or translation is correct. Some ideas may be missed. If a batch fails, the previous drafts stay available.
- Export creates a new, private UTF-8 TSV file. In Anki, preview it as two fields with HTML enabled, then choose your target deck. This edition does not access collections, grade cards or sync accounts.

## What stays on disk

Only your selected interface language, theme and model name are saved under `$XDG_CONFIG_HOME/assi-local` (normally `~/.config/assi-local`). Chats and drafts stay in application memory until you quit. Exported files, shell history and any logs kept by your terminal or inference server have their own lifetimes. Avoid putting private content in command-line arguments.

The model client uses loopback HTTP, excludes advertised remote models and provides no shell, browser or file tools to the model. Check the configuration of your own Ollama server before processing sensitive material. There is no account, bundled profile, analytics, startup service or background synchronization.

## Development

Run `python -m unittest discover -s tests` from the checkout with the dependencies installed. The tests use synthetic examples. [Packaging notes](https://github.com/lumiaria/assi-local/tree/main/packaging) explain how the repositories are built.

Released under the [MIT license](LICENSE). Models and other programs are distributed separately under their own terms.
