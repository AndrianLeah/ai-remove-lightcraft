<p align="center">
  <a href="https://andrianleah.github.io/ai-remove-lightcraft/"><picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="assets/marketing/readme-raccoon-still.webp">
    <img src="assets/marketing/readme-raccoon.webp" width="100%" alt="An engraved raccoon leans over a carved frame that holds a photo of a courtyard in Pompeii. It lifts three visitors out of the photo, one after the other, and leaves them on two paper clouds. The courtyard stays, with nobody in it.">
  </picture></a>
</p>

<h1 align="center">AI Remove</h1>

<p align="center"><strong>It takes things. Never your photos.</strong><br>
Takes people, ropes and parked cars out of your photos, inside <a href="https://github.com/storytold/lightcraft">LightCraft</a> and <a href="https://github.com/emmertex/chromaforge">Chromaforge</a>.<br>
All on your own computer. RAW in, RAW out.</p>

<p align="center">
  <a href="https://github.com/AndrianLeah/ai-remove-lightcraft/releases/latest"><strong>Download for Windows, macOS or Linux</strong></a> ·
  <a href="https://andrianleah.github.io/ai-remove-lightcraft/">Play with the raccoon</a> ·
  <a href="GUIDE.md">Guide</a> ·
  <a href="README.it.md">Italiano</a>
</p>

<p align="center">
  <a href="https://github.com/AndrianLeah/ai-remove-lightcraft/actions/workflows/ci.yml"><img src="https://github.com/AndrianLeah/ai-remove-lightcraft/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/AndrianLeah/ai-remove-lightcraft/releases/latest"><img src="https://img.shields.io/github/v/release/AndrianLeah/ai-remove-lightcraft?sort=semver&amp;label=release&amp;color=f5c518" alt="Latest release"></a>
  <a href="https://github.com/AndrianLeah/ai-remove-lightcraft/releases"><img src="https://img.shields.io/github/downloads/AndrianLeah/ai-remove-lightcraft/total?color=f5c518" alt="Downloads"></a>
  <a href="LICENSE.txt"><img src="https://img.shields.io/github/license/AndrianLeah/ai-remove-lightcraft?color=0b0b0c" alt="MIT licence"></a>
</p>

<p align="center"><em>Unofficial: not made, sponsored or endorsed by the ArtCraft team, who make LightCraft, nor by Chromaforge's contributors.</em></p>

## What it likes to take

Whoever walks into the frame, whatever was parked there. Your subject stays where it is.

<table>
  <tr>
    <th width="50%">Before</th>
    <th width="50%">After</th>
  </tr>
  <tr>
    <td><img src="site/img/queue-before-1200.webp" alt="A paved street in Pompeii, with a long queue of visitors along the left wall"></td>
    <td><img src="site/img/queue-1200.webp" alt="The same street, empty: the wall and the pavement go on where the queue was"></td>
  </tr>
  <tr>
    <td colspan="2"><strong>A whole queue.</strong> Pompeii.</td>
  </tr>
  <tr>
    <td><img src="site/img/square-before-1200.webp" alt="The gravel square in the gardens of Schönbrunn, Vienna, with dozens of people walking"></td>
    <td><img src="site/img/square-1200.webp" alt="The same square with nobody in it, up to the Neptune Fountain"></td>
  </tr>
  <tr>
    <td colspan="2"><strong>Everyone out for a walk.</strong> Vienna.</td>
  </tr>
  <tr>
    <td><img src="site/img/rope-before-1200.webp" alt="A stone counter in Pompeii behind a rope and its post, with a visitor at the left edge"></td>
    <td><img src="site/img/rope-1200.webp" alt="The same counter, whole, without the rope, the post and the visitor"></td>
  </tr>
  <tr>
    <td colspan="2"><strong>A rope and its post.</strong> Pompeii.</td>
  </tr>
  <tr>
    <td><img src="site/img/cars-before-800.webp" alt="The stone wall of a castle, with three cars parked in front of it"></td>
    <td><img src="site/img/cars-800.webp" alt="The same wall without the cars: its stones reach the ground"></td>
  </tr>
  <tr>
    <td colspan="2"><strong>Three parked cars.</strong> Molise.</td>
  </tr>
</table>

Real photos, and results with no retouching by hand. RORem, the model AI Remove starts with, did the first three;
Qwen-Image did the cars.

### Look closer

<table>
  <tr>
    <td width="50%"><img src="site/img/lens-before.webp" alt="Before: two visitors in front of an old plaster wall, between two columns"></td>
    <td width="50%"><img src="site/img/lens-after.webp" alt="After: the same wall without them, with its cracks, stains and fallen plaster"></td>
  </tr>
</table>

