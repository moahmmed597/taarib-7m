# Taarib

**Localize PC games into natural Arabic with an AI coding agent.**

Taarib (تعريب, "Arabization") is a project template for
[Claude Code](https://claude.com/claude-code) and OpenAI Codex. You point the
agent at a game you own. It finds the text, translates and proofreads it, makes
the Arabic display correctly, and installs a patch you can remove.

**Website:** [Arabic](https://abdallah28r.github.io/taarib/) ·
[English](https://abdallah28r.github.io/taarib/en/) (includes an illustrated install guide)

> Unofficial community project. Not affiliated with, endorsed by, or sponsored by
> any game publisher, engine maker, Anthropic, or OpenAI.

## What you get

- **Translation you can check:** separate translator and proofreader roles, a
  shared glossary, and checks for placeholders and markup.
- **Arabic that displays correctly:** right-to-left order, joined letters, and
  line wrapping fitted to the game's text boxes.
- **Safe changes:** every game file is backed up first, and the patch can be
  removed.
- **Pages that show the work:** progress, tasks, every line before and after, and
  every image before and after.
- **Knowledge of many engines:** Unity, Unreal, Godot, Ren'Py, RPG Maker,
  GameMaker, MonoGame/XNA, Source, Paradox, and more. See [`engines/`](engines/).

Arabic rendering differs between engines, so you always confirm the result in the
game yourself.

## Requirements

- Windows (main target)
- [Python 3](https://www.python.org/downloads/) (tested with 3.13)
- [Git](https://git-scm.com/downloads)
- Claude Code or Codex, with an active subscription
- A legally owned copy of the game

## Install

1. Open a terminal in the folder where you keep your projects, then download the
   template:

   ```bash
   git clone https://github.com/abdallah28r/taarib.git
   ```

2. Install the Python packages:

   ```bash
   cd taarib
   pip install -r requirements.txt
   ```

3. Make one copy of the `taarib` folder for each game, and name the copy after the
   game. Keep the original clean.

## Use

1. Open the game's copy as your project folder in Claude Code or Codex.
2. Say **"localize the game"** or **«عرّب اللعبة»**.
3. Answer the agent's first set of questions: the game's name and location, and how
   you want it to work.
4. Check the pilot when asked. This is a short test of Arabic inside the game.
5. Play the game when asked for the final test.

Open `dashboard.html` at any time to see progress.

## What is sent to AI services

Your AI tool sends the game text it works on to its provider (Anthropic or OpenAI),
under your account and their terms. If you include images, those images are also
sent to OpenAI through Codex for editing, but only if you answer yes when asked. Do
not use this template on material you are not allowed to send.

Taarib itself has no server and collects nothing. Sharing your project's lessons
with the developer is optional and manual.

## Legal use

- You are responsible for following the game's license (EULA), the terms of your AI
  provider, and the laws of your country.
- Translating a game and sharing the translation can need permission from its
  copyright owner. Taarib will not build a shareable package until you record that
  permission and a content review. This record is a reminder, not legal clearance.
- Never share game files, extracted game text, game art, or fonts you have no right
  to share.
- Do not use this template with online games or games that use anti-cheat. Taarib
  does not bypass DRM, anti-cheat, signatures, or other access controls.
- Taarib never decrypts game data or reads keys, so games whose text exists only in
  encrypted archives are not supported.
- Adding code to a game runs only with your explicit approval for that game. A
  game's license may forbid it. Read
  [`references/extraction-integration.md`](references/extraction-integration.md) first.
- AI output can be wrong. Taarib is provided without warranty, so keep your own
  backups.

## Development

```bash
python -m unittest discover -s tests
python scripts/verify_template.py
```

See [`CONTRIBUTING.md`](CONTRIBUTING.md), [`SECURITY.md`](SECURITY.md), and
[`references/scripts.md`](references/scripts.md).

## License

[MIT](LICENSE), **except** the documents adapted from the *Arabic Game Localization
Playbook*, which stay under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) lists them. Game and product names
belong to their owners.

## Acknowledgments

[Arabic Game Localization Playbook](https://github.com/Xxdm234/Arabic-Game-Localization-Playbook)
by MXIAUDIO and contributors, whose engine guides and font and patch tools are adapted
here. Thanks also to [asgore-undertale](https://github.com/asgore-undertale) and
[Arabic / Persian Text Shaper](https://github.com/KKING-ar/Arabic-Reshaper) by Ai Haka
for ideas.

## Feedback

Run `python scripts/loc.py experiences` to pack your project's lessons, then send the
file to the [Hoshibana Discord server](https://discord.gg/8vFUB9VnQ3) or to
[@abdallah28r](https://x.com/abdallah28r) on X.