This is the raccoon's photo again, at the file's own pixels. FLUX Fill drew four variants of that wall, and this is the
third. On the [website](https://andrianleah.github.io/ai-remove-lightcraft/) you can go over all of it with a magnifying
glass.

## Why you'll want it around

- **RAW in, RAW out.** The result is a DNG that you keep developing like any RAW, stacked on the original with the same
  development. A JPEG, PNG, TIFF, WebP, HEIC or AVIF comes back as a copy in its own format.
- **Your photos stay at home.** The models run on your computer. Nothing is uploaded, there is no subscription, and no
  account to use it.
- **It works offline.** It needs the internet to install. After that it only looks for a new version, at most once a
  day, and you can turn that off.
- **The original is never changed.** Every removal is kept in a small project next to the photo: come back whenever you
  like and choose another variant.
- **Free and open source**, on Windows, macOS and Linux, in English and Italian.

## Three steps

1. **Select a photo** in LightCraft or Chromaforge and press **Ctrl+Shift+X** (**Cmd+Shift+X** on a Mac).
2. **Click what has to go.** Or write it: "people" selects them all.
3. **Press Enter**, choose the variant you like, save.

![AI Remove's window: the courtyard with the outlines of the visitors it took, and four variants to choose from](site/img/window-en-1584.webp)

On Windows a small panel opens beside the app and works on the mask you select there; its **Full window** button opens
the window above. On macOS and Linux the window opens directly.

## It takes more than people

- **Shadows too.** *Include the shadow* finds the shadow of what you selected and takes it along.
- **Reflections in glass.** Shot through a shop window? The reflection is taken off the RAW's own values: nothing is
  redrawn, and every detail stays. Veils and soft reflections go best; a sharp, bright one goes only in part.
- **Cables, poles and railings.** Long, thin things are filled piece by piece, near the photo's own resolution, so they
  don't leave a blurred stripe.
- **Something new in their place.** Select a spot and write "a wooden bench": FLUX Fill draws it with the photo's light
  and focus, into the RAW.
- **On its own, or by itself.** It opens photos without LightCraft or Chromaforge on screen, works from the command
  line, and your [AI assistant](mcp/README.md) can install it and use it for you.

The [guide](GUIDE.md) has it all: the panel, every shortcut, the settings, the command line.

## Which graphics card do you have?

Each model has its own job, and the menu says what each one is good for and what it isn't. Your card's memory decides
which ones you can use:

| Model | It's good at | Graphics memory | Download | Paid work |
|---|---|---|---|---|
| **LaMa** | Small things on plain backgrounds, cables | none: the processor is enough | 0.2 GB | yes |
| **RORem** (default) | People and objects | 8 GB | 11.6 GB | yes |
| **DAI** | Reflections in glass | 8 GB | 5.7 GB | yes |
| **FLUX Fill** | Architecture, large areas, drawing something new | 12 GB | 16.4 GB | no |
| **Qwen-Image** | People in front of steps, columns, railings | 16 GB, NVIDIA or AMD | 14.4 GB | no |

You install only the ones you want. On a Radeon RX 7800 XT (16 GB) a variant takes about 7 seconds with RORem and 30
with Qwen-Image; with 12 GB or less, RORem takes about 10. [All about the models](GUIDE.md#models).

- **Windows 10 or 11** with NVIDIA, AMD Radeon RX 7000 or 9000, or Intel Arc. **Mac** with Apple Silicon, macOS 12 or
  later. **Linux** x86-64 with NVIDIA or AMD.
- **5 to 30 GB of disk**, depending on the models.

**Probably not for you if** your Mac has an Intel processor, if you want to take people away without a graphics card
(only LaMa is practical there), or if you shoot RAW and don't want LightCraft or Chromaforge installed: AI Remove reads
RAWs through them.

## Install

Download the package for your system from the
**[latest release](https://github.com/AndrianLeah/ai-remove-lightcraft/releases/latest)** and extract it. Then:

| System | Package | Start the installer |
|---|---|---|
| **Windows** | `windows.zip` | Double-click `Install on Windows.cmd`. If SmartScreen appears, choose *More info*, then *Run anyway*: the script is not signed. |
| **macOS** | `macos.zip` | In Terminal type `sh` and a space, drag `Install on Mac.command` into the window and press Return. A double-click is blocked, because the script is not signed by Apple; *System Settings > Privacy & Security > Open Anyway* also works. |
| **Linux** | `linux.tar.gz` | In a terminal, in that folder: `sh "Install on Linux.sh"` |

The installer finds your graphics card, asks which models you want and sets up LightCraft, Chromaforge or both. It takes
10 to 60 minutes, almost all of it download. Then **restart LightCraft or Chromaforge once**, select a photo and press
Ctrl+Shift+X.

FLUX Fill, and SAM 3 (the selection by click) when neither app has it yet, are downloaded with a free
[Hugging Face account](GUIDE.md#hugging-face-token). Already have some of the models?
[Use them where they are](GUIDE.md#models-you-already-have).

To update, run the new version's installer: it keeps your models. To remove it, see
[Uninstall](GUIDE.md#uninstall).

## Questions, ideas, problems

- [Report a problem](https://github.com/AndrianLeah/ai-remove-lightcraft/issues), or share an idea in
  [Discussions](https://github.com/AndrianLeah/ai-remove-lightcraft/discussions).
- Want to help, or add your language? Start with [CONTRIBUTING.md](CONTRIBUTING.md).
- What it connects to, and who can drive the apps: [Privacy and security](GUIDE.md#privacy-and-security).

If it saved one of your photos, a star helps other photographers find it.

## Licences

The code and the icon are under the [MIT licence](LICENSE.txt). The models are not included: each one is downloaded from
its publisher, under its own licence. For paid work use LaMa, RORem and DAI, on their terms; FLUX Fill, OSOR (the shadow
finder) and Qwen-Image are for non-commercial use only. This is a summary, not legal advice:
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) has the details.
